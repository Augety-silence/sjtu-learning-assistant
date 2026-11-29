// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { KnowledgeCompilerView } from "@/components/KnowledgeCompilerView";
import { cleanup, fireEvent, render, screen } from "@/test/render";

vi.mock("@/components/CompiledKnowledgeBrowser", () => ({
  CompiledKnowledgeBrowser: ({
    toolbarActions,
  }: {
    toolbarActions: React.ReactNode;
  }) => <section aria-label="课程资料">{toolbarActions}课程文件</section>,
}));
vi.mock("@/components/CourseMarkdownSyncPanel", () => ({
  CourseMarkdownSyncPanel: () => <section>自动编译开关</section>,
}));
afterEach(cleanup);
it("浏览已有课程产物，默认不展示手动编译和 MCP 配置", () => {
  render(<KnowledgeCompilerView />);
  expect(screen.getByLabelText("课程资料")).toBeTruthy();
  for (const text of [
    "编译设置与任务",
    "素材目录",
    "输出目录",
    "外部 AI 接入",
    "自动编译开关",
  ])
    expect(screen.queryByText(text)).toBeNull();
});
it("自动同步配置按需浮层展开，关闭后仍可浏览文件", () => {
  render(<KnowledgeCompilerView />);
  fireEvent.click(screen.getByRole("button", { name: "自动同步" }));
  expect(
    screen.getByRole("dialog", { name: "课件自动同步" }).textContent,
  ).toContain("自动编译开关");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByLabelText("课程资料")).toBeTruthy();
});
