import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import { SecretInput } from "@/components/ui/SecretInput";
import {
  deleteCredential,
  getSpeechProviderStatus,
  openSpeechLogin,
  openExternal,
  saveCredential,
  transcribeSelectedAudio,
  updateSettings,
} from "@/lib/api";
import type { SettingsStatus } from "@/lib/types";

import { RecordingASRPanel } from "./RecordingASRPanel";

export function ASRSettingsPanel({
  status,
  onChange,
  onBusyChange,
  active = true,
  discardDraft = false,
}: {
  status: SettingsStatus;
  onChange: (status: SettingsStatus) => void;
  onBusyChange?: (busy: boolean) => void;
  active?: boolean;
  discardDraft?: boolean;
}) {
  const [provider, setProvider] = useState<"siliconflow" | "sjtu">(
    status.asr_provider ?? "siliconflow",
  );
  const [connection, setConnection] = useState("");
  const [endpoint, setEndpoint] = useState("");
  const [model, setModel] = useState("");
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [text, setText] = useState("");
  useEffect(() => {
    if (discardDraft) {
      setSecret("");
      setText("");
      setError("");
    }
  }, [discardDraft]);
  useEffect(() => {
    onBusyChange?.(Boolean(busy));
  }, [busy, onBusyChange]);
  useEffect(() => {
    setProvider(status.asr_provider ?? "siliconflow");
    setConnection("");
  }, [status.asr_provider]);
  useEffect(() => {
    setEndpoint(
      status.asr_endpoint ??
        "https://api.siliconflow.cn/v1/audio/transcriptions",
    );
    setModel(status.asr_model ?? "XingChenAGI/XingChenASR-V3.2-Ultra");
  }, [status.asr_endpoint, status.asr_model]);
  const run = async (action: string, task: () => Promise<void>) => {
    setBusy(action);
    setError("");
    try {
      await task();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "语音识别操作失败");
    } finally {
      setBusy("");
    }
  };
  return (
    <section className="asr-settings-panel" aria-label="语音接口与转写">
      <p>交大转录使用校内登录；自定义 API 支持硅基流动等语音服务。</p>
      <Tabs
        value={provider === "sjtu" ? "school" : "custom"}
        onValueChange={(source) => {
          setProvider(source === "school" ? "sjtu" : "siliconflow");
          setConnection("");
          setText("");
          setSecret("");
        }}
      >
        <TabsList
          id="speech-provider"
          className="ai-source-switch"
          aria-label="语音输入来源"
          data-source={provider === "sjtu" ? "school" : "custom"}
        >
          <span className="ai-source-indicator" aria-hidden="true" />
          <TabsTrigger
            id="speech-school-choice"
            value="school"
            aria-controls="speech-source-panel"
            disabled={Boolean(busy)}
          >
            交大转录
          </TabsTrigger>
          <TabsTrigger
            id="speech-custom-choice"
            value="custom"
            aria-controls="speech-source-panel"
            disabled={Boolean(busy)}
          >
            自定义 API
          </TabsTrigger>
        </TabsList>
        <form
          id="speech-source-panel"
          role="tabpanel"
          aria-labelledby={
            provider === "sjtu"
              ? "speech-school-choice"
              : "speech-custom-choice"
          }
          onSubmit={(event) => {
            event.preventDefault();
            void run("save", async () => {
              const next = await updateSettings(
                provider === "sjtu"
                  ? { asr_provider: "sjtu" }
                  : {
                      asr_provider: "siliconflow",
                      asr_endpoint: endpoint.trim(),
                      asr_model: model.trim(),
                    },
              );
              onChange(next);
              if (provider === "siliconflow" && secret.trim()) {
                onChange(await saveCredential("asr", secret));
                setSecret("");
              }
            });
          }}
        >
          <fieldset
            disabled={Boolean(busy)}
            style={{ border: 0, padding: 0, margin: 0 }}
          >
            <div className="settings-list">
              {provider === "siliconflow" && (
                <>
                  <label className="settings-row">
                    <strong>接口地址</strong>
                    <input
                      aria-label="语音识别接口地址"
                      type="url"
                      value={endpoint}
                      onChange={(e) => setEndpoint(e.target.value)}
                      required
                    />
                  </label>
                  <label className="settings-row">
                    <strong>识别模型</strong>
                    <input
                      aria-label="语音识别模型"
                      value={model}
                      onChange={(e) => setModel(e.target.value)}
                      list="asr-models"
                      required
                    />
                  </label>
                  <datalist id="asr-models">
                    <option value="XingChenAGI/XingChenASR-V3.2-Ultra" />
                    <option value="Qwen/Qwen3-ASR-1.7B" />
                    <option value="FunAudioLLM/SenseVoiceSmall" />
                    <option value="TeleAI/TeleSpeechASR" />
                  </datalist>
                  <SecretInput
                    label="语音识别 API Key"
                    hint={
                      status.asr_key_saved
                        ? "语音 API Key（留空保持不变）"
                        : "语音 API Key"
                    }
                    value={secret}
                    onChange={setSecret}
                    placeholder="粘贴语音服务 API Key"
                    autoComplete="new-password"
                    active={!busy && active}
                    required={false}
                  />
                </>
              )}
            </div>
            {provider === "sjtu" && (
              <div className="asr-purpose">
                <p>
                  使用应用内的交大登录态，无需语音密钥。录音只上传一次，返回原始识别文字。
                </p>
                <div className="settings-actions">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => void run("login", openSpeechLogin)}
                  >
                    登录交大转录
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    loading={busy === "check"}
                    onClick={() =>
                      void run("check", async () => {
                        const result = await getSpeechProviderStatus();
                        setConnection(result.message);
                      })
                    }
                  >
                    检查连接
                  </Button>
                </div>
                {connection && <p role="status">{connection}</p>}
              </div>
            )}
            <div className="settings-actions">
              <Button type="submit" loading={busy === "save"}>
                保存语音配置
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={
                  provider !== (status.asr_provider ?? "siliconflow") ||
                  (provider === "siliconflow" &&
                    (!status.asr_key_saved ||
                      Boolean(secret) ||
                      endpoint.trim() !== status.asr_endpoint ||
                      model.trim() !== status.asr_model))
                }
                loading={busy === "transcribe"}
                onClick={() =>
                  void run("transcribe", async () => {
                    if (
                      !window.confirm(
                        provider === "sjtu"
                          ? "所选音频将上传到交大转录进行识别。继续选择？"
                          : "所选音频将发送到已保存的语音识别接口，可能产生费用。继续选择？",
                      )
                    )
                      return;
                    setText("");
                    const result = await transcribeSelectedAudio();
                    if (!result.cancelled) setText(result.text ?? "");
                  })
                }
              >
                选择音频并转写
              </Button>
              {provider === "siliconflow" && status.asr_key_saved && (
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => {
                    if (
                      window.confirm(
                        "删除语音识别密钥后将无法转写音频，交大聊天模型不受影响。继续？",
                      )
                    )
                      void run("delete", async () => {
                        onChange(await deleteCredential("asr"));
                        setSecret("");
                      });
                  }}
                >
                  删除语音密钥
                </Button>
              )}
            </div>
          </fieldset>
        </form>
      </Tabs>
      <section className="asr-purpose" aria-labelledby="asr-chat-title">
        <h4 id="asr-chat-title">AI 对话语音输入</h4>
        <p>
          保存语音配置后，在 AI
          输入框点击麦克风。录音期间可停止并转写或取消；识别文字加入草稿，不会自动发送问题。
        </p>
      </section>
      <p>
        录音最多 60
        秒，取消录音不上传；请在系统设置中允许麦克风权限。交大转录用于语音输入和手动音频转写，课堂录播批量转写使用独立的硅基流动配置。
      </p>
      {provider === "siliconflow" && (
        <RecordingASRPanel
          settings={status}
          active={active}
          disabled={
            Boolean(busy) ||
            provider !== (status.asr_provider ?? "siliconflow") ||
            Boolean(secret) ||
            endpoint.trim() !==
              (status.asr_endpoint ??
                "https://api.siliconflow.cn/v1/audio/transcriptions") ||
            model.trim() !==
              (status.asr_model ?? "XingChenAGI/XingChenASR-V3.2-Ultra")
          }
        />
      )}
      {error && <p role="alert">{error}</p>}
      {provider === "siliconflow" && error.includes("HTTP 402") && (
        <Button
          type="button"
          variant="outline"
          onClick={() =>
            void openExternal("https://cloud.siliconflow.cn/").catch((reason) =>
              setError(
                reason instanceof Error ? reason.message : "控制台打开失败",
              ),
            )
          }
        >
          打开硅基流动控制台
        </Button>
      )}
      {text && (
        <textarea
          aria-label="语音识别结果，可选择复制"
          readOnly
          value={text}
          rows={6}
          style={{
            width: "100%",
            maxHeight: "40vh",
            resize: "vertical",
            userSelect: "text",
          }}
        />
      )}
    </section>
  );
}
