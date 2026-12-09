// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ASRSettingsPanel } from "@/components/ASRSettingsPanel";
import { BackupView } from "@/components/BackupView";
import {
  deleteCredential,
  getBackupStatus,
  startCloudBackup,
  transcribeSelectedAudio,
} from "@/lib/api";
import { createProductData } from "@/ui/product/fixtures";

vi.mock("@/lib/api", () => ({
  getBackupStatus: vi.fn(),
  startCloudBackup: vi.fn(),
  transcribeSelectedAudio: vi.fn(),
  deleteCredential: vi.fn(),
  getSpeechProviderStatus: vi.fn(),
  openSpeechLogin: vi.fn(),
  openExternal: vi.fn(),
  saveCredential: vi.fn(),
  updateSettings: vi.fn(),
  getRecordingASRStatus: vi.fn(async () => ({ enabled: false, paused: true })),
  getRecordingASRJobs: vi.fn(async () => ({ items: [] })),
  pauseRecordingASR: vi.fn(),
  resumeRecordingASR: vi.fn(),
  retryRecordingASR: vi.fn(),
  scanRecordingASR: vi.fn(),
  startRecordingASR: vi.fn(),
}));
beforeEach(() => {
  vi.mocked(getBackupStatus).mockResolvedValue(
    createProductData().backupStatus,
  );
  vi.mocked(startCloudBackup).mockResolvedValue({ status: "started" });
  vi.mocked(transcribeSelectedAudio).mockResolvedValue({
    ok: true,
    text: "测试转写结果",
  });
  vi.spyOn(window, "confirm").mockReturnValue(false);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});
function speech() {
  const status = {
    ...createProductData().settings,
    asr_key_saved: true,
    asr_provider: "siliconflow" as const,
    asr_endpoint: "https://speech.example.invalid/v1/audio/transcriptions",
    asr_model: "demo",
  };
  return render(<ASRSettingsPanel status={status} onChange={vi.fn()} active />);
}
async function openBackup() {
  render(<BackupView />);
  await screen.findByText("全部候选");
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "归档至云端" }));
  return screen.findByRole("dialog", { name: "确认归档并释放空间" });
}
describe("生产受控确认窗口", () => {
  it("备份取消保持释放空间选项，未启动任务也未使用系统确认", async () => {
    const dialog = await openBackup();
    fireEvent.click(within(dialog).getByRole("button", { name: "取消归档" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(
      true,
    );
    expect(startCloudBackup).not.toHaveBeenCalled();
    expect(window.confirm).not.toHaveBeenCalled();
  });
  it("备份确认传递原语义，失败显示反馈，可再次确认重试", async () => {
    vi.mocked(startCloudBackup).mockRejectedValueOnce(
      new Error("测试归档故障，请重试"),
    );
    const dialog = await openBackup();
    fireEvent.click(within(dialog).getByRole("button", { name: "确认归档" }));
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toContain("测试归档故障"),
    );
    fireEvent.click(screen.getByRole("button", { name: "归档至云端" }));
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "确认归档",
      }),
    );
    await waitFor(() => expect(startCloudBackup).toHaveBeenCalledTimes(2));
    expect(startCloudBackup).toHaveBeenLastCalledWith(true);
    expect(window.confirm).not.toHaveBeenCalled();
  });
  it("语音上传确认取消不转写，重新确认后呈现结果", async () => {
    speech();
    fireEvent.click(
      await screen.findByRole("button", { name: "选择音频并转写" }),
    );
    const dialog = await screen.findByRole("dialog", {
      name: "确认选择音频并转写",
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "取消转写" }));
    expect(transcribeSelectedAudio).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "选择音频并转写" }));
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "确认选择音频",
      }),
    );
    await waitFor(() =>
      expect(
        (
          screen.getByRole("textbox", {
            name: "语音识别结果，可选择复制",
          }) as HTMLTextAreaElement
        ).value,
      ).toBe("测试转写结果"),
    );
    expect(window.confirm).not.toHaveBeenCalled();
  });
  it("语音密钥删除取消保持连接，确认后才调用删除", async () => {
    speech();
    fireEvent.click(
      await screen.findByRole("button", { name: "删除语音密钥" }),
    );
    const dialog = await screen.findByRole("dialog", {
      name: "确认删除语音密钥",
    });
    fireEvent.click(
      within(dialog).getByRole("button", { name: "保留语音密钥" }),
    );
    expect(deleteCredential).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "删除语音密钥" }));
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "确认删除语音密钥",
      }),
    );
    await waitFor(() => expect(deleteCredential).toHaveBeenCalledWith("asr"));
    expect(window.confirm).not.toHaveBeenCalled();
  });
  it("备份页面卸载后忽略晚到启动结果，不再刷新旧页面", async () => {
    let resolve!: (value: { status: "started" }) => void;
    vi.mocked(startCloudBackup).mockReturnValueOnce(
      new Promise((done) => {
        resolve = done;
      }),
    );
    const view = render(<BackupView />);
    await screen.findByText("全部候选");
    fireEvent.click(screen.getByRole("button", { name: "归档至云端" }));
    await waitFor(() => expect(startCloudBackup).toHaveBeenCalledTimes(1));
    view.unmount();
    resolve({ status: "started" });
    await Promise.resolve();
    await Promise.resolve();
    expect(getBackupStatus).toHaveBeenCalledTimes(1);
  });
  it("语音页面卸载后忽略晚到删除结果，不回调已关闭的设置", async () => {
    let resolve!: (
      value: ReturnType<typeof createProductData>["settings"],
    ) => void;
    vi.mocked(deleteCredential).mockReturnValueOnce(
      new Promise((done) => {
        resolve = done;
      }),
    );
    const status = {
      ...createProductData().settings,
      asr_key_saved: true,
      asr_provider: "siliconflow" as const,
    };
    const onChange = vi.fn();
    const view = render(
      <ASRSettingsPanel status={status} onChange={onChange} />,
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "删除语音密钥" }),
    );
    fireEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "确认删除语音密钥",
      }),
    );
    await waitFor(() => expect(deleteCredential).toHaveBeenCalledTimes(1));
    view.unmount();
    resolve(status);
    await Promise.resolve();
    await Promise.resolve();
    expect(onChange).not.toHaveBeenCalled();
  });
});
