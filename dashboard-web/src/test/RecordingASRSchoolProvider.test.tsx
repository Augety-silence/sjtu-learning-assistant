// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ASRSettingsPanel } from "@/components/ASRSettingsPanel";
import { RecordingASRPanel } from "@/components/RecordingASRPanel";
import {
  getRecordingASRJobs,
  getRecordingASRStatus,
  resumeRecordingASR,
  saveCredential,
  startRecordingASR,
} from "@/lib/api";
import type { SettingsStatus } from "@/lib/types";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/components/CampusBrowserScreen", () => ({
  CampusBrowserScreen: () => null,
}));
vi.mock("@/lib/api", () => ({
  getRecordingASRStatus: vi.fn(),
  getRecordingASRJobs: vi.fn(),
  startRecordingASR: vi.fn(),
  resumeRecordingASR: vi.fn(),
  pauseRecordingASR: vi.fn(),
  retryRecordingASR: vi.fn(),
  scanRecordingASR: vi.fn(),
  getSpeechProviderStatus: vi.fn(),
  openExternal: vi.fn(),
  saveCredential: vi.fn(),
  deleteCredential: vi.fn(),
  transcribeSelectedAudio: vi.fn(),
  updateSettings: vi.fn(),
}));

const school = {
  asr_provider: "sjtu",
  asr_key_saved: false,
  asr_endpoint: "https://custom.example/audio/transcriptions",
  asr_model: "custom-model",
} as SettingsStatus;

