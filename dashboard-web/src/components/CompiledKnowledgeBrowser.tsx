import { FloatingDocumentPreview } from "@/components/FloatingDocumentPreview";
import { KnowledgeDocumentInfo } from "@/components/KnowledgeDocumentInfo";
import { KnowledgeDocumentReader } from "@/components/KnowledgeDocumentReader";
import { Button } from "@/components/ui/Button";
import {
  listCompiledKnowledgeSources,
  openCompiledKnowledge,
  readCompiledKnowledge,
  searchCompiledKnowledge,
} from "@/lib/api";
import {
  completeKnowledgeText,
  knowledgeTextLength,
} from "@/lib/compiledKnowledgeCopy";
import {
  savedKnowledgePosition,
  useKnowledgeReadingPosition,
} from "@/lib/knowledgeReadingPosition";
import type {
  CompiledKnowledgeDocument,
  CompiledKnowledgePage,
  CompiledKnowledgeSearch,
  CompiledKnowledgeSource,
} from "@/lib/types";
import { useUIRelease } from "@/lib/uiRelease";
import { useKnowledgeCatalogRefresh } from "@/lib/useKnowledgeCatalogRefresh";
import { V2KnowledgeFiles } from "@/v2/KnowledgeFiles";
import "katex/dist/katex.min.css";
import { RefreshCw, Search } from "lucide-react";
import {
  type ReactNode,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

const statusLabels = {
  completed: "多模态完成",
  pending: "原文已提取 · 知识稿待续编",
  failed: "知识编译未完成",
  compiled: "项目编译结果",
};
function documentTitle(doc: CompiledKnowledgeDocument) {
  return doc.title.replace(/\.(pptx?|pdf)\.md$/i, "").replace(/\.md$/i, "");
}
function documentStatus(doc: CompiledKnowledgeDocument) {
  if (doc.contract === "recording-asr-raw-v1") return "MD完成/人工未校对";
  if (doc.status === "completed" && doc.contract === "course-summary-v1")
    return "精炼课程总结";
  if (doc.status === "completed" && doc.contract === "course-study-v3")
    return "完整课程讲义";
  if (doc.status === "completed" && doc.contract === "course-lecture-v2")
    return "旧版知识稿";
  return statusLabels[doc.status];
}
export function CompiledKnowledgeBrowser({
  preferredSource = "",
  toolbarActions,
  onConfigure,
  syncing = false,
}: {
  preferredSource?: string;
  toolbarActions?: ReactNode;
  onConfigure?: () => void;
  syncing?: boolean;
}) {
  const release = useUIRelease();
  const [openDocument, setOpenDocument] =
    useState<CompiledKnowledgeDocument | null>(null);
  const [sources, setSources] = useState<CompiledKnowledgeSource[]>([]);
  const [sourceId, setSourceId] = useState(preferredSource);
  const [query, setQuery] = useState("");
  const [activeQuery, setActiveQuery] = useState("");
  const [searchOffset, setSearchOffset] = useState(0);
  const [search, setSearch] = useState<CompiledKnowledgeSearch | null>(null);
  const [folders, setFolders] = useState<
    NonNullable<CompiledKnowledgeSearch["folders"]>
  >([]);
  const [page, setPage] = useState<CompiledKnowledgePage | null>(null);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [backgroundError, setBackgroundError] = useState("");
  const [reading, setReading] = useState(false);
  const [error, setError] = useState("");
  const [sourceIssues, setSourceIssues] = useState<string[]>([]);
  const [folder, setFolder] = useState("");
  const readingPosition = useKnowledgeReadingPosition(page);
  const searchGeneration = useRef(0);
  const readGeneration = useRef(0);
  const sourceGeneration = useRef(0);
  const displayedPage = useRef<CompiledKnowledgePage | null>(null);
  const selection = useRef({ sourceId, activeQuery, searchOffset, folder });
  selection.current = { sourceId, activeQuery, searchOffset, folder };
  const backgroundPending = useRef(false);
  const read = useCallback(
    async (
      doc: CompiledKnowledgeDocument,
      offset = 0,
      append = false,
      restart = false,
    ) => {
      readingPosition.capture();
      const generation = ++readGeneration.current;
      setReading(true);
      setError("");
      try {
        let result = await readCompiledKnowledge(doc.id, offset);
        if (
          !append &&
          !restart &&
          result.content_sha256 &&
          result.total_chars > 240000
        ) {
          const saved = savedKnowledgePosition(doc.id, result.content_sha256);
          if (saved && saved.offset > 0)
            result = await readCompiledKnowledge(doc.id, saved.offset);
        }
        if (generation === readGeneration.current) {
          if (result.content_sha256) {
            const end = result.offset + knowledgeTextLength(result.text);
            if (
              result.id !== doc.id ||
              !Number.isInteger(result.offset) ||
              result.offset < 0 ||
              !Number.isInteger(result.total_chars) ||
              end > result.total_chars ||
              (result.next_offset === null
                ? end !== result.total_chars
                : result.next_offset !== end ||
                  result.next_offset <= result.offset)
            )
              throw new Error(
                "讲义正文或分页已变化，请重新打开文件；旧正文已保留。",
              );
          }
          const previous = displayedPage.current;
          if (
            append &&
            (!previous ||
              previous.id !== result.id ||
              previous.offset + knowledgeTextLength(previous.text) !==
                result.offset ||
              previous.total_chars !== result.total_chars ||
              previous.content_sha256 !== result.content_sha256)
          )
            throw new Error(
              "讲义版本或分页已变化，请重新打开文件；旧正文已保留。",
            );
          const next =
            append && previous
              ? {
                  ...result,
                  offset: previous.offset,
                  text: previous.text + result.text,
                }
              : result;
          displayedPage.current = next;
          setPage(next);
          if (restart) readingPosition.restart();
          // 首段到达即可阅读，全文在后台接续，避免等待完整课件。
          if (
            result.offset === 0 &&
            result.content_sha256 &&
            result.total_chars <= 240000 &&
            result.next_offset !== null
          ) {
            const text = await completeKnowledgeText(
              doc.id,
              () => generation === readGeneration.current,
              result,
            );
            if (generation === readGeneration.current) {
              const complete = {
                ...result,
                text,
                next_offset: null,
                truncated: false,
              };
              displayedPage.current = complete;
              setPage(complete);
            }
          }
        }
      } catch (reason) {
        if (generation === readGeneration.current)
          setError(reason instanceof Error ? reason.message : "结果读取失败");
      } finally {
        if (generation === readGeneration.current) setReading(false);
      }
    },
    [readingPosition.restart, readingPosition.capture],
  );
  const load = useCallback(
    async (
      selected: string,
      keywords = "",
      offset = 0,
      selectedFolder = "",
    ) => {
      readingPosition.capture();
      const generation = ++searchGeneration.current;
      ++readGeneration.current;
      setReading(false);
      setOpenDocument(null);
      {
        displayedPage.current = null;
        setPage(null);
      }
      setLoading(true);
      setSearch(null);
      setListError("");
      setActiveQuery(keywords);
      setSearchOffset(offset);
      setFolder(selectedFolder);
      setError("");
      try {
        const result = await searchCompiledKnowledge(
          keywords,
          selected,
          offset,
          selectedFolder,
          undefined,
          !keywords.trim(),
        );
        if (generation !== searchGeneration.current) return;
        setSearch(result);
        setFolders((current) =>
          !selectedFolder || !current.length ? (result.folders ?? []) : current,
        );
        {
          displayedPage.current = null;
          setPage(null);
        }
      } catch (reason) {
        if (generation === searchGeneration.current)
          setListError(
            reason instanceof Error ? reason.message : "编译结果加载失败",
          );
      } finally {
        if (generation === searchGeneration.current) setLoading(false);
      }
    },
    [read, readingPosition.capture, release],
  );
  const refresh = useCallback(async () => {
    const generation = ++sourceGeneration.current;
    setLoading(true);
    setListError("");
    try {
      const result = await listCompiledKnowledgeSources();
      if (generation !== sourceGeneration.current) return;
      setSources(result.items);
      setSourceIssues(result.issues);
      const selected = result.items.some((item) => item.id === preferredSource)
        ? preferredSource
        : "";
      setSourceId(selected);
      setQuery("");
      await load(selected);
    } catch (reason) {
      if (generation === sourceGeneration.current) {
        setListError(
          reason instanceof Error ? reason.message : "知识来源加载失败",
        );
        setLoading(false);
      }
    }
  }, [preferredSource, load]);
  useEffect(() => {
    void refresh();
    return () => {
      ++searchGeneration.current;
      ++readGeneration.current;
      ++sourceGeneration.current;
    };
  }, [refresh]);
  const refreshCurrent = useCallback(async () => {
    if (backgroundPending.current) return;
    backgroundPending.current = true;
    const generation = searchGeneration.current;
    const selected = selection.current;
    try {
      const [catalog, result] = await Promise.all([
        listCompiledKnowledgeSources(),
        searchCompiledKnowledge(
          selected.activeQuery,
          selected.sourceId,
          selected.searchOffset,
          selected.folder,
          undefined,
          !selected.activeQuery.trim(),
        ),
      ]);
      if (generation !== searchGeneration.current) return;
      setSources(catalog.items);
      setSourceIssues(catalog.issues);
      setSearch(result);
      setFolders(result.folders ?? []);
      setListError("");
      setBackgroundError("");
      // 正文和阅读位置由 read 独立持有，目录更新不关闭浮层或覆盖用户筛选。
    } catch (reason) {
      if (generation === searchGeneration.current)
        setBackgroundError(
          reason instanceof Error ? reason.message : "资料目录更新失败",
        );
    } finally {
      backgroundPending.current = false;
    }
  }, []);
  useKnowledgeCatalogRefresh(syncing, refreshCurrent);
  const open = async (doc?: CompiledKnowledgeDocument) => {
    setError("");
    try {
      const selected = doc?.source_id || sourceId || sources[0]?.id;
      if (!selected) return;
      await openCompiledKnowledge(selected, doc?.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "结果目录打开失败");
    }
  };
  const closePreview = () => {
    readingPosition.capture();
    ++readGeneration.current;
    setReading(false);
    setOpenDocument(null);
    displayedPage.current = null;
    setPage(null);
  };
  const previewDocument = (doc: CompiledKnowledgeDocument) => {
    if (displayedPage.current?.id !== doc.id) {
      displayedPage.current = null;
      setPage(null);
    }
    setOpenDocument(doc);
    void read(doc);
  };
  const chooseFolder = (source: string, path: string) => {
    setSourceId(source);
    void load(source, activeQuery, 0, path);
  };
  return (
    <section
      className={`knowledge-config compiled-knowledge ${"v2-knowledge-browser"}`}
      aria-label="编译结果与知识点"
      aria-busy={loading || reading}
    >
      <form
        className="compiled-knowledge-toolbar compiled-knowledge-searchbar"
        role="search"
        aria-label="知识点搜索"
        onSubmit={(event) => {
          event.preventDefault();
          void load(sourceId, query, 0, folder);
        }}
      >
        <label>
          <span className="sr-only">搜索知识点</span>
          <input
            type="search"
            maxLength={160}
            value={query}
            placeholder="课程名、知识点或公式关键词"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <Button
          type="submit"
          variant="ghost"
          size="icon"
          aria-label="搜索正文"
          title="搜索正文"
          disabled={loading}
        >
          <Search aria-hidden="true" />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="刷新结果"
          title="刷新结果"
          disabled={loading}
          onClick={() => void refresh()}
        >
          <RefreshCw aria-hidden="true" />
        </Button>
        {toolbarActions && (
          <div className="knowledge-automatic-toolbar">{toolbarActions}</div>
        )}
      </form>
      {error && <p role="alert">{error}</p>}
      {backgroundError && (
        <p role="alert">{backgroundError}，已保留当前目录。</p>
      )}
      <p role="status" className="sr-only">
        {loading
          ? "正在加载目录…"
          : reading
            ? "正在读取正文…"
            : search
              ? `找到 ${search.count} 份结果`
              : "正在读取编译结果…"}
      </p>
      {[...new Set([...sourceIssues, ...(search?.issues ?? [])])].map(
        (issue) => (
          <p key={issue} role="alert">
            {issue}
          </p>
        ),
      )}
      {search?.truncated && (
        <p role="alert">结果范围不完整，请缩小搜索范围或进入课程目录。</p>
      )}

      {
        <>
          <V2KnowledgeFiles
            folders={folders}
            search={search}
            folder={folder}
            sourceId={sourceId}
            query={activeQuery}
            loading={loading}
            loadError={
              listError ||
              (search?.count === 0
                ? [...sourceIssues, ...(search.issues ?? [])].join("；")
                : "")
            }
            onRetry={() => refresh()}
            emptyAction={
              onConfigure && (
                <Button variant="outline" onClick={onConfigure}>
                  配置知识库生成
                </Button>
              )
            }
            selectedId={openDocument?.id ?? page?.id}
            onSelectFolder={chooseFolder}
            onPreview={previewDocument}
            onNext={() =>
              void load(sourceId, activeQuery, search?.next_offset ?? 0, folder)
            }
            onFirst={
              searchOffset > 0
                ? () => void load(sourceId, activeQuery, 0, folder)
                : undefined
            }
          />
          {openDocument && (
            <FloatingDocumentPreview
              title={documentTitle(openDocument)}
              detail={
                page && (
                  <KnowledgeDocumentInfo
                    status={documentStatus(page)}
                    section={page.section}
                    citation={page.citation}
                  />
                )
              }
              onClose={closePreview}
              actions={
                <>
                  <Button
                    variant="ghost"
                    disabled={reading || !page}
                    onClick={() => page && void read(page, 0, false, true)}
                  >
                    从头阅读
                  </Button>
                  <Button
                    variant="ghost"
                    onClick={() => void open(openDocument)}
                  >
                    在本地显示
                  </Button>
                </>
              }
            >
              {reading && !page ? (
                <div className="v2-empty" role="status">
                  正在读取文件…
                </div>
              ) : (
                <KnowledgeDocumentReader
                  page={page}
                  reading={reading}
                  position={readingPosition}
                  onContinue={() =>
                    page && void read(page, page.next_offset ?? 0, true)
                  }
                />
              )}
              {error && (
                <p className="v2-file-preview-error" role="alert">
                  {error}
                  <Button
                    variant="ghost"
                    onClick={() => void read(openDocument)}
                  >
                    重试
                  </Button>
                </p>
              )}
            </FloatingDocumentPreview>
          )}
        </>
      }
    </section>
  );
}
