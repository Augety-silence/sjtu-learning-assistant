import { ChevronLeft, File, Folder, Search } from "lucide-react";
import { AnimatePresence } from "motion/react";
import {
  type KeyboardEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import materialsFirstSyncIllustration from "@/assets/empty-states/materials-first-sync.webp";
import { ContentReveal } from "@/components/ContentReveal";
import { FilePreviewDialog } from "@/components/FilePreviewDialog";
import {
  isMaterialDropTarget,
  type MaterialDragSource,
  type MaterialDropHandler,
  MaterialTreeBranch,
  materialDropClass,
  materialTargetAriaLabel,
} from "@/components/MaterialTreeBranch";
import { EmptyState, ErrorState, LoadingState } from "@/components/States";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/Button";
import {
  getMediaPreview,
  invoke,
  moveMaterial,
  previewMaterial,
  restoreMaterialAuto,
} from "@/lib/api";
import { formatDateTime, formatSize } from "@/lib/format";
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
import { useUIRelease } from "@/lib/uiRelease";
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
    userAgentData?: { platform?: string };
  };
  const platform =
    modernNavigator.userAgentData?.platform ||
    modernNavigator.platform ||
    modernNavigator.userAgent;
  return /Win/i.test(platform) ? "资源管理器" : "Finder";
}

function materialAvailability(file: MaterialNode) {
  if (file.download_status === "downloaded") return "downloaded";
  if (file.download_status === "failed") return "failed";
  if (file.cloud_ready || file.download_status === "cloud_only")
    return "cloud_only";
  return "pending";
}

function materialAvailabilityLabel(file: MaterialNode) {
  if (file.markdown_ready && file.download_status !== "downloaded")
    return "基础 MD 已就绪";
  const availability = materialAvailability(file);
  if (availability === "downloaded") return "已下载";
  if (availability === "failed") return "失败";
  if (availability === "cloud_only") return "仅云端";
  return "未下载";
}

