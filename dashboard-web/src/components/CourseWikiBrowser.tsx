import { BookOpen, RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FloatingDocumentPreview } from "@/components/FloatingDocumentPreview";
import { KnowledgeDocumentReader } from "@/components/KnowledgeDocumentReader";
import { wikiTopicKind } from "@/components/wikiTopicKind";
import { browseCourseWiki, readCompiledKnowledge } from "@/lib/api";
import { knowledgeTextLength } from "@/lib/compiledKnowledgeCopy";
import type {
  CompiledKnowledgePage,
  CourseWikiCourse,
  CourseWikiDirectory,
  CourseWikiPage,
  CourseWikiTopic,
} from "@/lib/types";
import { Button, EmptyState, ErrorState, LoadingState } from "@/ui";
import "@/components/knowledge-reading.css";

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
  const [sourceId, setSourceId] = useState<string | null>(null);
  const [sourcePage, setSourcePage] = useState<CompiledKnowledgePage | null>(
    null,
  );
  const sourceDisplayed = useRef<CompiledKnowledgePage | null>(null);
  const [readError, setReadError] = useState("");
  const [readMessage, setReadMessage] = useState("");
  const listOwner = useRef(0),
    readOwner = useRef(0);
  const listRequest = useRef<AbortController | null>(null),
    readRequest = useRef<AbortController | null>(null);
  const listPlan = useRef({ query: "", offset: 0 });
  const [selectedCourseId, setSelectedCourseId] = useState("");
  const readPlan = useRef<ReadPlan | null>(null),
    displayed = useRef<CourseWikiPage | null>(null);
  const reader = useRef<HTMLDivElement>(null);
  const close = () => {
    ++readOwner.current;
    readRequest.current?.abort();
    setOpen(null);
    setSourceId(null);
    setSourcePage(null);
    sourceDisplayed.current = null;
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
    setSelectedCourseId("");
    setOpen(null);
    setSourceId(null);
    setSourcePage(null);
    sourceDisplayed.current = null;
    setPage(null);
    displayed.current = null;
    setReading(false);
    setLoading(true);
    setListError("");
    setListMessage("");
    try {
      let currentOffset = offset;
      const accumulated: CourseWikiCourse[] = [];
      const issues = new Set<string>();
      let catalogComplete = true;
      const seen = new Set<string>();
      // 目录只读取概念元数据；后台自动接续全部页，不等待逐个读取正文。
      for (let batch = 0; batch < 100; batch += 1) {
        const result = await browseCourseWiki(
          {
            query: keywords,
            offset: currentOffset,
            limit: 20,
            scope: "current_term",
            include_topics: "all",
          },
          controller.signal,
        );
        if (owner !== listOwner.current || controller.signal.aborted) return;
        if (
          result.next_offset !== null &&
          (!Number.isInteger(result.next_offset) ||
            result.next_offset <= currentOffset)
        )
          throw new Error("Wiki 目录分页未前进，已读取的知识点保留。");
        const added = result.items.filter((course) => {
          if (seen.has(course.id)) return false;
          seen.add(course.id);
          return true;
        });
        accumulated.push(...added);
        result.issues.forEach((issue) => issues.add(issue));
        catalogComplete = catalogComplete && result.catalog_complete;
        setDirectory({
          ...result,
          items: [...accumulated],
          issues: [...issues],
          catalog_complete: catalogComplete,
        });
        if (result.next_offset === null) return;
        currentOffset = result.next_offset;
      }
      throw new Error(
        "Wiki 目录范围过大，已读取的知识点保留，请缩小搜索范围。",
      );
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
    setSourceId(null);
    setSourcePage(null);
    sourceDisplayed.current = null;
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
      const publishedTopics = result.topics ?? [];
      if (publishedTopics.length) {
        setOpen((current) =>
          current?.course.id === plan.course.id &&
          publishedTopics.length > current.course.topics.length
            ? {
                ...current,
                course: { ...current.course, topics: publishedTopics },
              }
            : current,
        );
        setSelected((current) =>
          current?.id === plan.course.id
            ? { ...current, topics: publishedTopics }
            : current,
        );
      }
    } catch (error) {
      if (owner === readOwner.current && !controller.signal.aborted)
        setReadError(
          error instanceof Error ? error.message : "Wiki 正文读取失败",
        );
    } finally {
      if (owner === readOwner.current) setReading(false);
    }
  };
  const readSource = async (id: string, offset = 0, append = false) => {
    const owner = ++readOwner.current;
    readRequest.current?.abort();
    setSourceId(id);
    if (!append) {
      setSourcePage(null);
      sourceDisplayed.current = null;
    }
    setReading(true);
    setReadError("");
    setReadMessage("");
    try {
      const result = await readCompiledKnowledge(id, offset);
      if (owner !== readOwner.current) return;
      const end = result.offset + knowledgeTextLength(result.text);
      if (
        result.id !== id ||
        result.offset !== offset ||
        end > result.total_chars ||
        (result.next_offset !== null && result.next_offset !== end)
      )
        throw new Error("引用原文分页已变化，请重新读取；已读取正文保留。");
      const previous = sourceDisplayed.current;
      if (
        append &&
        (!previous ||
          previous.id !== id ||
          previous.offset + knowledgeTextLength(previous.text) !== offset ||
          previous.content_sha256 !== result.content_sha256 ||
          previous.total_chars !== result.total_chars)
      )
        throw new Error("引用原文版本已变化，请重新读取；已读取正文保留。");
      const next =
        append && previous
          ? {
              ...result,
              offset: previous.offset,
              text: previous.text + result.text,
            }
          : result;
      sourceDisplayed.current = next;
      setSourcePage(next);
    } catch (reason) {
      if (owner === readOwner.current)
        setReadError(
          reason instanceof Error ? reason.message : "引用原文读取失败",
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
  const visibleCourses = (directory?.items ?? []).filter(
    (course) => !selectedCourseId || course.id === selectedCourseId,
  );
  const flatTopics = visibleCourses
    .flatMap((course) => course.topics.map((topic) => ({ course, topic })))
    .sort((a, b) => a.topic.title.localeCompare(b.topic.title, "zh-CN"));
  const pageTopics = page?.topics ?? [];
  const courseTopics = open?.course.topics ?? [];
  const topics: CourseWikiTopic[] =
    pageTopics.length > courseTopics.length ? pageTopics : courseTopics;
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
      {directory && !directory.catalog_complete && (
        <p role="status" className="knowledge-reading-note">
          已显示可阅读的知识点，其他资料仍在整理。
        </p>
      )}
      {loading && !directory ? (
        <LoadingState label="正在读取本学期知识点…" />
      ) : directory?.items.length ? (
        <>
          <div className="wiki-catalog-heading">
            <h2>本学期知识点</h2>
            <span>{flatTopics.length} 个知识点</span>
            <label>
              <span className="sr-only">筛选 Wiki 课程</span>
              <select
                value={selectedCourseId}
                onChange={(event) => {
                  const id = event.target.value;
                  setSelectedCourseId(id);
                  setSelected(
                    directory.items.find((course) => course.id === id) ?? null,
                  );
                }}
              >
                <option value="">全部课程</option>
                {directory.items.map((course) => (
                  <option key={course.id} value={course.id}>
                    {course.course}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <nav className="wiki-course-overviews" aria-label="课程概览">
            {visibleCourses.filter(readable).map((course) => (
              <button
                key={course.id}
                type="button"
                className="wiki-overview-link"
                onClick={() =>
                  void read({
                    course,
                    id: course.page_id as string,
                    title: course.course,
                    offset: 0,
                    append: false,
                  })
                }
              >
                <BookOpen aria-hidden="true" />
                <span>{course.course}</span>
                <span className="wiki-overview-action">课程概览</span>
              </button>
            ))}
          </nav>
          <div
            className="wiki-topic-list"
            role="list"
            aria-label="Wiki 知识点列表"
          >
            {flatTopics.map(({ course, topic }) => {
              const kind = wikiTopicKind(topic.title);
              return (
                <div
                  key={`${course.id}:${topic.id}`}
                  role="listitem"
                  className="wiki-topic-item"
                >
                  <button
                    type="button"
                    className={`wiki-topic-button wiki-topic-${kind.id}`}
                    onClick={() =>
                      void read({
                        course,
                        id: topic.id,
                        title: topic.title,
                        offset: 0,
                        append: false,
                      })
                    }
                  >
                    <span className="wiki-topic-title">{topic.title}</span>
                    <span className="wiki-topic-kind">{kind.label}</span>
                  </button>
                  <span className="wiki-topic-course">{course.course}</span>
                </div>
              );
            })}
          </div>
          {!flatTopics.length && (
            <EmptyState
              title="暂无已发布知识点"
              description={
                selected
                  ? `${selected.course}的资料仍在整理，可先阅读资料 Markdown。`
                  : "本学期课程资料仍在整理，可先阅读资料 Markdown。"
              }
            />
          )}
          {!!visibleCourses.filter((course) => !readable(course)).length && (
            <p className="knowledge-reading-note" role="status">
              {visibleCourses
                .filter((course) => !readable(course))
                .map((course) => course.course)
                .join("、")}{" "}
              · 待生成 Wiki
            </p>
          )}
          {loading && (
            <p className="knowledge-reading-note" role="status">
              正在读取其余知识点…
            </p>
          )}
        </>
      ) : (
        !loading &&
        !listError && (
          <EmptyState
            title="暂无课程 Wiki"
            description={
              listPlan.current.query
                ? "未找到匹配课程或知识点，请调整关键词。"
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
        )
      )}
      {open && (
        <FloatingDocumentPreview
          title={sourceId ? (sourcePage?.title ?? "引用原文") : open.title}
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
              {sourceId && (
                <Button
                  variant="ghost"
                  onClick={() => {
                    ++readOwner.current;
                    setSourceId(null);
                    setSourcePage(null);
                    sourceDisplayed.current = null;
                    setReading(false);
                    setReadError("");
                    setReadMessage("");
                  }}
                >
                  返回 Wiki
                </Button>
              )}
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
                    sourceId
                      ? void readSource(sourceId)
                      : void read({ ...open, offset: 0, append: false })
                  }
                >
                  从头阅读
                </Button>
              )}
            </>
          }
        >
          {reading && !(sourceId ? sourcePage : page) ? (
            <LoadingState
              label={sourceId ? "正在读取引用原文…" : "正在读取 Wiki 正文…"}
            />
          ) : (
            <KnowledgeDocumentReader
              page={sourceId ? sourcePage : adapted}
              onSource={sourceId ? undefined : (id) => void readSource(id)}
              reading={reading}
              position={{ ref: reader, onScroll: () => {} }}
              onContinue={() =>
                sourceId
                  ? sourcePage &&
                    void readSource(sourceId, sourcePage.next_offset ?? 0, true)
                  : page &&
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
                onClick={() =>
                  sourceId
                    ? void readSource(sourceId)
                    : readPlan.current && void read(readPlan.current)
                }
              >
                重新读取
              </Button>
            </p>
          )}
          {readError && (
            <ErrorState
              message={readError}
              retry={() =>
                sourceId
                  ? readSource(sourceId)
                  : readPlan.current
                    ? read(readPlan.current)
                    : undefined
              }
            />
          )}
          {!sourceId && !!topics.length && (
            <nav
              className="wiki-reader-topic-navigation"
              aria-label="Wiki 概念导航"
            >
              {topics.map((topic) => (
                <Button
                  key={topic.id}
                  variant="ghost"
                  className={`wiki-topic-button wiki-topic-${wikiTopicKind(topic.title).id}`}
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
