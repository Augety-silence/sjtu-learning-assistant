// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AIBrowserPanel } from "@/components/AIBrowserPanel";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));
beforeEach(() => {
  localStorage.clear();
  invoke.mockImplementation(
    async (name: string, args: Record<string, unknown>) => {
      if (name === "campus_web_access") return { mode: args.mode };
      return {
        supported: true,
        access_mode: "full",
        sites: [
          { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn" },
        ],
        states: [
          {
            profile: "default",
            site: "drive",
            phase: "loaded",
            host: "pan.sjtu.edu.cn",
            url: "https://pan.sjtu.edu.cn/files",
            auth: "signed_in",
            quality: { controls: 12, has_text: true },
          },
        ],
      };
    },
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});
it("shows live identity and desktop policy without cloud binding confusion", async () => {
  render(<AIBrowserPanel onClose={() => {}} busy={false} />);
  await waitFor(() =>
    expect(screen.getByRole("status").getAttribute("aria-label")).toContain(
      "已登录",
    ),
  );
  expect(
    (screen.getByLabelText("当前网页地址") as HTMLInputElement).value,
  ).toBe("https://pan.sjtu.edu.cn/files");
  expect(screen.queryByLabelText("浏览器账户")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "浏览器选项" }));
  expect((screen.getByLabelText("完全访问") as HTMLInputElement).checked).toBe(
    true,
  );
  fireEvent.click(screen.getByLabelText("先确认后执行"));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_web_access", {
      mode: "confirm",
    }),
  );
});
it("detaches and can return the same browser panel", async () => {
  render(<AIBrowserPanel onClose={() => {}} busy={true} />);
  fireEvent.click(screen.getByLabelText("弹出浏览器"));
  expect(screen.getByText("页面已弹出，AI 仍可使用此会话。")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "嵌回右侧" }));
  expect(screen.queryByText("页面已弹出，AI 仍可使用此会话。")).toBeNull();
});
