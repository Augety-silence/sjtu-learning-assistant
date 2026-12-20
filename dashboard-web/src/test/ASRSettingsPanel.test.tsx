// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ASRSettingsPanel } from "@/components/ASRSettingsPanel";
import {
  getRecordingASRJobs,
  getRecordingASRStatus,
  getSpeechProviderStatus,
  openExternal,
  openSpeechLogin,
  saveCredential,
  transcribeSelectedAudio,
  updateSettings,
} from "@/lib/api";
import type { SettingsStatus } from "@/lib/types";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/components/CampusBrowserScreen", () => ({
  CampusBrowserScreen: ({
    site,
    inline,
    title,
    onClose,
  }: {
    site?: string;
    inline?: boolean;
    title?: string;
    onClose: () => void;
  }) => (
    <section
      aria-label={title}
      data-testid="speech-browser"
      data-site={site}
      data-inline={String(Boolean(inline))}
    >
      <button onClick={onClose}>返回配置</button>
    </section>
  ),
}));

vi.mock("@/lib/api", () => ({
  getRecordingASRStatus: vi
    .fn()
    .mockResolvedValue({ enabled: false, paused: true }),
  getRecordingASRJobs: vi.fn().mockResolvedValue({ items: [] }),
  getSpeechProviderStatus: vi.fn(),
  openSpeechLogin: vi.fn(),
  openExternal: vi.fn(),
  saveCredential: vi.fn(),
  deleteCredential: vi.fn(),
  transcribeSelectedAudio: vi.fn(),
  updateSettings: vi.fn(),
}));
const status = {
  asr_endpoint: "https://api.siliconflow.cn/v1/audio/transcriptions",
  asr_model: "Qwen/Qwen3-ASR-1.7B",
  asr_key_saved: true,
} as SettingsStatus;
beforeEach(() => {
  vi.mocked(getRecordingASRStatus).mockResolvedValue({
    enabled: false,
    paused: true,
  });
  vi.mocked(getRecordingASRJobs).mockResolvedValue({ items: [] });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});
describe("独立语音设置", () => {
  it("只保存语音配置和独立密钥，不修改聊天模型", async () => {
    vi.mocked(updateSettings).mockResolvedValue(status);
    vi.mocked(saveCredential).mockResolvedValue(status);
    render(<ASRSettingsPanel status={status} onChange={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("语音识别 API Key"), {
      target: { value: "test-secret" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存语音配置" }));
    await waitFor(() =>
      expect(saveCredential).toHaveBeenCalledWith("asr", "test-secret"),
    );
    expect(updateSettings).toHaveBeenCalledWith({
      asr_provider: "siliconflow",
      asr_endpoint: status.asr_endpoint,
      asr_model: status.asr_model,
    });
    expect(
      (screen.getByLabelText("语音识别 API Key") as HTMLInputElement).value,
    ).toBe("");
  });
  it("确认后选择音频，结果可任意选择复制", async () => {
    vi.mocked(transcribeSelectedAudio).mockResolvedValue({
      text: "课堂测试内容",
    });
    render(<ASRSettingsPanel status={status} onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "选择音频并转写" }));
    fireEvent.click(screen.getByRole("button", { name: "确认选择音频" }));
    expect(
      await screen.findByLabelText("语音识别结果，可选择复制"),
    ).toHaveProperty("value", "课堂测试内容");
  });
  it("取消外发授权不调用识别接口", async () => {
    render(<ASRSettingsPanel status={status} onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "选择音频并转写" }));
    fireEvent.click(screen.getByRole("button", { name: "取消转写" }));
    await waitFor(() =>
      expect(
        screen
          .getByRole("button", { name: "选择音频并转写" })
          .hasAttribute("disabled"),
      ).toBe(false),
    );
    expect(transcribeSelectedAudio).not.toHaveBeenCalled();
  });
  it("余额不足时保留明确错误和控制台入口，不自动重复转写", async () => {
    vi.mocked(transcribeSelectedAudio).mockRejectedValue(
      new Error("语音识别失败（HTTP 402）：账户欠费或可用余额不足。"),
    );
    vi.mocked(openExternal).mockResolvedValue({ status: "opened" });
    render(<ASRSettingsPanel status={status} onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "选择音频并转写" }));
    fireEvent.click(screen.getByRole("button", { name: "确认选择音频" }));
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "语音识别失败（HTTP 402）：账户欠费或可用余额不足。",
    );
    fireEvent.click(screen.getByRole("button", { name: "打开硅基流动控制台" }));
    expect(openExternal).toHaveBeenCalledWith("https://cloud.siliconflow.cn/");
    expect(transcribeSelectedAudio).toHaveBeenCalledTimes(1);
  });
  it("更改模型未保存时不可转写，不静默回退模型", () => {
    render(<ASRSettingsPanel status={status} onChange={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("语音识别模型"), {
      target: { value: "FunAudioLLM/SenseVoiceSmall" },
    });
    expect(
      screen
        .getByRole("button", { name: "选择音频并转写" })
        .hasAttribute("disabled"),
    ).toBe(true);
  });
});

