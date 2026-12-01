// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { CanvasReadingSettings } from "@/components/CanvasReadingSettings";
import { invoke } from "@/lib/api";
import { cleanup, fireEvent, render, screen } from "@/test/render";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
it("手动读取目录后按课程选择跳过，并能恢复全部", async () => {
  vi.mocked(invoke).mockResolvedValue({
    terms: [
      { id: "term", name: "本学期", courses: [{ id: "3", name: "课程三" }] },
    ],
  });
  const change = vi.fn();
  const view = render(
    <CanvasReadingSettings skipped={[]} busy={false} onChange={change} />,
  );
  expect(invoke).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Canvas 读取范围"));
  fireEvent.click(screen.getByRole("button", { name: "读取可见课程" }));
  fireEvent.click(
    await screen.findByRole("checkbox", { name: "跳过读取 课程三 3" }),
  );
  expect(change).toHaveBeenCalledWith(["3"]);
  view.rerender(
    <CanvasReadingSettings skipped={["3"]} busy={false} onChange={change} />,
  );
  fireEvent.click(screen.getByRole("button", { name: "恢复全部课程读取" }));
  expect(change).toHaveBeenLastCalledWith([]);
});
