import type { CompiledKnowledgeDocument, CourseWikiCourse } from "@/lib/types";

const sourceId = "automatic-courses";
const sourceName = "课程知识库";
const folderName = "文本分析与大模型";
const content =
  "# 文本表示与分类\n\n## 本讲知识点\n\n词袋模型将文本映射到词频向量，TF-IDF 进一步考虑词语在语料中的区分度。\n\n| 方法 | 对比维度 |\n| --- | --- |\n| 词袋 | 词频和稀疏性 |\n| TF-IDF | 逆文档频率 |\n\n## 实验要求\n\n固定训练与验证划分，报告宏平均 F1，并分析误分类样本。\n\n本页使用合成课程内容。";
export function createKnowledgePreview() {
  const documents: CompiledKnowledgeDocument[] = Array.from(
    { length: 28 },
    (_, i) => ({
      id: String(i + 1).padStart(32, "0"),
      source_id: sourceId,
      source_name: sourceName,
      title: `第${i + 1}讲 · ${i === 2 ? "文本表示与分类" : "课程讲义"}.md`,
      relative_path: `${folderName}/${i >= 24 ? "练习/" : ""}第${i + 1}讲.md`,
      folder: `${folderName}${i >= 24 ? "/练习" : ""}`,
      status: "completed",
      match_offset: 0,
      snippet: "词袋模型、TF-IDF 与文本分类的实验要求",
    }),
  );
  const wikiCourses: CourseWikiCourse[] = [
    {
      id: "a".repeat(32),
      course: "文本分析与大模型 · AI 仿真",
      term: "演示学期",
      term_id: "term:30",
      course_id: "preview-1",
      status: "completed",
      coverage: "complete",
      page_id: "b".repeat(32),
      topics: [{ id: "c".repeat(32), title: "文本表示 · AI 仿真" }],
      document_count: 3,
      compiled_count: 3,
      published_count: 3,
    },
    {
      id: "d".repeat(32),
      course: "文本分类 · AI 仿真",
      term: "演示学期",
      term_id: "term:30",
      course_id: "preview-2",
      status: "partial",
      coverage: "partial",
      page_id: "e".repeat(32),
      topics: [{ id: "f".repeat(32), title: "验证划分 · AI 仿真" }],
      document_count: 4,
      compiled_count: 4,
      published_count: 2,
    },
  ];
  return (action: string, payload: Record<string, unknown>): unknown => {
    if (action === "compiled_knowledge_wiki") {
      if (payload.page_id) {
        const course = wikiCourses.find(
          (item) =>
            item.page_id === payload.page_id ||
            item.topics.some((topic) => topic.id === payload.page_id),
        );
        if (!course) throw new Error("仿真 Wiki 页面不存在");
        const text =
          "# 课程 Wiki · AI 仿真\n\n本页为 AI 仿真输出，用于体验已发布概念与来源覆盖，不代表真实课程 Wiki 已构建。\n\n## 文本表示与验证\n\n词袋与 TF-IDF 可作文本分类基线；固定训练和验证划分，分析误分类样本。\n\n部分课程仅展示已批准来源，未发布资料仍待处理。";
        const characters = Array.from(text),
          offset = Math.max(0, Number(payload.offset || 0)),
          limit = Math.max(1, Number(payload.max_chars || 12000));
        const end = Math.min(characters.length, offset + limit);
        return {
          id: String(payload.page_id),
          title: course.course,
          text: characters.slice(offset, end).join(""),
          offset,
          next_offset: end < characters.length ? end : null,
          total_chars: characters.length,
          content_sha256: "a".repeat(64),
          source_ids: documents
            .slice(0, course.published_count)
            .map((doc) => doc.id),
          citation: "Wiki/AI仿真/index.md",
          term_id: course.term_id,
          course_id: course.course_id,
          status: course.status,
          topics: course.topics,
          truncated: end < characters.length,
        };
      }
      const query = String(payload.query || "")
        .trim()
        .toLowerCase();
      const matching = wikiCourses.filter(
        (course) =>
          !query ||
          (course.course + course.topics.map((topic) => topic.title).join(" "))
            .toLowerCase()
            .includes(query),
      );
      const offset = Math.max(0, Number(payload.offset || 0)),
        limit = Math.max(1, Number(payload.limit || 8));
      return {
        items: matching.slice(offset, offset + limit),
        count: matching.length,
        next_offset: offset + limit < matching.length ? offset + limit : null,
        issues: [],
        catalog_complete: true,
        truncated: false,
      };
    }
    if (action === "compiled_knowledge_sources")
      return {
        items: [
          {
            id: sourceId,
            name: sourceName,
            kind: "automatic",
            root: "课程知识库",
            count: documents.length,
          },
        ],
        count: documents.length,
        issues: [],
        truncated: false,
      };
    if (action === "compiled_knowledge_search") {
      const query = String(payload.query ?? "").toLowerCase();
      const matching = documents.filter(
        (doc) =>
          (!payload.source_id || payload.source_id === doc.source_id) &&
          (!query ||
            `${doc.title} ${doc.snippet} ${content}`
              .toLowerCase()
              .includes(query)) &&
          (payload.direct_children
            ? doc.folder === String(payload.folder || "")
            : !payload.folder ||
              doc.folder === payload.folder ||
              doc.folder?.startsWith(`${payload.folder}/`)),
      );
      const offset = Number(payload.offset || 0),
        limit = Number(payload.limit || 20);
      return {
        items: matching.slice(offset, offset + limit),
        count: matching.length,
        next_offset: offset + limit < matching.length ? offset + limit : null,
        issues: [],
        truncated: false,
        folders: query
          ? []
          : [
              {
                source_id: sourceId,
                path: folderName,
                name: folderName,
                count: 28,
              },
              {
                source_id: sourceId,
                path: `${folderName}/练习`,
                name: "练习",
                count: 4,
              },
            ],
      };
    }
    if (action === "compiled_knowledge_read") {
      const doc = documents.find((d) => d.id === payload.document_id);
      if (!doc) throw new Error("演示文档不存在");
      const offset = Number(payload.offset || 0),
        limit = Number(payload.limit || 12000);
      return {
        ...doc,
        content_sha256: "c".repeat(64),
        text: content.slice(offset, offset + limit),
        citation: doc.relative_path,
        section: "正文",
        offset,
        next_offset: offset + limit < content.length ? offset + limit : null,
        total_chars: content.length,
        truncated: false,
      };
    }
    return undefined;
  };
}