describe("交大语音来源", () => {
  it("未保存的来源不能发起转写；保存不覆盖原有密钥和接口", async () => {
    vi.mocked(updateSettings).mockResolvedValue({
      ...status,
      asr_provider: "sjtu",
    });
    const changed = vi.fn();
    render(<ASRSettingsPanel status={status} onChange={changed} />);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "交大转录" }), {
      button: 0,
      ctrlKey: false,
    });
    expect(screen.queryByLabelText("语音识别 API Key")).toBeNull();
    expect(screen.queryByLabelText("语音识别接口地址")).toBeNull();
    expect(
      screen.getByRole("button", { name: "选择音频并转写" }),
    ).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("button", { name: "保存语音配置" }));
    await waitFor(() =>
      expect(updateSettings).toHaveBeenCalledWith({ asr_provider: "sjtu" }),
    );
    expect(saveCredential).not.toHaveBeenCalled();
    expect(changed).toHaveBeenCalledWith({ ...status, asr_provider: "sjtu" });
  });
  it("无语音密钥时允许交大文件转写，返回原文", async () => {
    vi.mocked(transcribeSelectedAudio).mockResolvedValue({
      text: "原始语音文字",
    });
    render(
      <ASRSettingsPanel
        status={{ ...status, asr_provider: "sjtu", asr_key_saved: false }}
        onChange={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "选择音频并转写" }));
    fireEvent.click(screen.getByRole("button", { name: "确认选择音频" }));
    expect(
      await screen.findByLabelText("语音识别结果，可选择复制"),
    ).toHaveProperty("value", "原始语音文字");
    expect(transcribeSelectedAudio).toHaveBeenCalledOnce();
  });
  it("登录在配置内打开并返回，检查提供真实连接状态", async () => {
    vi.mocked(openSpeechLogin).mockResolvedValue();
    vi.mocked(getSpeechProviderStatus).mockResolvedValue({
      provider: "sjtu",
      connected: true,
      message: "交大转录已连接",
    });
    render(
      <ASRSettingsPanel
        status={{ ...status, asr_provider: "sjtu" }}
        onChange={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "登录交大转录" }));
    const browser = await screen.findByTestId("speech-browser");
    expect(browser.getAttribute("data-site")).toBe("transcribe");
    expect(openSpeechLogin).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "返回配置" }));
    fireEvent.click(screen.getByRole("button", { name: "检查连接" }));
    expect(await screen.findByText("交大转录已连接")).toHaveProperty(
      "textContent",
      "交大转录已连接",
    );
  });
});

it("语音来源复用左右切换并保持已保存配置", () => {
  render(
    <ASRSettingsPanel
      status={{ ...status, asr_provider: "sjtu" }}
      onChange={vi.fn()}
    />,
  );
  const list = screen.getByRole("tablist", { name: "语音输入来源" });
  expect(list.classList.contains("ai-source-switch")).toBe(true);
  expect(screen.queryByRole("combobox", { name: "语音输入来源" })).toBeNull();
  expect(
    screen.getByRole("tab", { name: "交大转录" }).getAttribute("aria-selected"),
  ).toBe("true");
  fireEvent.mouseDown(screen.getByRole("tab", { name: "自定义 API" }), {
    button: 0,
    ctrlKey: false,
  });
  expect(screen.getByLabelText("语音识别接口地址")).toHaveProperty(
    "value",
    status.asr_endpoint,
  );
  expect(
    screen
      .getByRole("tab", { name: "自定义 API" })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(screen.getByRole("button", { name: "选择音频并转写" })).toHaveProperty(
    "disabled",
    true,
  );
  expect(updateSettings).not.toHaveBeenCalled();
});

it("引导保留已保存自定义来源，学校入口只选择草稿，网页返回后仍未转写或写入", async () => {
  render(<ASRSettingsPanel guided status={status} onChange={vi.fn()} />);
  expect(screen.getByLabelText("语音识别模型")).toHaveProperty(
    "value",
    status.asr_model,
  );
  fireEvent.click(screen.getByRole("button", { name: "使用交大转录" }));
  fireEvent.click(screen.getByRole("button", { name: "登录交大转录" }));
  const browser = await screen.findByTestId("speech-browser");
  expect(browser.getAttribute("data-inline")).toBe("true");
  expect(browser.getAttribute("aria-label")).toContain("5/7");
  fireEvent.click(screen.getByRole("button", { name: "返回配置" }));
  expect(screen.getByRole("button", { name: "选择音频并转写" })).toHaveProperty(
    "disabled",
    true,
  );
  expect(updateSettings).not.toHaveBeenCalled();
  expect(transcribeSelectedAudio).not.toHaveBeenCalled();
  expect(openSpeechLogin).not.toHaveBeenCalled();
});

it("引导保存失败保留输入，成功后才返回，未保存凭据不回显", async () => {
  const saved = vi.fn();
  vi.mocked(updateSettings).mockResolvedValue(status);
  vi.mocked(saveCredential).mockRejectedValueOnce(new Error("保存失败"));
  vi.mocked(saveCredential).mockResolvedValueOnce(status);
  render(
    <ASRSettingsPanel
      guided
      status={status}
      onChange={vi.fn()}
      onSaved={saved}
    />,
  );
  fireEvent.change(screen.getByLabelText("语音识别 API Key"), {
    target: { value: "guided-speech-test" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存语音配置" }));
  await screen.findByText("保存失败");
  expect(saved).not.toHaveBeenCalled();
  expect(screen.getByLabelText("语音识别 API Key")).toHaveProperty(
    "value",
    "guided-speech-test",
  );
  fireEvent.click(screen.getByRole("button", { name: "保存语音配置" }));
  await waitFor(() => expect(saved).toHaveBeenCalledOnce());
  expect(screen.getByLabelText("语音识别 API Key")).toHaveProperty("value", "");
});
