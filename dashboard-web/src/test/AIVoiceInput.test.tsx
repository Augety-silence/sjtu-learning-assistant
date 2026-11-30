// @vitest-environment jsdom

import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AIVoiceInput } from "@/components/AIVoiceInput";
import { cancelDictation, finishDictation, startDictation } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  startDictation: vi.fn(),
  finishDictation: vi.fn(),
  cancelDictation: vi.fn(),
  uploadDictation: vi.fn(),
}));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  delete window.pywebview;
});
function native() {
  vi.spyOn(navigator, "platform", "get").mockReturnValue("MacIntel");
  window.pywebview = { api: { invoke: vi.fn() } };
}
it("停止后将结果交给草稿，不自动提交对话", async () => {
  native();
  vi.mocked(startDictation).mockResolvedValue({ recording_id: "synthetic" });
  vi.mocked(finishDictation).mockResolvedValue({ text: "识别文字" });
  const text = vi.fn(),
    status = vi.fn();
  render(<AIVoiceInput onText={text} onStatus={status} />);
  fireEvent.click(screen.getByRole("button", { name: "语音输入" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "停止录音并转写" }),
  );
  await waitFor(() => expect(text).toHaveBeenCalledWith("识别文字"));
  expect(finishDictation).toHaveBeenCalledOnce();
  expect(status).toHaveBeenLastCalledWith("");
});
it("取消录音不上传并释放原生录音", async () => {
  native();
  vi.mocked(startDictation).mockResolvedValue({ recording_id: "synthetic" });
  vi.mocked(cancelDictation).mockResolvedValue({ cancelled: true });
  const text = vi.fn();
  render(<AIVoiceInput onText={text} onStatus={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "语音输入" }));
  await screen.findByRole("button", { name: "停止录音并转写" });
  expect(screen.queryByRole("button", { name: "取消录音" })).toBeNull();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(cancelDictation).toHaveBeenCalledWith("synthetic");
  expect(finishDictation).not.toHaveBeenCalled();
  expect(text).not.toHaveBeenCalled();
});
it("切换会话时忽略旧识别结果", async () => {
  native();
  vi.mocked(startDictation).mockResolvedValue({ recording_id: "synthetic" });
  let resolve!: (result: { text: string }) => void;
  vi.mocked(finishDictation).mockImplementation(
    () =>
      new Promise((r) => {
        resolve = r;
      }),
  );
  const text = vi.fn();
  const view = render(<AIVoiceInput onText={text} onStatus={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "语音输入" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "停止录音并转写" }),
  );
  view.unmount();
  resolve({ text: "旧结果" });
  await Promise.resolve();
  expect(text).not.toHaveBeenCalled();
});
it("权限错误恢复按钮且不重试请求", async () => {
  native();
  vi.mocked(startDictation).mockRejectedValue(new Error("麦克风权限被拒绝"));
  const status = vi.fn();
  render(<AIVoiceInput onText={vi.fn()} onStatus={status} />);
  fireEvent.click(screen.getByRole("button", { name: "语音输入" }));
  await waitFor(() =>
    expect(status).toHaveBeenLastCalledWith("麦克风权限被拒绝"),
  );
  expect(
    screen.getByRole("button", { name: "语音输入" }).hasAttribute("disabled"),
  ).toBe(false);
  expect(startDictation).toHaveBeenCalledOnce();
});

it("Escape 取消录音，不显示旁边提示或上传音频", async () => {
  native();
  vi.mocked(startDictation).mockResolvedValue({ recording_id: "synthetic" });
  vi.mocked(cancelDictation).mockResolvedValue({ cancelled: true });
  const status = vi.fn();
  render(<AIVoiceInput onText={vi.fn()} onStatus={status} />);
  const button = screen.getByRole("button", { name: "语音输入" });
  expect(button.querySelector("svg rect")).toBeTruthy();
  expect(button.getAttribute("title")).toBeNull();
  fireEvent.click(button);
  await screen.findByRole("button", { name: "停止录音并转写" });
  fireEvent.keyDown(document, { key: "Escape" });
  expect(cancelDictation).toHaveBeenCalledWith("synthetic");
  expect(finishDictation).not.toHaveBeenCalled();
  expect(status.mock.calls.flat().every((value) => value === "")).toBe(true);
});

it("录音保留五条波形，结束转写仍只写入草稿", async () => {
  native();
  vi.mocked(startDictation).mockResolvedValue({ recording_id: "synthetic" });
  vi.mocked(finishDictation).mockResolvedValue({ text: "新草稿" });
  const text = vi.fn();
  render(<AIVoiceInput onText={text} onStatus={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "语音输入" }));
  const button = await screen.findByRole("button", { name: "停止录音并转写" });
  expect(button.dataset.voiceState).toBe("recording");
  expect(button.querySelectorAll(".ai-voice-wave rect")).toHaveLength(5);
  expect(button.querySelector(".lucide-square")).toBeNull();
  fireEvent.click(button);
  await waitFor(() => expect(text).toHaveBeenCalledWith("新草稿"));
  expect(
    screen.getByRole("button", { name: "语音输入" }).dataset.voiceState,
  ).toBe("idle");
});
