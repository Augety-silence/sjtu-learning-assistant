// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AIConfigInput } from "@/components/AIConfigInput";
import { maskAiConfigInput } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  maskAiConfigInput: vi.fn(),
  listDrive: vi.fn(),
}));
it("敏感输入只交给本地脱敏入口，草稿得到引用并清除密码框", async () => {
  const onText = vi.fn();
  vi.mocked(maskAiConfigInput).mockResolvedValue({
    text: "已脱敏 [masked_config_" + "a".repeat(32) + "]",
  });
  render(<AIConfigInput sessionId="session" onText={onText} />);
  fireEvent.click(screen.getByRole("button", { name: "输入敏感配置" }));
  fireEvent.change(screen.getByLabelText("API Key / Token"), {
    target: { value: "synthetic-private-value" },
  });
  fireEvent.click(screen.getByRole("button", { name: "加入草稿" }));
  await screen.findByRole("button", { name: "输入敏感配置" });
  await vi.waitFor(() =>
    expect(onText).toHaveBeenCalledWith(
      expect.stringContaining("[masked_config_"),
    ),
  );
  expect(onText.mock.calls.flat().join()).not.toContain(
    "synthetic-private-value",
  );
  expect(screen.queryByLabelText("API Key / Token")).toBeNull();
});
it("取消输入不会发送配置请求", () => {
  vi.mocked(maskAiConfigInput).mockClear();
  render(<AIConfigInput sessionId="session" onText={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "输入敏感配置" }));
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  expect(maskAiConfigInput).not.toHaveBeenCalled();
});

afterEach(cleanup);
