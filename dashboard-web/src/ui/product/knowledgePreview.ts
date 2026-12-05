import type { CompiledKnowledgeDocument } from "@/lib/types";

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
  return (action: string, payload: Record<string, unknown>): unknown => {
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
