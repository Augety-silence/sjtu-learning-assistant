import { KeyRound } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { DialogFrame } from "@/components/cloud-drive/DriveDialogs";
import { Button } from "@/components/ui/Button";
import { maskAiConfigInput } from "@/lib/api";

export function AIConfigInput({
  sessionId,
  onText,
}: {
  sessionId: string;
  onText: (text: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState("ai");
  const [credential, setCredential] = useState("");
  const [url, setUrl] = useState("");
  const [model, setModel] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const formId = useId();
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const close = () => {
    setOpen(false);
    setCredential("");
    setUrl("");
    setModel("");
    setError("");
  };
  return (
    <>
      <button
        type="button"
        className="ai-voice-button"
        aria-label="输入敏感配置"
        title="输入 API 密钥或密码 · 在本地脱敏"
        onClick={() => setOpen(true)}
      >
        <KeyRound aria-hidden="true" />
      </button>
      {open && (
        <DialogFrame
          title="交给 AI 配置"
          onClose={close}
          busy={busy}
          footer={
            <>
              <Button
                type="button"
                variant="ghost"
                onClick={close}
                disabled={busy}
              >
                取消
              </Button>
              <Button
                type="submit"
                form={formId}
                disabled={busy || !credential.trim()}
              >
                {busy ? "本地脱敏中…" : "加入草稿"}
              </Button>
            </>
          }
        >
          <form
            id={formId}
            className="ai-config-input-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (busy) return;
              setBusy(true);
              setError("");
              void maskAiConfigInput(sessionId, {
                target,
                credential,
                ...(url ? { api_url: url } : {}),
                ...(model ? { model } : {}),
              })
                .then((result) => {
                  if (!alive.current) return;
                  setCredential("");
                  onText(result.text);
                  close();
                })
                .catch(() => {
                  if (!alive.current) return;
                  setError("无法准备配置，请检查 API 网址与模型格式。");
                })
                .finally(() => {
                  if (alive.current) setBusy(false);
                });
            }}
          >
            <label>
              配置类型
              <select
                value={target}
                onChange={(event) => {
                  setTarget(event.target.value);
                  setUrl("");
                  setModel("");
                }}
              >
                <option value="ai">AI 模型</option>
                <option value="asr">语音识别</option>
                <option value="canvas">Canvas</option>
                <option value="mail">交大邮箱</option>
                <option value="cloud">交大云盘</option>
              </select>
            </label>
            {(target === "ai" || target === "asr") && (
              <>
                <label>
                  API 网址
                  <input
                    type="url"
                    value={url}
                    onChange={(event) => setUrl(event.target.value)}
                    placeholder="留空保留现有网址"
                    autoComplete="off"
                  />
                </label>
                <label>
                  模型
                  <input
                    value={model}
                    onChange={(event) => setModel(event.target.value)}
                    placeholder="留空保留现有模型"
                    autoComplete="off"
                  />
                </label>
              </>
            )}
            <label>
              {target === "mail" ? "邮箱密码" : "API Key / Token"}
              <input
                type="password"
                value={credential}
                onChange={(event) => setCredential(event.target.value)}
                autoComplete="off"
                spellCheck={false}
                required
              />
            </label>
            <p className="ai-config-secret">
              原值仅在本地加密暂存，AI 接收脱敏引用。生成提议后仍需确认保存。
            </p>
            {error && <p role="alert">{error}</p>}
          </form>
        </DialogFrame>
      )}
    </>
  );
}
