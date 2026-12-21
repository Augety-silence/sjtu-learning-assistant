// @vitest-environment jsdom
import { createRef } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { KnowledgeDocumentReader } from "@/components/KnowledgeDocumentReader";
import { wikiTopicKind } from "@/components/wikiTopicKind";
import type { CompiledKnowledgePage } from "@/lib/types";
import { cleanup, fireEvent, render, screen } from "@/test/render";

const source = "a".repeat(64);
const page: CompiledKnowledgePage = {
  id: "wiki",
  source_id: "wiki",
  source_name: "Wiki",
  relative_path: "wiki.md",
  title: "课程概览",
  status: "completed",
  section: "概览",
  citation: "Wiki",
  offset: 0,
  next_offset: null,
  total_chars: 100,
  truncated: false,
  source_ids: [source],
  text: `---\nsource: private\n---\n# 学习概览\n\n重要结论 [source:${source}]\n\n$E=mc^2$`,
};
afterEach(cleanup);
it("引用显示短编号，点击读取原文，不展示内部哈希或元数据", () => {
  const read = vi.fn();
  render(
    <KnowledgeDocumentReader
      page={page}
      reading={false}
      position={{ ref: createRef(), onScroll: () => {} }}
      onContinue={() => {}}
      onSource={read}
    />,
  );
  fireEvent.click(screen.getByRole("link", { name: "来源 1" }));
  expect(read).toHaveBeenCalledWith(source);
  expect(document.body.textContent).not.toContain(source);
  expect(document.body.textContent).not.toContain("private");
  expect(screen.getByRole("heading", { name: "学习概览" })).toBeTruthy();
  expect(document.querySelector(".katex")).toBeTruthy();
});
it("未能核验的引用保留待核提示，不编造来源链接", () => {
  render(
    <KnowledgeDocumentReader
      page={{ ...page, source_ids: [] }}
      reading={false}
      position={{ ref: createRef(), onScroll: () => {} }}
      onContinue={() => {}}
    />,
  );
  expect(screen.getByText(/来源待核/)).toBeTruthy();
  expect(screen.queryByRole("link", { name: /来源/ })).toBeNull();
  expect(document.body.textContent).not.toContain(source);
});
it("知识点按可辨识的学习特征分类", () => {
  expect(wikiTopicKind("项目实验").id).toBe("practice");
  expect(wikiTopicKind("回归模型").id).toBe("method");
  expect(wikiTopicKind("概率定理").id).toBe("theory");
  expect(wikiTopicKind("双端队列").id).toBe("concept");
});