beforeEach(() => {
  vi.mocked(getRecordingASRStatus).mockResolvedValue({
    provider: "sjtu",
    enabled: false,
    paused: true,
  });
  vi.mocked(getRecordingASRJobs).mockResolvedValue({ items: [] });
  vi.mocked(startRecordingASR).mockResolvedValue({
    enabled: true,
    paused: false,
  });
  vi.mocked(resumeRecordingASR).mockResolvedValue({
    enabled: true,
    paused: false,
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("交大录播转写", () => {
  it("校方完成但正文为空显示核查状态，不冒充处理中或MD完成", async () => {
    vi.mocked(getRecordingASRJobs).mockResolvedValue({
      items: [
        {
          source_id: "sjtu-video:1:2",
          status: "school_waiting",
          status_label: "校方已完成，正文为空，待核查",
          error:
            "校方显示转录完成，但原始正文为空；尚未生成 Markdown，原任务已保留。",
        },
      ],
    });
    render(<RecordingASRPanel settings={school} />);
    expect(
      await screen.findByText(/校方已完成，正文为空，待核查/),
    ).toBeTruthy();
    expect(screen.queryByText(/交大转录处理中，等待结果/)).toBeNull();
    expect(screen.queryByText(/MD完成\/人工未校对/)).toBeNull();
  });
  it("已保存的交大来源不需要独立Key，确认使用交大而非自定义端点", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<RecordingASRPanel settings={school} />);
    await waitFor(() => expect(getRecordingASRJobs).toHaveBeenCalledOnce());
    expect(screen.queryByText(/请先保存自己的语音 API Key/)).toBeNull();
    fireEvent.click(screen.getByRole("checkbox"));
    const start = screen.getByRole("button", { name: "授权并开始" });
    expect(start.hasAttribute("disabled")).toBe(false);
    fireEvent.click(start);
    await waitFor(() =>
      expect(startRecordingASR).toHaveBeenCalledWith(true, "current_term"),
    );
    expect(window.confirm).toHaveBeenCalledWith(
      expect.stringContaining("发送至交大转录"),
    );
    expect(window.confirm).not.toHaveBeenCalledWith(
      expect.stringContaining("custom.example"),
    );
    expect(saveCredential).not.toHaveBeenCalled();
  });

  it("手动暂停不会在挂载时恢复，用户继续时仍无需独立Key", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(getRecordingASRStatus).mockResolvedValue({
      enabled: true,
      paused: true,
    });
    const view = render(<RecordingASRPanel settings={school} />);
    const resume = await screen.findByRole("button", { name: "继续转写" });
    expect(resume.hasAttribute("disabled")).toBe(false);
    expect(resumeRecordingASR).not.toHaveBeenCalled();
    expect(
      screen.getByText(/重启自动接续未完成任务，手动暂停会保留/),
    ).toBeTruthy();
    view.unmount();
    render(<RecordingASRPanel settings={school} />);
    fireEvent.click(await screen.findByRole("button", { name: "继续转写" }));
    await waitFor(() => expect(resumeRecordingASR).toHaveBeenCalledOnce());
  });

  it("校方等待任务接续查询，不把UUID或排队视为MD完成", async () => {
    vi.mocked(getRecordingASRStatus).mockResolvedValue({
      enabled: true,
      paused: false,
      counts: { school_waiting: 1, queued: 1 },
    });
    vi.mocked(getRecordingASRJobs).mockResolvedValue({
      items: [
        {
          source_id: "sjtu-video:1:2",
          status: "school_waiting",
          provider: "sjtu",
          remote_task_id: "saved-school-task",
          next_poll_at: 123,
        },
      ],
    });
    render(<RecordingASRPanel settings={school} />);
    await screen.findByText(/正在接续查询已保存的交大任务/);
    expect(
      screen.getAllByText(/交大转录处理中，等待结果/).length,
    ).toBeGreaterThan(0);
    expect(screen.getByText(/等待处理 1/)).toBeTruthy();
    expect(screen.queryByText(/MD完成\/人工未校对/)).toBeNull();
    expect(screen.queryByText("saved-school-task")).toBeNull();
    expect(startRecordingASR).not.toHaveBeenCalled();
    expect(resumeRecordingASR).not.toHaveBeenCalled();
  });

  it("配置变化与未知提交显示待核查，保持暂停并且不重发", async () => {
    vi.mocked(getRecordingASRStatus).mockResolvedValue({
      enabled: true,
      paused: true,
    });
    vi.mocked(getRecordingASRJobs).mockResolvedValue({
      items: [
        {
          source_id: "sjtu-video:1:2",
          status: "configuration_changed",
          needs_check: true,
        },
        {
          source_id: "sjtu-video:1:3",
          status: "outcome_unknown",
          needs_check: true,
        },
      ],
    });
    render(<RecordingASRPanel settings={school} />);
    await screen.findByText("已暂停，部分任务待核查");
    expect(screen.getByText(/语音来源已变化，待核查/)).toBeTruthy();
    expect(screen.getByText(/响应未知，待核查；禁止自动重发/)).toBeTruthy();
    expect(startRecordingASR).not.toHaveBeenCalled();
    expect(resumeRecordingASR).not.toHaveBeenCalled();
  });

  it("后端明确恢复状态时显示恢复中，不自行调用继续接口", async () => {
    vi.mocked(getRecordingASRStatus).mockResolvedValue({
      enabled: true,
      paused: false,
      state: "recovering",
    });
    render(<RecordingASRPanel settings={school} />);
    await screen.findByText("正在恢复未完成任务");
    expect(resumeRecordingASR).not.toHaveBeenCalled();
  });

  it("自定义来源仍要求独立Key", async () => {
    render(
      <RecordingASRPanel
        settings={{ ...school, asr_provider: "siliconflow" }}
      />,
    );
    fireEvent.click(screen.getByRole("checkbox"));
    expect(
      screen
        .getByRole("button", { name: "授权并开始" })
        .hasAttribute("disabled"),
    ).toBe(true);
    expect(screen.getByText(/请先保存自己的语音 API Key/)).toBeTruthy();
    expect(startRecordingASR).not.toHaveBeenCalled();
  });

  it("交大设置页提供批量入口，并保留未保存配置的禁用保护", async () => {
    render(<ASRSettingsPanel status={school} onChange={vi.fn()} />);
    await screen.findByRole("heading", { name: "课堂无字幕降级转写" });
    expect(screen.queryByLabelText("语音识别 API Key")).toBeNull();
    fireEvent.click(screen.getByRole("checkbox"));
    expect(
      screen
        .getByRole("button", { name: "授权并开始" })
        .hasAttribute("disabled"),
    ).toBe(false);
    cleanup();
    render(
      <ASRSettingsPanel
        status={{ ...school, asr_provider: "siliconflow" }}
        onChange={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "交大转录" }));
    fireEvent.click(screen.getByRole("checkbox"));
    expect(
      screen
        .getByRole("button", { name: "授权并开始" })
        .hasAttribute("disabled"),
    ).toBe(true);
  });
});
