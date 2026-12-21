// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@/test/render";
import { V2KnowledgeFiles } from "@/v2/KnowledgeFiles";

afterEach(cleanup);

it("同名学期无法合并时明确显示各自来源，点击保持准确来源", () => {
  const onSelect = vi.fn();
  render(
    <V2KnowledgeFiles
      folders={[
        {
          source_id: "archive",
          path: "2026-2027 Fall",
          name: "2026-2027 Fall",
          count: 379,
          source_names: ["归档课件"],
        },
        {
          source_id: "temporary",
          path: "2026-2027 Fall",
          name: "2026-2027 Fall",
          count: 103,
          source_names: ["临时下载"],
        },
      ]}
      search={{
        items: [],
        count: 0,
        next_offset: null,
        issues: [],
        truncated: false,
      }}
      folder=""
      sourceId=""
      query=""
      loading={false}
      onSelectFolder={onSelect}
      onPreview={vi.fn()}
      onNext={vi.fn()}
    />,
  );
  const list = screen.getByRole("list", { name: "知识库文件列表" });
  const temporary = within(list).getByRole("button", {
    name: /2026-2027 Fall · 临时下载/,
  });
  expect(
    within(list).getByRole("button", { name: /2026-2027 Fall · 归档课件/ }),
  ).toBeTruthy();
  temporary.click();
  expect(onSelect).toHaveBeenCalledWith("temporary", "2026-2027 Fall");
});
