import { ArrowUp, FileText, Folder } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { HighlightedText } from "@/components/ContentSearch";
import { KnowledgeFolders } from "@/components/KnowledgeFolders";
import { EmptyState, ErrorState, LoadingState } from "@/components/States";
import type {
  CompiledKnowledgeDocument,
  CompiledKnowledgeSearch,
} from "@/lib/types";
import { V2Button } from "./primitives";

function parentPath(path: string) {
  return path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";
}

export function V2KnowledgeFiles({
  folders,
  search,
  folder,
  sourceId,
  query,
  loading,
  selectedId,
  onSelectFolder,
  onPreview,
  onNext,
  onFirst,
  loadError = "",
  onRetry,
  emptyAction,
}: {
  folders: NonNullable<CompiledKnowledgeSearch["folders"]>;
  search: CompiledKnowledgeSearch | null;
  folder: string;
  sourceId: string;
  query: string;
  loading: boolean;
  selectedId?: string;
  onSelectFolder: (source: string, path: string) => void;
  onPreview: (doc: CompiledKnowledgeDocument) => void;
  onNext: () => void;
  onFirst?: () => void;
  loadError?: string;
  onRetry?: () => void | Promise<void>;
  emptyAction?: ReactNode;
}) {
  const [selected, setSelected] = useState<string | undefined>(selectedId);
  useEffect(() => setSelected(undefined), [folder, sourceId, query]);
  const childFolders = query
    ? []
    : folders.filter(
        (item) =>
          parentPath(item.path) === folder &&
          (!sourceId || item.source_id === sourceId),
      );
  const crumbs = folder.split("/").filter(Boolean);
  const folderLabel = (path: string, fallback: string, scope = sourceId) => {
    const known = folders.find(
      (item) => item.path === path && (!scope || item.source_id === scope),
    );
    const name = known?.name ?? fallback;
    const label = /^[a-f0-9]{32,64}$/i.test(name) ? "待整理资料" : name;
    const ambiguous = folders.filter((item) => item.path === path).length > 1;
    return ambiguous && known?.source_names?.length
      ? `${label} · ${known.source_names.join("、")}`
      : label;
  };
  const ungenerated = !query && !folder && !sourceId && search?.count === 0;
  return (
    <div className="v2-knowledge-file-layout">
      <aside className="v2-knowledge-directory">
        <nav aria-label="课程与课时文件夹">
          <V2Button
            aria-pressed={!folder && !sourceId}
            onClick={() => onSelectFolder("", "")}
          >
            全部课程
          </V2Button>
          <KnowledgeFolders
            folders={folders.map((item) => ({
              ...item,
              name: folderLabel(item.path, item.name, item.source_id),
            }))}
            selected={folder}
            selectedSource={sourceId}
            onSelect={onSelectFolder}
          />
        </nav>
      </aside>
      <section
        className="v2-knowledge-directory-content"
        aria-label="当前目录文件"
      >
        <nav className="v2-file-path" aria-label="知识库路径">
          {folder && (
            <V2Button
              aria-label="返回上级知识目录"
              onClick={() => onSelectFolder(sourceId, parentPath(folder))}
            >
              <ArrowUp />
            </V2Button>
          )}
          <button type="button" onClick={() => onSelectFolder("", "")}>
            全部课程
          </button>
          {crumbs.map((name, index) => (
            <span key={crumbs.slice(0, index + 1).join("/")}>
              <i>/</i>
              <button
                type="button"
                onClick={() =>
                  onSelectFolder(sourceId, crumbs.slice(0, index + 1).join("/"))
                }
              >
                {folderLabel(crumbs.slice(0, index + 1).join("/"), name)}
              </button>
            </span>
          ))}
          {query && <span>搜索结果</span>}
        </nav>
        <div className="v2-knowledge-file-columns">
          <span>名称</span>
          <span>格式</span>
        </div>
        <div
          className="v2-knowledge-file-scroll"
          role="list"
          aria-label="知识库文件列表"
          aria-busy={loading}
        >
          {!loading &&
            !loadError &&
            childFolders.map((item) => (
              <div key={`${item.source_id}:${item.path}`} role="listitem">
                <button
                  type="button"
                  className="v2-knowledge-folder-row"
                  onClick={() => onSelectFolder(item.source_id, item.path)}
                >
                  <Folder />
                  <span>
                    {folderLabel(item.path, item.name, item.source_id)}
                  </span>
                  <small>{item.count} 份资料</small>
                </button>
              </div>
            ))}
          {!loading &&
            !loadError &&
            search?.items.map((doc, index) => (
              <div key={doc.id} role="listitem" aria-label={doc.title}>
                <button
                  type="button"
                  className="v2-knowledge-file-row"
                  aria-pressed={(selectedId ?? selected) === doc.id}
                  title={doc.relative_path}
                  onFocus={() => setSelected(doc.id)}
                  onClick={() => onPreview(doc)}
                  onKeyDown={(event) => {
                    if (event.key === " ") {
                      event.preventDefault();
                      if (!event.repeat) onPreview(doc);
                      return;
                    }
                    if (
                      !["ArrowUp", "ArrowDown", "Home", "End"].includes(
                        event.key,
                      )
                    )
                      return;
                    event.preventDefault();
                    const rows = event.currentTarget
                      .closest(".v2-knowledge-file-scroll")
                      ?.querySelectorAll<HTMLButtonElement>(
                        ".v2-knowledge-file-row",
                      );
                    const last = (rows?.length ?? 1) - 1;
                    const next =
                      event.key === "Home"
                        ? 0
                        : event.key === "End"
                          ? last
                          : Math.max(
                              0,
                              Math.min(
                                last,
                                index + (event.key === "ArrowDown" ? 1 : -1),
                              ),
                            );
                    rows?.[next]?.focus();
                  }}
                >
                  <FileText />
                  <span>
                    <strong>
                      <HighlightedText text={doc.title} query={query} />
                    </strong>
                    <small>
                      <HighlightedText
                        text={
                          query && doc.snippet ? doc.snippet : doc.relative_path
                        }
                        query={query}
                      />
                    </small>
                  </span>
                  <small>Markdown</small>
                </button>
              </div>
            ))}
          {loading ? (
            <LoadingState label="正在加载目录…" />
          ) : loadError ? (
            <ErrorState message={loadError} retry={onRetry} />
          ) : search && !search.items.length && !childFolders.length ? (
            <EmptyState
              title={
                query
                  ? "未找到匹配资料"
                  : ungenerated
                    ? "尚未生成课程知识库"
                    : "当前目录为空"
              }
              description={
                query
                  ? "请调整关键词后重新搜索。"
                  : ungenerated
                    ? "开启课件自动同步后，课程资料会生成 Markdown 和 Wiki。"
                    : "该目录尚无可阅读的 Markdown 资料。"
              }
              action={!query ? emptyAction : undefined}
            />
          ) : null}
        </div>
        {(search?.next_offset != null || onFirst) && (
          <div className="v2-knowledge-file-pagination">
            {onFirst && (
              <V2Button disabled={loading} onClick={onFirst}>
                返回首组结果
              </V2Button>
            )}
            {search?.next_offset != null && (
              <V2Button disabled={loading} onClick={onNext}>
                下一组结果
              </V2Button>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
