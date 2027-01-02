import { RefreshCw, Search, X } from "lucide-react";
import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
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

const kinds = [
  { id: "concept", label: "概念" },
  { id: "method", label: "方法" },
  { id: "theory", label: "理论" },
  { id: "practice", label: "实践" },
] as const;

function courseCover(course: string) {
  if (/经济|金融/.test(course)) return "blue";
  if (/市场|调研/.test(course)) return "coral";
  if (/模型|数据结构|计算机/.test(course)) return "purple";
  if (/数学|建模|优化|统计/.test(course)) return "teal";
  if (/管理|会计/.test(course)) return "amber";
  if (/哲学|历史|马克思/.test(course)) return "rose";
  if (/数据库/.test(course)) return "blue";
  return "teal";
}

function publicationLabel(course: CourseWikiCourse) {
  switch (course.fallback_reason) {
    case "wiki_stale":
      return "资料已更新，待重新生成";
    case "wiki_unreadable":
      return "页面暂不可读";
    case "wiki_catalog_unavailable":
      return "目录暂不可用";
    default:
      return course.status === "failed" ? "生成失败" : "待生成 Wiki";
  }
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

// 目录可能包含数百项。编辑搜索词或阅读正文时无需重新渲染全部卡片。
const TopicGrid = memo(function TopicGrid({
  filteredTopics,
  compact,
  read,
}: {
  filteredTopics: {
    course: CourseWikiCourse;
    topic: CourseWikiTopic;
    kind: ReturnType<typeof wikiTopicKind>;
    matched: boolean;
  }[];
  compact: boolean;
  read: (plan: ReadPlan) => Promise<void>;
}) {
  return (
    <div
      className="wiki-topic-list"
      data-compact={compact}
      role="list"
      aria-label="Wiki 知识点列表"
    >
      {filteredTopics.map(({ course, topic, kind, matched }) => {
        return (
          <div
            key={`${course.id}:${topic.id}`}
            role="listitem"
            className="wiki-topic-item"
          >
            <button
              type="button"
              aria-label={`${topic.title} ${kind.label}`}
              aria-description={course.course}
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
              <span className="wiki-topic-meta">
                <span className="wiki-topic-kind">{kind.label}</span>
                <span className="wiki-topic-course">{course.course}</span>
                {matched && <span className="wiki-match">匹配</span>}
              </span>
            </button>
          </div>
        );
      })}
    </div>
  );
});

export function CourseWikiBrowser({
  onConfigure,
}: {
  onConfigure?: () => void;
} = {}) {
  const [query, setQuery] = useState("");
  const [directory, setDirectory] = useState<CourseWikiDirectory | null>(null);
  const [category, setCategory] = useState("all");
  const [compact, setCompact] = useState(false);
  const [appliedQuery, setAppliedQuery] = useState("");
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
  const wikiScroll = useRef(0);
  const navigation = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    if (sourceId || !page?.id) return;
    if (reader.current) reader.current.scrollTop = wikiScroll.current;
    navigation.current
      ?.querySelector<HTMLElement>('[aria-current="page"]')
      ?.scrollIntoView?.({
        block: "nearest",
        inline: "nearest",
      });
  }, [sourceId, page?.id]);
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
    setCategory("all");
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
        setAppliedQuery(keywords);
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
  const read = useCallback(async (plan: ReadPlan) => {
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
      wikiScroll.current = 0;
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
      }
    } catch (error) {
      if (owner === readOwner.current && !controller.signal.aborted)
        setReadError(
          error instanceof Error ? error.message : "Wiki 正文读取失败",
        );
    } finally {
      if (owner === readOwner.current) setReading(false);
    }
  }, []);
  const readSource = async (id: string, offset = 0, append = false) => {
    const owner = ++readOwner.current;
    readRequest.current?.abort();
    if (!sourceId) wikiScroll.current = reader.current?.scrollTop ?? 0;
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
  const { visibleCourses, flatTopics, counts } = useMemo(() => {
    const visibleCourses = (directory?.items ?? []).filter(
      (course) => !selectedCourseId || course.id === selectedCourseId,
    );
    const terms = appliedQuery
      .toLowerCase()
      .split(/[\s,，、;；|]+/)
      .filter(Boolean);
    const counts: Record<string, number> = { all: 0 };
    const flatTopics = visibleCourses
      .flatMap((course) =>
        course.topics.map((topic) => {
          const kind = wikiTopicKind(topic.title);
          const fields = [topic.title, ...(topic.aliases ?? [])];
          const matched = terms.some((term) =>
            fields.some((field) => field.toLowerCase().includes(term)),
          );
          counts.all++;
          counts[kind.id] = (counts[kind.id] ?? 0) + 1;
          return { course, topic, kind, matched };
        }),
      )
      .sort(
        (a, b) =>
          Number(b.matched) - Number(a.matched) ||
          a.topic.title.localeCompare(b.topic.title, "zh-CN"),
      );
    return { visibleCourses, flatTopics, counts };
  }, [directory, selectedCourseId, appliedQuery]);
  const filteredTopics = useMemo(
    () =>
      category === "all"
        ? flatTopics
        : flatTopics.filter(({ kind }) => kind.id === category),
    [flatTopics, category],
  );
  const pending = visibleCourses.filter((course) => !readable(course));
  const overview = (course: CourseWikiCourse) => {
    if (course.page_id)
      void read({
        course,
        id: course.page_id,
        title: course.course,
        offset: 0,
        append: false,
      });
  };
  const openProfile = (course: CourseWikiCourse) => {
    void read({
      course,
      id: "profile",
      title: `${course.course} · 课程基础信息`,
      offset: 0,
      append: false,
    });
  };
  const selectedCourse =
    selectedCourseId && visibleCourses.length === 1 ? visibleCourses[0] : null;
  const selectedProfile = selectedCourse?.profile;
  const hasSelectedProfileData = Boolean(
    selectedProfile &&
      (selectedProfile.contacts.length ||
        selectedProfile.schedule_and_location.length ||
        selectedProfile.grading.length ||
        selectedProfile.rules.length),
  );
  const pageTopics = page?.topics ?? [];
  const courseTopics = open?.course.topics ?? [];
  const topics: CourseWikiTopic[] =
    pageTopics.length > courseTopics.length ? pageTopics : courseTopics;
  return (
    <section
      className="compiled-knowledge wiki-browser"
      aria-label="课程 Wiki 目录"
      aria-busy={loading}
    >
      <div className="wiki-masthead">
        <div className="wiki-title">
          <h2>课程地图</h2>
          {directory && (
            <span>
              {appliedQuery ? "搜索结果" : "本学期"} · {directory.items.length}{" "}
              门课程
            </span>
          )}
        </div>
        <form
          className="wiki-search"
          role="search"
          aria-label="Wiki 课程搜索"
          onSubmit={(event) => {
            event.preventDefault();
            void load(query.trim());
          }}
        >
          <div className="wiki-field">
            <button type="submit" aria-label="搜索 Wiki" title="搜索 Wiki">
              <Search />
            </button>
            <input
              type="search"
              maxLength={160}
              value={query}
              aria-label="搜索 Wiki 课程"
              placeholder="搜索课程或概念"
              onChange={(event) => setQuery(event.target.value)}
            />
            {(query || appliedQuery) && (
              <button
                type="button"
                aria-label="清空搜索"
                onClick={() => {
                  setQuery("");
                  if (listPlan.current.query || appliedQuery) void load();
                }}
              >
                <X />
              </button>
            )}
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="刷新 Wiki"
            title="刷新 Wiki"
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
      </div>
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
          <nav className="wiki-course-overviews" aria-label="课程概览">
            {visibleCourses.filter(readable).map((course) => {
              const tone = courseCover(course.course);
              const coverageText =
                course.published_count > course.document_count
                  ? `${course.published_count} 份`
                  : `${course.published_count}/${course.document_count}`;
              const coveragePercent = Math.min(
                100,
                (100 * course.published_count) /
                  Math.max(1, course.document_count),
              );
              return (
                <button
                  key={course.id}
                  type="button"
                  className="wiki-overview-link"
                  data-cover={tone}
                  onClick={() => overview(course)}
                  aria-label={`${course.course} 课程概览，${course.topics.length} 个知识点，来源覆盖 ${coverageText}`}
                >
                  <span className="wiki-course-info">
                    <strong>{course.course}</strong>
                    <span className="wiki-course-meta">
                      <span>{course.topics.length} 个知识点</span>
                      <span>来源 {coverageText}</span>
                    </span>
                    <span className="wiki-meter" aria-hidden="true">
                      <span
                        style={{
                          width: `${coveragePercent}%`,
                        }}
                      />
                    </span>
                  </span>
                </button>
              );
            })}
          </nav>
          {!!pending.length && (
            <div className="wiki-unpublished" role="status">
              {pending.map((course) => (
                <span key={course.id}>
                  {course.course} · {publicationLabel(course)}
                </span>
              ))}
              {onConfigure && (
                <Button variant="link" size="sm" onClick={onConfigure}>
                  配置知识库生成
                </Button>
              )}
            </div>
          )}
          {selectedCourse && hasSelectedProfileData && selectedProfile && (
            <section className="wiki-course-profile" aria-label="课程基础信息">
              <div className="wiki-course-profile-head">
                <h3>{selectedCourse.course} · 课程基础信息</h3>
                {Boolean(
                  selectedCourse.profile_ref === "profile" ||
                    (selectedCourse.term_id && selectedCourse.course_id),
                ) && (
                  <button
                    type="button"
                    className="wiki-profile-full-link"
                    onClick={() => openProfile(selectedCourse)}
                  >
                    查看完整档案
                  </button>
                )}
              </div>
              <dl className="wiki-course-profile-grid">
                {!!selectedProfile.contacts.length && (
                  <div className="wiki-course-profile-row">
                    <dt>教师 / 助教</dt>
                    <dd>
                      {selectedProfile.contacts.slice(0, 4).map((c, idx) => (
                        <span
                          key={`${c.role}-${c.name}-${idx}`}
                          className="wiki-profile-chip"
                        >
                          {c.role === "ta" ? "助教" : "教师"}
                          {c.name ? ` ${c.name}` : ""}
                          {c.emails.length ? ` · ${c.emails.join(" / ")}` : ""}
                        </span>
                      ))}
                    </dd>
                  </div>
                )}
                {!!selectedProfile.schedule_and_location.length && (
                  <div className="wiki-course-profile-row">
                    <dt>时间与教室</dt>
                    <dd>
                      {selectedProfile.schedule_and_location
                        .slice(0, 2)
                        .join("；")}
                    </dd>
                  </div>
                )}
                {!!selectedProfile.grading.length && (
                  <div className="wiki-course-profile-row">
                    <dt>考核方式</dt>
                    <dd>{selectedProfile.grading[0]}</dd>
                  </div>
                )}
                {!!selectedProfile.rules.length && (
                  <div className="wiki-course-profile-row">
                    <dt>课程规则</dt>
                    <dd>
                      {selectedProfile.rules
                        .slice(0, 2)
                        .map((r) => `${r.category_label}：${r.summary}`)
                        .join("；")}
                    </dd>
                  </div>
                )}
              </dl>
            </section>
          )}
          <div className="wiki-catalog-heading">
            <h2>本学期知识点</h2>
            <div className="wiki-controls">
              <select
                value={selectedCourseId}
                aria-label="筛选 Wiki 课程"
                onChange={(event) => {
                  setSelectedCourseId(event.target.value);
                  setCategory("all");
                }}
              >
                <option value="">全部课程</option>
                {directory.items.map((course) => (
                  <option key={course.id} value={course.id}>
                    {course.course}
                  </option>
                ))}
              </select>
              <div
                className="wiki-layout-switch"
                role="group"
                aria-label="知识点布局"
              >
                <button
                  type="button"
                  aria-label="卡片视图"
                  title="卡片视图"
                  aria-pressed={!compact}
                  onClick={() => setCompact(false)}
                >
                  卡片
                </button>
                <button
                  type="button"
                  aria-label="紧凑列表"
                  title="紧凑列表"
                  aria-pressed={compact}
                  onClick={() => setCompact(true)}
                >
                  列表
                </button>
              </div>
            </div>
          </div>
          {!!flatTopics.length && (
            <div
              className="wiki-kinds"
              role="group"
              aria-label="按知识点类型筛选"
            >
              {[{ id: "all", label: "全部" }, ...kinds].map(({ id, label }) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={category === id}
                  disabled={!counts[id]}
                  onClick={() => setCategory(id)}
                >
                  {label} <span>{counts[id] ?? 0}</span>
                </button>
              ))}
            </div>
          )}
          <TopicGrid
            filteredTopics={filteredTopics}
            compact={compact}
            read={read}
          />
          {!flatTopics.length && (
            <EmptyState
              title="暂无已发布知识点"
              description={`${selectedCourseId ? (visibleCourses[0]?.course ?? "本学期") : "本学期"}的资料仍在整理，可先阅读资料 Markdown。`}
            />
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
              · 来源覆盖{" "}
              {open.course.published_count > open.course.document_count
                ? `${open.course.published_count} 份`
                : `${open.course.published_count}/${open.course.document_count}`}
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
          <div className="wiki-reader">
            <div className="wiki-reader-main">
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
                        void readSource(
                          sourceId,
                          sourcePage.next_offset ?? 0,
                          true,
                        )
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
            </div>
            {!sourceId && (!!topics.length || open.id === "profile") && (
              <aside className="wiki-reader-aside">
                {open.course.page_id && (
                  <button
                    type="button"
                    className="wiki-map-link"
                    aria-current={
                      open.id === open.course.page_id ? "page" : undefined
                    }
                    onClick={() => overview(open.course)}
                  >
                    课程概览
                  </button>
                )}
                {Boolean(
                  open.course.profile_ref === "profile" ||
                    (open.course.term_id && open.course.course_id),
                ) && (
                  <button
                    type="button"
                    className="wiki-map-link"
                    aria-current={open.id === "profile" ? "page" : undefined}
                    onClick={() => openProfile(open.course)}
                  >
                    课程基础信息
                  </button>
                )}
                <nav
                  ref={navigation}
                  className="wiki-reader-topic-navigation"
                  aria-label="Wiki 概念导航"
                >
                  {topics.map((topic) => (
                    <button
                      type="button"
                      key={topic.id}
                      aria-current={topic.id === open.id ? "page" : undefined}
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
                    </button>
                  ))}
                </nav>
              </aside>
            )}
          </div>
        </FloatingDocumentPreview>
      )}
    </section>
  );
}