function compactLocalPath(value: string) {
  const windowsSeparator = String.fromCharCode(92);
  const windowsParts = value.split(windowsSeparator);
  if (
    /^[A-Za-z]:$/.test(windowsParts[0] ?? "") &&
    windowsParts[1]?.toLowerCase() === "users" &&
    windowsParts[2]
  ) {
    return ["~", ...windowsParts.slice(3)].join(windowsSeparator);
  }
  return value.replace(/^\/(?:Users|home)\/[^/]+(?=\/|$)/, "~");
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
  if (preview.kind === "xlsx")
    return (
      records(preview.sheets)
        .map((sheet, index) => {
          const rows = Array.isArray(sheet.rows) ? sheet.rows : [];
          return `[${String(sheet.name ?? `Sheet ${index + 1}`)}]\n${rows
            .map((row) =>
              Array.isArray(row)
                ? row.map((cell) => String(cell ?? "")).join("\t")
                : "",
            )
            .join("\n")}`;
        })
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
  const release = useUIRelease();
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
  const [selectedContentId, setSelectedContentId] = useState<string | null>(
    null,
  );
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
  const [archiveDraft, setArchiveDraft] = useState<{
    fileId: string;
    category: string;
  } | null>(null);
  const archiveKeyChangeRef = useRef(false);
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
  const contentTabStopId =
    selectedContentId &&
    (childFolders.some((folder) => folder.id === selectedContentId) ||
      visibleFiles.some(({ file }) => file.id === selectedContentId))
      ? selectedContentId
      : null;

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
      await invoke(`material_${action}`, { source_id: file.source_id });
      showToast({
        id: toastId,
        kind: "success",
        message:
          action === "download"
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

  const previewFile = async (file: MaterialNode) => {
    if (!file.source_id) return;
    const returnRow = activeContentRow();
    let opened = false;
    const previewRequest = ++previewRequestRef.current;
    const toastId = `material:${file.source_id}:preview`;
    setBusy((value) => ({ ...value, [file.source_id as string]: "preview" }));
    if (release !== "2")
      showToast({
        id: toastId,
        kind: "info",
        message: `正在加载“${file.name}”预览…`,
        duration: 0,
      });
    try {
      const extension = file.name.split(".").pop()?.toLocaleLowerCase() ?? "";
      const nextPreview =
        !file.markdown_ready &&
        !["docx", "pptx"].includes(extension) &&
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
      if (release !== "2")
        showToast({
          id: toastId,
          kind: "success",
          message: `已加载“${file.name}”`,
        });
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

  const runDefaultAction = (node: MaterialNode) => {
    if (node.kind === "file") {
      if (busy[node.source_id ?? ""]) return;
      if (node.can_preview) void previewFile(node);
      else void act(node, node.can_open ? "open" : "download");
      return;
    }
    // The opened folder's row unmounts; move focus to the new list's first row.
    const returnRow = activeContentRow();
    setSelectedId(node.id);
    setActiveId(node.id);
    setSelectedContentId(null);
    restoreRowFocus(returnRow);
  };

  const onContentKeyDown = (
    event: KeyboardEvent<HTMLElement>,
    node: MaterialNode,
  ) => {
    if (event.target !== event.currentTarget) return;
    if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      const rows = Array.from(
        event.currentTarget.parentElement?.querySelectorAll<HTMLElement>(
          ':scope > [role="listitem"]',
        ) ?? [],
      );
      const index = rows.indexOf(event.currentTarget);
      const next =
        event.key === "Home"
          ? rows[0]
          : event.key === "End"
            ? rows[rows.length - 1]
            : rows[index + (event.key === "ArrowDown" ? 1 : -1)];
      event.preventDefault();
      next?.focus();
      return;
    }
    if (event.key !== "Enter") return;
    event.preventDefault();
    runDefaultAction(node);
  };

  const clearSearch = () => {
    setQuery("");
    // The empty-state action unmounts; keep focus in the search bar.
    searchInputRef.current?.focus();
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

  if (release === "2" && tree && tree.root.children?.length && !error)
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
      className="section-stack materials-page"
      ready={Boolean(tree) || Boolean(error)}
    >
      <p id="material-drop-help" className="sr-only">
        仅可将文件移动到同一课程的四个分类或其现有 Canvas 子文件夹。
      </p>
      <p id="material-archive-help" className="sr-only">
        用方向键选择分类后按 Enter 确认归档，按 Esc 取消。
      </p>
      <div className="finder-toolbar" role="search">
        <label className="search-control">
          <Search aria-hidden="true" />
          <input
            ref={searchInputRef}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              if (compact) setMobilePane("content");
            }}
            placeholder="搜索文件名"
            aria-label="搜索文件名"
          />
        </label>
      </div>
      {error ? (
        <ErrorState message={error} retry={load} />
      ) : !tree ? (
        <LoadingState label="正在整理课程资料…" />
      ) : !tree.root.children?.length ? (
        <EmptyState
          title="暂无课程资料"
          description="完成 Canvas 同步后，资料会按课程目录显示。"
          illustration={<img src={materialsFirstSyncIllustration} alt="" />}
          action={
            <Button variant="outline" size="sm" onClick={() => void load()}>
              重新检查
            </Button>
          }
        />
      ) : (
        <div className={`finder finder-${mobilePane}`}>
          {(!compact || mobilePane === "directory") && (
            <aside className="finder-tree" role="tree" aria-label="资料目录">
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
            </aside>
          )}
          {(!compact || mobilePane === "content") && (
            <section className="finder-content" aria-label="目录内容">
              {compact && (
                <div className="finder-mobile-header">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => {
                      setRestoreTreeFocus(true);
                      setMobilePane("directory");
                    }}
                  >
                    <ChevronLeft aria-hidden="true" />
                    返回目录
                  </Button>
                  <h3 ref={contentHeadingRef} tabIndex={-1}>
                    {query.trim() ? "搜索结果" : current?.name}
                  </h3>
                </div>
              )}
              <nav className="breadcrumbs" aria-label="路径">
                {path.map((node, index) => (
                  <span key={node.id}>
                    <button
                      type="button"
                      aria-current={
                        index === path.length - 1 ? "page" : undefined
                      }
                      onClick={() => {
                        setSelectedId(node.id);
                        setActiveId(node.id);
                      }}
                    >
                      {node.name}
                    </button>
                    {index < path.length - 1 && (
                      <span aria-hidden="true">/</span>
                    )}
                  </span>
                ))}
              </nav>
              <p
                className="result-count finder-result-count"
                aria-live={isSearching ? "polite" : undefined}
              >
                {childFolders.length + visibleFiles.length} 个结果
              </p>
              <div className="finder-list" role="list">
                {childFolders.map((folder, folderIndex) => {
                  const target = isMaterialDropTarget(folder);
                  return (
                    <div
                      role="listitem"
                      tabIndex={
                        selectedContentId === folder.id ||
                        (contentTabStopId === null && folderIndex === 0)
                          ? 0
                          : -1
                      }
                      aria-current={
                        selectedContentId === folder.id ? "true" : undefined
                      }
                      aria-label={materialTargetAriaLabel(folder)}
                      aria-describedby={
                        target ? "material-drop-help" : undefined
                      }
                      data-material-target-id={target ? folder.id : undefined}
                      className={`finder-row folder-row${selectedContentId === folder.id ? " finder-row-selected" : ""}${materialDropClass(folder, dragSource, dropTargetId)}`}
                      key={folder.id}
                      onFocus={() => setSelectedContentId(folder.id)}
                      onClick={() => setSelectedContentId(folder.id)}
                      onDoubleClick={() => runDefaultAction(folder)}
                      onKeyDown={(event) => onContentKeyDown(event, folder)}
                      onDragEnter={
                        target
                          ? (event) => {
                              event.preventDefault();
                              setDropTargetId(folder.id);
                            }
                          : undefined
                      }
                      onDragOver={
                        target
                          ? (event) => {
                              event.preventDefault();
                              event.dataTransfer.dropEffect =
                                dragSource?.courseId === folder.course_id
                                  ? "move"
                                  : "none";
                              setDropTargetId(folder.id);
                            }
                          : undefined
                      }
                      onDragLeave={
                        target
                          ? (event) => {
                              if (
                                !event.currentTarget.contains(
                                  event.relatedTarget as Node,
                                )
                              ) {
                                setDropTargetId(null);
                              }
                            }
                          : undefined
                      }
                      onDrop={
                        target ? (event) => drop(event, folder) : undefined
                      }
                    >
                      <Folder aria-hidden="true" />
                      <span className="finder-name">{folder.name}</span>
                      <span className="finder-meta">文件夹</span>
                    </div>
                  );
                })}
                {visibleFiles.map(({ file, path: filePath }, fileIndex) => {
                  const active = file.source_id
                    ? busy[file.source_id]
                    : undefined;
                  return (
                    <div
                      className={`finder-row material-file-row${selectedContentId === file.id ? " finder-row-selected" : ""}${dragSource?.sourceId === file.source_id ? " material-dragging" : ""}`}
                      role="listitem"
                      tabIndex={
                        selectedContentId === file.id ||
                        (contentTabStopId === null &&
                          childFolders.length === 0 &&
                          fileIndex === 0)
                          ? 0
                          : -1
                      }
                      aria-current={
                        selectedContentId === file.id ? "true" : undefined
                      }
                      aria-label={file.name}
                      aria-describedby={`material-drop-help material-row-meta-${fileIndex}`}
                      onFocus={() => setSelectedContentId(file.id)}
                      onClick={() => setSelectedContentId(file.id)}
                      onDoubleClick={(event) => {
                        if (
                          !(event.target as Element).closest(".finder-actions")
                        ) {
                          runDefaultAction(file);
                        }
                      }}
                      onKeyDown={(event) => onContentKeyDown(event, file)}
                      draggable={Boolean(
                        file.source_id && file.course_id && !active,
                      )}
                      onDragStart={(event) => {
                        if (!file.source_id || !file.course_id) {
                          event.preventDefault();
                          return;
                        }
                        const source = {
                          sourceId: file.source_id,
                          courseId: file.course_id,
                          name: file.name,
                        };
                        event.dataTransfer.effectAllowed = "move";
                        event.dataTransfer.setData(
                          "application/x-sjtu-material",
                          JSON.stringify(source),
                        );
                        event.dataTransfer.setData(
                          "text/plain",
                          file.source_id,
                        );
                        setDragSource(source);
                        showToast({
                          kind: "info",
                          message: `正在移动“${file.name}”，请选择同课程目标目录。`,
                        });
                      }}
                      onDragEnd={() => {
                        setDragSource(null);
                        setDropTargetId(null);
                      }}
                      key={file.id}
                    >
                      <File aria-hidden="true" />
                      <div className="finder-file-details">
                        <span
                          className="finder-name file-name"
                          title={filePath.map((node) => node.name).join(" / ")}
                        >
                          {file.name}
                        </span>
                        {file.cloud_ready && file.cloud_path ? (
                          <span
                            className="finder-local-path finder-cloud-path"
                            title={`交大云盘 · ${file.cloud_path}`}
                          >
                            交大云盘 · {file.cloud_path}
                          </span>
                        ) : (
                          file.local_path && (
                            <span
                              className="finder-local-path"
                              title={file.local_path}
                            >
                              {compactLocalPath(file.local_path)}
                            </span>
                          )
                        )}
                      </div>
                      <span
                        className={`status-tag status-${materialAvailability(file)}`}
                      >
                        {materialAvailabilityLabel(file)}
                      </span>
                      <span
                        id={`material-row-meta-${fileIndex}`}
                        className="finder-meta"
                      >
                        {formatSize(file.size ?? null)} ·{" "}
                        {formatDateTime(file.updated_at ?? null)}
                      </span>
                      <div className="finder-actions">
                        {file.course_id && (
                          <label className="material-move-menu">
                            <span className="sr-only">
                              选择“{file.name}”的归档分类
                            </span>
                            <select
                              aria-label={`归档“${file.name}”到分类`}
                              aria-describedby="material-archive-help"
                              tabIndex={selectedContentId === file.id ? 0 : -1}
                              value={
                                archiveDraft?.fileId === file.id
                                  ? archiveDraft.category
                                  : ""
                              }
                              disabled={Boolean(active)}
                              onKeyDown={(event) => {
                                if (event.key === "Escape" && archiveDraft) {
                                  event.preventDefault();
                                  setArchiveDraft(null);
                                  return;
                                }
                                if (event.key !== "Enter") {
                                  // A closed select changes value in this same task; popup picks arrive later.
                                  archiveKeyChangeRef.current = true;
                                  window.setTimeout(() => {
                                    archiveKeyChangeRef.current = false;
                                  }, 0);
                                  return;
                                }
                                if (archiveDraft?.fileId !== file.id) return;
                                event.preventDefault();
                                const targetPath = tree
                                  ? findNodePath(
                                      tree.root,
                                      `category:${file.course_id}:${archiveDraft.category}`,
                                    )
                                  : null;
                                const target =
                                  targetPath?.[targetPath.length - 1];
                                setArchiveDraft(null);
                                if (target) void move(file, target);
                              }}
                              onBlur={() => {
                                setArchiveDraft((current) =>
                                  current?.fileId === file.id ? null : current,
                                );
                              }}
                              onChange={(event) => {
                                const selectedCategory = event.target.value;
                                if (archiveKeyChangeRef.current) {
                                  setArchiveDraft(
                                    selectedCategory
                                      ? {
                                          fileId: file.id,
                                          category: selectedCategory,
                                        }
                                      : null,
                                  );
                                  return;
                                }
                                setArchiveDraft(null);
                                if (!selectedCategory || !tree) return;
                                const targetPath = findNodePath(
                                  tree.root,
                                  `category:${file.course_id}:${selectedCategory}`,
                                );
                                const target =
                                  targetPath?.[targetPath.length - 1];
                                if (target) void move(file, target);
                              }}
                            >
                              <option value="">归档到…</option>
                              {tree.categories.map((item) => (
                                <option key={item.id} value={item.id}>
                                  {item.label}
                                </option>
                              ))}
                            </select>
                          </label>
                        )}
                        {file.manual_override && (
                          <Button
                            variant="link"
                            tabIndex={selectedContentId === file.id ? 0 : -1}
                            loading={active === "restore"}
                            loadingLabel="恢复中…"
                            disabled={Boolean(active)}
                            onClick={() => void restoreAuto(file)}
                          >
                            恢复自动分类
                          </Button>
                        )}
                        {file.can_preview && (
                          <Button
                            variant="link"
                            tabIndex={selectedContentId === file.id ? 0 : -1}
                            loading={active === "preview"}
                            loadingLabel="加载中…"
                            disabled={Boolean(active)}
                            onClick={() => void previewFile(file)}
                          >
                            预览
                          </Button>
                        )}
                        {file.can_open && !file.can_preview && (
                          <Button
                            variant="link"
                            tabIndex={selectedContentId === file.id ? 0 : -1}
                            loading={active === "open"}
                            loadingLabel="打开中…"
                            disabled={Boolean(active)}
                            onClick={() => void act(file, "open")}
                          >
                            打开
                          </Button>
                        )}
                        {file.local_path && (
                          <Button
                            variant="link"
                            tabIndex={selectedContentId === file.id ? 0 : -1}
                            loading={active === "reveal"}
                            loadingLabel="定位中…"
                            disabled={Boolean(active)}
                            onClick={() => void act(file, "reveal")}
                          >
                            在{fileManagerName()}中显示
                          </Button>
                        )}
                        {(!file.can_open ||
                          (file.markdown_ready &&
                            file.download_status !== "downloaded")) && (
                          <Button
                            variant="link"
                            tabIndex={selectedContentId === file.id ? 0 : -1}
                            loading={active === "download"}
                            loadingLabel="下载中…"
                            disabled={Boolean(active)}
                            onClick={() => void act(file, "download")}
                          >
                            {file.download_status === "failed"
                              ? "重新下载"
                              : "下载"}
                          </Button>
                        )}
                      </div>
                    </div>
                  );
                })}
                {childFolders.length === 0 && visibleFiles.length === 0 && (
                  <div className="finder-empty">
                    {isSearching ? (
                      <EmptyState
                        title="没有匹配资料"
                        description="请调整关键词，或清除搜索查看当前目录。"
                        action={
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={clearSearch}
                          >
                            清除搜索
                          </Button>
                        }
                      />
                    ) : (
                      <EmptyState
                        title="当前目录为空"
                        description="这个目录暂时没有可显示的文件或子目录。"
                      />
                    )}
                  </div>
                )}
              </div>
            </section>
          )}
        </div>
      )}
      <AnimatePresence
        initial={false}
        onExitComplete={() => {
          restoreRowFocus(previewReturnRef.current);
          previewReturnRef.current = null;
        }}
      >
        {preview && (
          <FilePreviewDialog
            preview={preview}
            onClose={() => setPreview(null)}
          />
        )}
      </AnimatePresence>
    </ContentReveal>
  );
}
