import { ArrowUp, BookOpen, RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FloatingDocumentPreview } from "@/components/FloatingDocumentPreview";
import { KnowledgeDocumentReader } from "@/components/KnowledgeDocumentReader";
import { browseCourseWiki } from "@/lib/api";
import { knowledgeTextLength } from "@/lib/compiledKnowledgeCopy";
import type {
  CompiledKnowledgePage,
  CourseWikiCourse,
  CourseWikiDirectory,
  CourseWikiPage,
} from "@/lib/types";
import { Button, EmptyState, ErrorState, LoadingState } from "@/ui";

function publication(course: CourseWikiCourse) {
  if (
    course.status === "completed" &&
    course.coverage === "complete" &&
    course.published_count === course.document_count
  )
    return "已完整发布";
  if (course.published_count > 0) return "部分已发布 · 可阅读";
  return course.status === "failed" ? "发布未完成" : "待发布";
}
function readable(course: CourseWikiCourse) {
  return Boolean(
    course.page_id &&
      course.published_count > 0 &&
      ["completed", "partial"].includes(course.status),
  );
}
type ReadPlan = {
  course: CourseWikiCourse;
  id: string;
  title: string;
  offset: number;
  append: boolean;
};

export function CourseWikiBrowser({
  onConfigure,
}: {
  onConfigure?: () => void;
} = {}) {
  const [query, setQuery] = useState("");
  const [directory, setDirectory] = useState<CourseWikiDirectory | null>(null);
  const [selected, setSelected] = useState<CourseWikiCourse | null>(null);
  const [loading, setLoading] = useState(false);
  const [listError, setListError] = useState("");
  const [listMessage, setListMessage] = useState("");
  const [open, setOpen] = useState<ReadPlan | null>(null);
  const [page, setPage] = useState<CourseWikiPage | null>(null);
  const [reading, setReading] = useState(false);
  const [readError, setReadError] = useState("");
  const [readMessage, setReadMessage] = useState("");
  const listOwner = useRef(0),
    readOwner = useRef(0);
  const listRequest = useRef<AbortController | null>(null),
    readRequest = useRef<AbortController | null>(null);
  const listPlan = useRef({ query: "", offset: 0 });
  const readPlan = useRef<ReadPlan | null>(null),
    displayed = useRef<CourseWikiPage | null>(null);
  const reader = useRef<HTMLDivElement>(null);
  const close = () => {
    ++readOwner.current;
    readRequest.current?.abort();
    setOpen(null);
    setPage(null);
    displayed.current = null;
    setReading(false);
    setReadError("");
    setReadMessage("");
  };
  const load = useCallback(async (keywords = "", offset = 0) => {
    const owner = ++listOwner.current;
    listRequest.current?.abort();
    ++readOwner.current;
    readRequest.current?.abort();
    const controller = new AbortController();
    listRequest.current = controller;
    listPlan.current = { query: keywords, offset };
    setSelected(null);
    setOpen(null);
    setPage(null);
    displayed.current = null;
    setReading(false);
    setLoading(true);
    setListError("");
    setListMessage("");
    try {
      const result = await browseCourseWiki(
        { query: keywords, offset, limit: 8 },
        controller.signal,
      );
      if (owner === listOwner.current) setDirectory(result);
    } catch (error) {
      if (owner === listOwner.current && !controller.signal.aborted)
        setListError(
          error instanceof Error ? error.message : "Wiki 目录读取失败",
        );
    } finally {
      if (owner === listOwner.current) setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load();
    return () => {
      ++listOwner.current;
      ++readOwner.current;
      listRequest.current?.abort();
      readRequest.current?.abort();
    };
  }, [load]);
  const read = async (plan: ReadPlan) => {
    const owner = ++readOwner.current;
    readRequest.current?.abort();
    const controller = new AbortController();
    readRequest.current = controller;
    readPlan.current = plan;
    setOpen(plan);
    setReading(true);
    setReadError("");
    setReadMessage("");
    if (!plan.append) {
      displayed.current = null;
      setPage(null);
    }
    try {
      const result = await browseCourseWiki(
        {
          page_id: plan.id,
          course_id: plan.course.course_id,
          term_id: plan.course.term_id,
          offset: plan.offset,
          max_chars: 12000,
        },
        controller.signal,
      );
      if (owner !== readOwner.current) return;
      const end = result.offset + knowledgeTextLength(result.text);
      if (
        result.id !== plan.id ||
        result.offset !== plan.offset ||
        result.course_id !== plan.course.course_id ||
        result.term_id !== plan.course.term_id ||
        !["completed", "partial"].includes(result.status) ||
        !Number.isInteger(result.total_chars) ||
        end > result.total_chars ||
        (result.next_offset !== null &&
          (result.next_offset !== end ||
            result.next_offset <= result.offset)) ||
        (result.next_offset === null && end !== result.total_chars)
      )
        throw new Error("Wiki 正文或分页已变化，请重新打开；已读取正文保留。");
      const previous = displayed.current;
      if (
        plan.append &&
        (!previous ||
          previous.id !== result.id ||
          previous.offset + knowledgeTextLength(previous.text) !==
            result.offset ||
          previous.total_chars !== result.total_chars ||
          previous.content_sha256 !== result.content_sha256 ||
          previous.citation !== result.citation ||
          previous.source_ids.join("\0") !== result.source_ids.join("\0"))
      )
        throw new Error("Wiki 版本或来源已变化，请重新打开；已读取正文保留。");
      const next =
        plan.append && previous
          ? {
              ...result,
              offset: previous.offset,
              text: previous.text + result.text,
            }
          : result;
      displayed.current = next;
      setPage(next);
      if (result.topics?.length)
        setSelected((current) =>
          current?.id === plan.course.id
            ? { ...current, topics: result.topics ?? [] }
            : current,
        );
    } catch (error) {
      if (owner === readOwner.current && !controller.signal.aborted)
        setReadError(
          error instanceof Error ? error.message : "Wiki 正文读取失败",
        );
    } finally {
      if (owner === readOwner.current) setReading(false);
    }
  };
  const adapted = useMemo<CompiledKnowledgePage | null>(
    () =>
      page
        ? {
            ...page,
            source_id: "course-wiki",
            source_name: "课程 Wiki",
            relative_path: page.citation,
            section: "课程 Wiki",
            status: "completed",
          }
        : null,
    [page],
  );
  const topics = page?.topics ?? selected?.topics ?? [];
  return (
    <section
      className="knowledge-config compiled-knowledge v2-knowledge-browser"
      aria-label="课程 Wiki 目录"
      aria-busy={loading}
    >
      <form
        className="compiled-knowledge-toolbar compiled-knowledge-searchbar"
        role="search"
        aria-label="Wiki 课程搜索"
        onSubmit={(event) => {
          event.preventDefault();
          void load(query.trim());
        }}
      >
        <label>
          <span className="sr-only">搜索 Wiki 课程</span>
          <input
            type="search"
            maxLength={160}
            value={query}
            placeholder="搜索课程或概念"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <Button
          type="submit"
          variant="ghost"
          size="icon"
          aria-label="搜索 Wiki"
        >
          <Search />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="刷新 Wiki"
          onClick={() =>
            void load(listPlan.current.query, listPlan.current.offset)
          }
        >
          <RefreshCw />
        </Button>
        {loading && (
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              ++listOwner.current;
              listRequest.current?.abort();
              setLoading(false);
              setListMessage("已取消目录读取，已有结果保留。");
            }}
          >
            取消读取
          </Button>
        )}
      </form>
      {listMessage && <p role="status">{listMessage}</p>}
      {listError && (
        <ErrorState
          message={listError}
          retry={() => load(listPlan.current.query, listPlan.current.offset)}
        />
      )}
      {directory?.issues.map((issue) => (
        <p key={issue} role="alert">
          {issue}
        </p>
      ))}
      {directory && !directory.catalog_complete && (
        <p role="status">来源目录尚未完整扫描；仅展示当前可核对的发布覆盖。</p>
      )}
      {loading ? (
        <LoadingState label="正在读取 Wiki 目录…" />
      ) : selected ? (
        <section
          className="v2-knowledge-directory-content"
          aria-label="当前课程 Wiki"
        >
          <nav className="v2-file-path" aria-label="Wiki 课程路径">
            <Button
              variant="ghost"
              onClick={() => {
                close();
                setSelected(null);
              }}
            >
              <ArrowUp />
              返回课程目录
            </Button>
            <span>
              {selected.term} / {selected.course}
            </span>
          </nav>
          <p role="status">
            {publication(selected)} · 来源覆盖 {selected.published_count}/
            {selected.document_count}
          </p>
          {selected.error && (
            <p role="alert">{selected.error} 已发布页面仍可阅读。</p>
          )}
          {readable(selected) ? (
            <>
              <Button
                variant="outline"
                onClick={() =>
                  void read({
                    course: selected,
                    id: selected.page_id as string,
                    title: selected.course,
                    offset: 0,
                    append: false,
                  })
                }
              >
                <BookOpen />
                阅读课程概览
              </Button>
              <div
                className="v2-knowledge-file-scroll"
                role="list"
                aria-label="Wiki 概念列表"
              >
                {selected.topics.map((topic) => (
                  <div key={topic.id} role="listitem">
                    <button
                      type="button"
                      className="v2-knowledge-file-row"
                      onClick={() =>
                        void read({
                          course: selected,
                          id: topic.id,
                          title: topic.title,
                          offset: 0,
                          append: false,
                        })
                      }
                    >
                      <BookOpen />
                      <span>
                        <strong>{topic.title}</strong>
                      </span>
                    </button>
                  </div>
                ))}
              </div>
              {selected.more_topics && <p>更多概念可在课程概览中查看。</p>}
            </>
          ) : (
            <EmptyState
              title="Wiki 尚未发布"
              description="可先在资料 Markdown 页阅读已有课件；自动同步会继续处理未完成来源。"
            />
          )}
        </section>
      ) : directory?.items.length ? (
        <>
          <div
            className="v2-knowledge-file-scroll"
            role="list"
            aria-label="Wiki 课程列表"
          >
            {directory.items.map((course) => (
              <div key={course.id} role="listitem">
                <button
                  type="button"
                  className="v2-knowledge-folder-row"
                  onClick={() => {
                    close();
                    setSelected(course);
                  }}
                >
                  <BookOpen />
                  <span>
                    <strong>{course.course}</strong>
                    <small>{course.term}</small>
                  </span>
                  <small>
                    {publication(course)} · 来源覆盖 {course.published_count}/
                    {course.document_count}
                  </small>
                </button>
              </div>
            ))}
          </div>
          <div className="v2-knowledge-file-pagination">
            {listPlan.current.offset > 0 && (
              <Button
                variant="ghost"
                onClick={() => void load(listPlan.current.query)}
              >
                返回首组课程
              </Button>
            )}
            {directory.next_offset !== null && (
              <Button
                variant="ghost"
                onClick={() =>
                  void load(listPlan.current.query, directory.next_offset ?? 0)
                }
              >
                下一组课程
              </Button>
            )}
          </div>
        </>
      ) : (
        !listError &&
        (directory?.issues.length ? (
          <ErrorState
            message={directory.issues.join("；")}
            retry={() => load(listPlan.current.query)}
          />
        ) : (
          <EmptyState
            title="暂无课程 Wiki"
            description={
              listPlan.current.query
                ? "未找到匹配课程，请调整关键词。"
                : "开启课件自动同步后，已审校批次会逐步发布；资料 Markdown 可继续阅读。"
            }
            action={
              !listPlan.current.query && onConfigure ? (
                <Button variant="outline" onClick={onConfigure}>
                  配置知识库生成
                </Button>
              ) : undefined
            }
          />
        ))
      )}
      {open && (
        <FloatingDocumentPreview
          title={open.title}
          onClose={close}
          detail={
            <span>
              {page?.status === "partial" || open.course.status === "partial"
                ? "部分已发布，当前页面可阅读"
                : "已发布页面"}{" "}
              · 来源覆盖 {open.course.published_count}/
              {open.course.document_count}
            </span>
          }
          actions={
            <>
              {reading ? (
                <Button
                  variant="ghost"
                  onClick={() => {
                    ++readOwner.current;
                    readRequest.current?.abort();
                    setReading(false);
                    setReadMessage("已取消正文读取，已有正文保留。");
                  }}
                >
                  取消读取
                </Button>
              ) : (
                <Button
                  variant="ghost"
                  onClick={() =>
                    void read({ ...open, offset: 0, append: false })
                  }
                >
                  从头阅读
                </Button>
              )}
            </>
          }
        >
          {reading && !page ? (
            <LoadingState label="正在读取 Wiki 正文…" />
          ) : (
            <KnowledgeDocumentReader
              page={adapted}
              reading={reading}
              position={{ ref: reader, onScroll: () => {} }}
              onContinue={() =>
                page &&
                void read({
                  ...open,
                  offset: page.next_offset ?? 0,
                  append: true,
                })
              }
            />
          )}
          {readMessage && (
            <p role="status">
              {readMessage}{" "}
              <Button
                variant="ghost"
                onClick={() => readPlan.current && void read(readPlan.current)}
              >
                重新读取
              </Button>
            </p>
          )}
          {readError && (
            <ErrorState
              message={readError}
              retry={() =>
                readPlan.current ? read(readPlan.current) : undefined
              }
            />
          )}
          {!!topics.length && (
            <nav aria-label="Wiki 概念导航">
              {topics.map((topic) => (
                <Button
                  key={topic.id}
                  variant="ghost"
                  onClick={() =>
                    void read({
                      course: open.course,
                      id: topic.id,
                      title: topic.title,
                      offset: 0,
                      append: false,
                    })
                  }
                >
                  {topic.title}
                </Button>
              ))}
            </nav>
          )}
        </FloatingDocumentPreview>
      )}
    </section>
  );
}
