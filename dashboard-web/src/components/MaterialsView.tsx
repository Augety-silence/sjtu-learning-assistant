import {
  type KeyboardEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { ContentReveal } from "@/components/ContentReveal";
import {
  isMaterialDropTarget,
  type MaterialDragSource,
  type MaterialDropHandler,
  MaterialTreeBranch,
} from "@/components/MaterialTreeBranch";
import { EmptyState, ErrorState } from "@/components/States";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/Button";
import {
  getMediaPreview,
  invoke,
  moveMaterial,
  previewMaterial,
  restoreMaterialAuto,
} from "@/lib/api";
import {
  containerChildren,
  directFiles,
  filesBelow,
  findNodePath,
  visibleTreeItems,
} from "@/lib/materialTree";
import type {
  MaterialNode,
  MaterialPreview,
  MaterialTree,
  MediaPreviewResult,
} from "@/lib/types";
import { useCompactViewport } from "@/lib/useCompactViewport";
import { V2Materials } from "@/v2/Materials";

const structuredPreviewExtensions = new Set([
  "docx",
  "pptx",
  "xlsx",
  "ipynb",
  "zip",
]);
function fileManagerName() {
  const modernNavigator = navigator as Navigator & {
    userAgentData?: {
      platform?: string;
    };
  };
  const platform =
    modernNavigator.userAgentData?.platform ||
    modernNavigator.platform ||
    modernNavigator.userAgent;
  return /Win/i.test(platform) ? "资源管理器" : "Finder";
}
function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter(
        (item): item is Record<string, unknown> =>
          Boolean(item) && typeof item === "object" && !Array.isArray(item),
      )
    : [];
}
function structuredPreviewText(preview: MediaPreviewResult) {
  const suffix = `${preview.truncated ? "\n\n（预览内容已按安全上限截断）" : ""}${typeof preview.note === "string" ? `\n\n${preview.note}` : ""}`;
  if (preview.kind === "docx")
    return `${String(preview.text ?? "")} ${suffix}`.trim();
  if (preview.kind === "pptx")
    return (
      records(preview.slides)
        .map(
          (slide, index) =>
            `第 ${String(slide.number ?? index + 1)} 页\n${String(slide.text ?? "")}`,
        )
        .join("\n\n") + suffix
    );
  if (preview.kind === "ipynb")
    return (
      records(preview.cells)
        .map((cell, index) => {
          const outputs = records(cell.outputs)
            .map((output) => String(output.text ?? ""))
            .filter(Boolean)
            .join("\n");
          return `单元 ${index + 1} · ${String(cell.cell_type ?? "raw")}\n${String(cell.source ?? "")}${outputs ? `\n输出：\n${outputs}` : ""}`;
        })
        .join("\n\n") + suffix
    );
  if (preview.kind === "zip")
    return records(preview.entries)
      .map(
        (entry) =>
          `${entry.directory ? "目录" : "文件"} · ${String(entry.name ?? "")} · ${String(entry.size ?? 0)} B`,
      )
      .join("\n");
  return "此文件暂不支持结构化预览。";
}
// Row actions disable their own button while busy; Chromium/WebView2 then
// drops focus to <body>. Remember the row so focus can return to it.
function activeContentRow() {
  const active = document.activeElement;
  return active instanceof HTMLElement
    ? active.closest<HTMLElement>('[role="listitem"]')
    : null;
}
function focusWasLost() {
  const active = document.activeElement;
  return (
    !active ||
    active === document.body ||
    // motion 12.43 fires onExitComplete before the exiting (aria-hidden) layer unmounts.
    Boolean(active.closest('[data-modal-layer][aria-hidden="true"]'))
  );
}
function restoreRowFocus(row: HTMLElement | null) {
  // If the row left this list (restore/move/opened folder), use the list's Tab stop.
  const list = row?.parentElement ?? null;
  window.setTimeout(() => {
    if (!focusWasLost()) return;
    const target = row?.isConnected
      ? row
      : list?.isConnected
        ? list.querySelector<HTMLElement>(
            ':scope > [role="listitem"][tabindex="0"]',
          )
        : null;
    target?.focus();
  }, 0);
}
function defaultExpandedIds(root: MaterialNode) {
  const expanded = new Set<string>();
  const visit = (node: MaterialNode) => {
    if (["root", "term"].includes(node.kind)) {
      expanded.add(node.id);
      for (const child of containerChildren(node)) visit(child);
    }
  };
  visit(root);
  return expanded;
}
export function MaterialsView({
  termId = "",
  courseId = "",
}: {
  termId?: string;
  courseId?: string;
} = {}) {
  const previewRequestRef = useRef(0);
  const closeV2Preview = useCallback(() => {
    previewRequestRef.current += 1;
    setPreview(null);
  }, []);
  const [tree, setTree] = useState<MaterialTree | null>(null);
  const [selectedId, setSelectedId] = useState("root");
  const [activeId, setActiveId] = useState("root");
  const [expandedIds, setExpandedIds] = useState<Set<string>>(
    () => new Set(["root"]),
  );
  const [query, setQuery] = useState("");
  const [, setSelectedContentId] = useState<string | null>(null);
  const [mobilePane, setMobilePane] = useState<"directory" | "content">(
    "directory",
  );
  const [restoreTreeFocus, setRestoreTreeFocus] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<MaterialPreview | null>(null);
  const [busy, setBusy] = useState<Record<string, string>>({});
  const [dragSource, setDragSource] = useState<MaterialDragSource | null>(null);
  const [dropTargetId, setDropTargetId] = useState<string | null>(null);
  // Keyboard changes on a closed <select> (Windows arrows) stay pending until Enter (WCAG 3.2.2).
  const [] = useState<{
    fileId: string;
    category: string;
  } | null>(null);
  const itemRefs = useRef(new Map<string, HTMLElement>());
  const previewReturnRef = useRef<HTMLElement | null>(null);
  const contentHeadingRef = useRef<HTMLHeadingElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const compact = useCompactViewport();
  const { showToast } = useToast();
  // Row actions on different files can refresh concurrently; only the newest
  // material_tree response may replace the tree (older ones are stale).
  const loadRequestRef = useRef(0);
  const load = useCallback(async () => {
    const requestId = ++loadRequestRef.current;
    setError("");
    try {
      const nextTree = await (termId || courseId
        ? invoke<MaterialTree>("material_tree", {
            term_id: termId,
            ...(courseId ? { course_ids: [courseId] } : {}),
          })
        : invoke<MaterialTree>("material_tree"));
      if (requestId !== loadRequestRef.current) return;
      setTree(nextTree);
      setExpandedIds((current) =>
        current.size > 1 ? current : defaultExpandedIds(nextTree.root),
      );
      setActiveId((current) =>
        findNodePath(nextTree.root, current) ? current : nextTree.root.id,
      );
      setSelectedId((current) =>
        findNodePath(nextTree.root, current) ? current : nextTree.root.id,
      );
    } catch (reason) {
      if (requestId !== loadRequestRef.current) return;
      setError(reason instanceof Error ? reason.message : "资料加载失败");
    }
  }, [termId, courseId]);
  useEffect(() => {
    void load();
  }, [load]);
  const path = useMemo(
    () => (tree ? (findNodePath(tree.root, selectedId) ?? [tree.root]) : []),
    [tree, selectedId],
  );
  const current = path[path.length - 1];
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const isSearching = Boolean(normalizedQuery);
  const allMatches = useMemo(
    () => (tree && isSearching ? filesBelow(tree.root) : []),
    [tree, isSearching],
  );
  const visibleFiles = useMemo(
    () =>
      (isSearching
        ? allMatches
        : current
          ? directFiles(current, path.slice(1, -1))
          : []
      ).filter(
        ({ file }) =>
          !normalizedQuery ||
          file.name.toLocaleLowerCase().includes(normalizedQuery),
      ),
    [allMatches, current, isSearching, normalizedQuery, path],
  );
  const childFolders = useMemo(
    () => (isSearching || !current ? [] : containerChildren(current)),
    [isSearching, current],
  );
  const visibleItems = useMemo(
    () => (tree ? visibleTreeItems(tree.root, expandedIds) : []),
    [expandedIds, tree],
  );
  // Restore/download/move can drop the selected row from this list; fall back to
  // the first row so the content list keeps exactly one Tab stop.
  useEffect(() => {
    setSelectedContentId(null);
  }, [query, selectedId]);
  useEffect(() => {
    if (!compact || mobilePane !== "directory" || !restoreTreeFocus) return;
    itemRefs.current.get(activeId)?.focus();
    setRestoreTreeFocus(false);
  }, [activeId, compact, mobilePane, restoreTreeFocus]);
  const registerItem = useCallback(
    (id: string) => (node: HTMLElement | null) => {
      if (node) itemRefs.current.set(id, node);
      else itemRefs.current.delete(id);
    },
    [],
  );
  const focusItem = useCallback((id: string) => {
    setActiveId(id);
    itemRefs.current.get(id)?.focus();
  }, []);
  const toggleTreeItem = useCallback(
    (id: string, expanded: boolean) => {
      setExpandedIds((currentIds) => {
        const next = new Set(currentIds);
        if (expanded) next.add(id);
        else next.delete(id);
        return next;
      });
      if (!expanded && tree) {
        const activePath = findNodePath(tree.root, activeId);
        if (activePath?.some((node) => node.id === id) && activeId !== id) {
          focusItem(id);
        }
      }
    },
    [activeId, focusItem, tree],
  );
  const selectTreeItem = useCallback(
    (node: MaterialNode) => {
      setSelectedId(node.id);
      setActiveId(node.id);
      if (compact) setMobilePane("content");
    },
    [compact],
  );
  useEffect(() => {
    if (!compact || mobilePane !== "content") return;
    // Typing/IME composition in the toolbar also switches panes; never steal its focus.
    const active = document.activeElement;
    if (active instanceof HTMLElement && active.closest(".finder-toolbar")) {
      return;
    }
    contentHeadingRef.current?.focus();
  }, [compact, mobilePane, selectedId]);
  const onTreeKeyDown = useCallback(
    (event: KeyboardEvent<HTMLElement>, node: MaterialNode) => {
      const index = visibleItems.findIndex((item) => item.id === node.id);
      if (index < 0) return;
      const item = visibleItems[index];
      const children = containerChildren(node);
      const expanded = expandedIds.has(node.id);
      let handled = true;
      switch (event.key) {
        case "ArrowDown":
          focusItem(
            visibleItems[Math.min(index + 1, visibleItems.length - 1)].id,
          );
          break;
        case "ArrowUp":
          focusItem(visibleItems[Math.max(index - 1, 0)].id);
          break;
        case "Home":
          focusItem(visibleItems[0].id);
          break;
        case "End":
          focusItem(visibleItems[visibleItems.length - 1].id);
          break;
        case "ArrowRight":
          if (children.length === 0) handled = false;
          else if (!expanded) toggleTreeItem(node.id, true);
          else focusItem(children[0].id);
          break;
        case "ArrowLeft":
          if (expanded && children.length > 0) toggleTreeItem(node.id, false);
          else if (item.parentId) focusItem(item.parentId);
          else handled = false;
          break;
        case "Enter":
        case " ":
          selectTreeItem(node);
          if (children.length > 0) toggleTreeItem(node.id, !expanded);
          break;
        default:
          handled = false;
      }
      if (handled) event.preventDefault();
    },
    [expandedIds, focusItem, selectTreeItem, toggleTreeItem, visibleItems],
  );
  const act = async (
    file: MaterialNode,
    action: "download" | "open" | "reveal",
  ) => {
    if (!file.source_id) return;
    const returnRow = activeContentRow();
    const toastId = `material:${file.source_id}:${action}`;
    setBusy((value) => ({ ...value, [file.source_id as string]: action }));
    showToast({
      id: toastId,
      kind: "info",
      message:
        action === "download"
          ? `正在下载“${file.name}”…`
          : action === "reveal"
            ? `正在定位“${file.name}”…`
            : `正在打开“${file.name}”…`,
      duration: 0,
    });
    try {
      const feedback = await invoke<{ preview?: boolean; message?: string }>(
        `material_${action}`,
        { source_id: file.source_id },
      );
      showToast({
        id: toastId,
        kind: "success",
        message:
          feedback.preview && feedback.message
            ? feedback.message
            : action === "download"
              ? `“${file.name}”下载完成`
              : action === "reveal"
                ? `已在 ${fileManagerName()} 中显示“${file.name}”`
                : `已打开“${file.name}”`,
      });
      if (action === "download") await load();
    } catch (reason) {
      showToast({
        id: toastId,
        kind: "error",
        message: reason instanceof Error ? reason.message : "操作失败",
      });
    } finally {
      setBusy((value) => {
        const next = { ...value };
        delete next[file.source_id as string];
        return next;
      });
      restoreRowFocus(returnRow);
    }
  };
  const downloadBundle = async (sourceIds: string[]) => {
    const toastId = "material:bundle";
    showToast({ id: toastId, kind: "info", message: "正在打包所选资料…" });
    try {
      const result = await invoke<{
        status: "saved" | "cancelled";
        file_count?: number;
        message?: string;
      }>("material_download_bundle", { source_ids: sourceIds });
      if (result.status === "cancelled") {
        showToast({
          id: toastId,
          kind: "info",
          message: "已取消打包下载，所选资料已保留",
        });
        return;
      }
      if (result.status !== "saved")
        throw new Error("打包未完成，所选资料已保留");
      showToast({
        id: toastId,
        kind: "success",
        message:
          result.message ||
          `已打包下载 ${result.file_count ?? sourceIds.length} 个文件`,
      });
      await load();
    } catch (reason) {
      showToast({
        id: toastId,
        kind: "error",
        message:
          reason instanceof Error
            ? reason.message
            : "打包下载失败，所选资料已保留",
      });
    }
  };
  const previewFile = async (file: MaterialNode) => {
    if (!file.source_id) return;
    const returnRow = activeContentRow();
    let opened = false;
    const previewRequest = ++previewRequestRef.current;
    const toastId = `material:${file.source_id}:preview`;
    setBusy((value) => ({ ...value, [file.source_id as string]: "preview" }));
    try {
      const extension = file.name.split(".").pop()?.toLocaleLowerCase() ?? "";
      const nextPreview =
        !file.markdown_ready &&
        !["docx", "pptx", "xlsx"].includes(extension) &&
        structuredPreviewExtensions.has(extension)
          ? await getMediaPreview(file.source_id).then(
              (result): MaterialPreview => ({
                kind: "text",
                name: result.name ?? file.name,
                text: structuredPreviewText(result),
              }),
            )
          : await previewMaterial(file.source_id);
      previewReturnRef.current = returnRow;
      opened = true;
      if (previewRequest !== previewRequestRef.current) return;
      setPreview(nextPreview);
    } catch (reason) {
      showToast({
        id: toastId,
        kind: "error",
        message: reason instanceof Error ? reason.message : "预览失败",
      });
    } finally {
      setBusy((value) => {
        const next = { ...value };
        delete next[file.source_id as string];
        return next;
      });
      if (!opened) restoreRowFocus(returnRow);
    }
  };
  const move = useCallback(
    async (file: MaterialNode, target: MaterialNode) => {
      if (!file.source_id || !file.course_id) return;
      if (!isMaterialDropTarget(target)) {
        showToast({
          kind: "error",
          message: "文件只能归档到分类目录或 Canvas 子文件夹。",
        });
        return;
      }
      if (target.course_id !== file.course_id) {
        showToast({
          kind: "error",
          message: `不能将“${file.name}”移动到其他课程。`,
        });
        return;
      }
      const returnRow = activeContentRow();
      const toastId = `material:${file.source_id}:move`;
      setBusy((value) => ({ ...value, [file.source_id as string]: "move" }));
      showToast({
        id: toastId,
        kind: "info",
        message: `正在将“${file.name}”归档到“${target.name}”…`,
        duration: 0,
      });
      try {
        await moveMaterial(file.source_id, target.id);
        setSelectedId(target.id);
        await load();
        showToast({
          id: toastId,
          kind: "success",
          message: `已将“${file.name}”归档到“${target.name}”。`,
        });
      } catch (reason) {
        showToast({
          id: toastId,
          kind: "error",
          message: reason instanceof Error ? reason.message : "移动资料失败",
        });
      } finally {
        setBusy((value) => {
          const next = { ...value };
          delete next[file.source_id as string];
          return next;
        });
        restoreRowFocus(returnRow);
      }
    },
    [load, showToast],
  );
  const drop: MaterialDropHandler = useCallback(
    (event, target) => {
      event.preventDefault();
      event.stopPropagation();
      setDropTargetId(null);
      if (!dragSource || !tree) {
        showToast({ kind: "error", message: "未识别要移动的资料，请重试。" });
        return;
      }
      const sourcePath = findNodePath(tree.root, `file:${dragSource.sourceId}`);
      const file = sourcePath?.[sourcePath.length - 1];
      if (!file || file.kind !== "file") {
        showToast({ kind: "error", message: "资料已变化，请刷新后重试。" });
        return;
      }
      void move(file, target);
    },
    [dragSource, move, showToast, tree],
  );
  const restoreAuto = async (file: MaterialNode) => {
    if (!file.source_id) return;
    const returnRow = activeContentRow();
    const toastId = `material:${file.source_id}:restore`;
    setBusy((value) => ({ ...value, [file.source_id as string]: "restore" }));
    showToast({
      id: toastId,
      kind: "info",
      message: `正在恢复“${file.name}”的自动分类…`,
      duration: 0,
    });
    try {
      await restoreMaterialAuto(file.source_id);
      await load();
      showToast({
        id: toastId,
        kind: "success",
        message: `“${file.name}”已恢复自动分类。`,
      });
    } catch (reason) {
      showToast({
        id: toastId,
        kind: "error",
        message: reason instanceof Error ? reason.message : "恢复自动分类失败",
      });
    } finally {
      setBusy((value) => {
        const next = { ...value };
        delete next[file.source_id as string];
        return next;
      });
      restoreRowFocus(returnRow);
    }
  };
  if (tree && tree.root.children?.length && !error)
    return (
      <V2Materials
        tree={tree}
        directory={current}
        folders={childFolders}
        files={visibleFiles.map((item) => item.file)}
        path={path}
        query={query}
        onQuery={setQuery}
        onSelect={(id) => {
          setSelectedId(id);
          setActiveId(id);
          const ancestors = findNodePath(tree.root, id);
          if (ancestors)
            setExpandedIds(
              (previous) =>
                new Set([...previous, ...ancestors.map((node) => node.id)]),
            );
        }}
        preview={preview}
        onClosePreview={closeV2Preview}
        onPreview={previewFile}
        onAct={act}
        onDownloadBundle={downloadBundle}
        onRestore={restoreAuto}
        busy={busy}
        onMove={(file, category) => {
          const targetPath = findNodePath(
            tree.root,
            `category:${file.course_id}:${category}`,
          );
          const target = targetPath?.[targetPath.length - 1];
          if (target) void move(file, target);
        }}
        searchRef={searchInputRef}
        onFileDrag={(file) =>
          setDragSource(
            file.source_id && file.course_id
              ? {
                  sourceId: file.source_id,
                  courseId: file.course_id,
                  name: file.name,
                }
              : null,
          )
        }
        onDragEnd={() => {
          setDragSource(null);
          setDropTargetId(null);
        }}
        treeContent={
          <MaterialTreeBranch
            node={tree.root}
            level={1}
            selectedId={selectedId}
            activeId={activeId}
            expandedIds={expandedIds}
            select={selectTreeItem}
            focusItem={setActiveId}
            toggle={toggleTreeItem}
            onKeyDown={onTreeKeyDown}
            registerItem={registerItem}
            dragSource={dragSource}
            dropTargetId={dropTargetId}
            hoverTarget={(node) => setDropTargetId(node?.id ?? null)}
            drop={drop}
          />
        }
      />
    );
  return (
    <ContentReveal
      className="v2-materials-page"
      ready={Boolean(tree) || Boolean(error)}
    >
      {error ? (
        <ErrorState message={error} retry={load} />
      ) : tree ? (
        <EmptyState
          title="暂无课程资料"
          description="当前已同步范围内没有资料，可完成学习数据同步后再刷新。"
          action={
            <Button variant="outline" onClick={() => void load()}>
              刷新资料
            </Button>
          }
        />
      ) : (
        <div className="v2-empty" role="status">
          正在加载资料…
        </div>
      )}
    </ContentReveal>
  );
}
