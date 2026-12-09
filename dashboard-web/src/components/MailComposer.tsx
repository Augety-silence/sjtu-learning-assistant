import { Button } from "@/components/ui/Button";
import {
  getMailDeliveryStatus,
  getMailSendConfig,
  type MailAttachment,
  type MailDelivery,
  type MailDraft,
  type PreparedMail,
  pickMailAttachments,
  prepareMail,
  removeMailAttachment,
  sendMail,
  uploadMailAttachment,
} from "@/lib/api";
import { useModalFocus } from "@/lib/useModalFocus";
import "@/v2/mail-composer.css";
import {
  FileAudio,
  FileText,
  FileVideo,
  Image,
  LoaderCircle,
  Paperclip,
  Send,
  X,
} from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";

export const emptyMailDraft = (): MailDraft => ({
  to: "",
  cc: "",
  bcc: "",
  subject: "",
  body: "",
  attachments: [],
});

export function MailComposer({
  draft,
  onChange,
  onClose,
  open = true,
}: {
  draft: MailDraft;
  onChange: (draft: MailDraft) => void;
  onClose: () => void;
  open?: boolean;
}) {
  const [config, setConfig] = useState<{
    account: string;
    configured: boolean;
  } | null>(null);
  const [prepared, setPrepared] = useState<PreparedMail | null>(null);
  const [result, setResult] = useState<MailDelivery | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState(Boolean(draft.cc || draft.bcc));
  const request = useRef<string | null>(null);
  const submitting = useRef(false);
  const dialog = useRef<HTMLElement>(null);
  const toInput = useRef<HTMLInputElement>(null);
  const title = useId();
  const dismiss = () => {
    if (!submitting.current) onClose();
  };
  useModalFocus(dialog, dismiss, {
    initialFocusRef: toInput,
    dismissible: !busy,
    active: open,
  });
  useEffect(() => {
    if (!open) return;
    setConfig(null);
    let live = true;
    getMailSendConfig()
      .then((value) => {
        if (live) setConfig(value);
      })
      .catch((reason) => {
        if (live)
          setError(
            reason instanceof Error ? reason.message : "无法读取邮箱配置。",
          );
      });
    return () => {
      live = false;
    };
  }, [open]);
  const importFiles = async (files?: File[]) => {
    if (submitting.current) return;
    const current = draft.attachments ?? [];
    if (
      files &&
      (files.length + current.length > 20 ||
        files.reduce((sum, file) => sum + file.size, 0) +
          current.reduce((sum, file) => sum + file.size, 0) >
          20 * 1024 * 1024)
    ) {
      setError("最多20个附件，总大小不能超过20MB。");
      return;
    }
    submitting.current = true;
    setBusy(true);
    setError("");
    const added: MailAttachment[] = [];
    try {
      if (files) {
        for (const file of files) added.push(await uploadMailAttachment(file));
      } else added.push(...(await pickMailAttachments()).attachments);
      const next = [...current, ...added];
      if (
        next.length > 20 ||
        next.reduce((sum, file) => sum + file.size, 0) > 20 * 1024 * 1024
      )
        throw new Error("最多20个附件，总大小不能超过20MB。");
      request.current = null;
      onChange({ ...draft, attachments: next });
    } catch (reason) {
      await Promise.allSettled(added.map(removeMailAttachment));
      setError(reason instanceof Error ? reason.message : "附件添加失败。");
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  };
  const remove = async (attachment: MailAttachment) => {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      await removeMailAttachment(attachment);
      request.current = null;
      onChange({
        ...draft,
        attachments: (draft.attachments ?? []).filter(
          (item) => item.id !== attachment.id,
        ),
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "附件移除失败。");
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  };
  const attachmentsView = (items: MailAttachment[], editable: boolean) => (
    <ul className="mail-compose-attachments">
      {items.map((item) => {
        const Icon = item.mime.startsWith("image/")
          ? Image
          : item.mime.startsWith("audio/")
            ? FileAudio
            : item.mime.startsWith("video/")
              ? FileVideo
              : FileText;
        return (
          <li key={item.id}>
            <Icon size={20} aria-hidden="true" />
            <span>
              <strong title={item.name}>{item.name}</strong>
              <small>
                {item.size < 1024 * 1024
                  ? `${Math.max(1, Math.round(item.size / 1024))} KB`
                  : `${(item.size / 1024 / 1024).toFixed(1)} MB`}{" "}
                ·{" "}
                {item.mime.startsWith("image/")
                  ? "图片"
                  : item.mime.startsWith("audio/")
                    ? "音频"
                    : item.mime.startsWith("video/")
                      ? "视频"
                      : `${item.name.split(".").at(-1)?.toUpperCase() ?? "文件"} 文件`}
              </small>
            </span>
            {editable && (
              <button
                type="button"
                disabled={busy}
                aria-label={`移除附件 ${item.name}`}
                title="移除附件"
                onClick={() => void remove(item)}
              >
                <X size={14} />
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
  const change = (key: keyof MailDraft, value: string) => {
    request.current = null;
    setError("");
    onChange({ ...draft, [key]: value });
  };
  const review = async () => {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    setResult(null);
    try {
      if (!request.current) {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        bytes[6] = (bytes[6] & 15) | 64;
        bytes[8] = (bytes[8] & 63) | 128;
        const hex = Array.from(bytes, (value) =>
          value.toString(16).padStart(2, "0"),
        ).join("");
        request.current = `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
      }
      setPrepared(await prepareMail({ ...draft, request_id: request.current }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "无法确认草稿。");
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  };
  const deliver = async (check = false) => {
    if (!prepared || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      setResult(
        await (check ? getMailDeliveryStatus(prepared) : sendMail(prepared)),
      );
    } catch (reason) {
      // A lost bridge response is not evidence that SMTP did not submit.
      setResult({
        status: "unknown",
        message:
          "发送结果未返回，请检查状态或核对邮箱已发送记录；不会自动重发。",
        draft_id: prepared.draft_id,
      });
      setError(reason instanceof Error ? reason.message : "连接中断。");
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  };
  const finished = result?.status === "submitted";
  const uncertain =
    result?.status === "unknown" || result?.status === "sending";
  if (!open) return null;
  return createPortal(
    <div className="mail-compose-layer" data-modal-layer>
      <div
        className="mail-compose-backdrop"
        onClick={dismiss}
        aria-hidden="true"
      />
      <section
        className="mail-compose-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={title}
        tabIndex={-1}
        ref={dialog}
      >
        <header>
          <h2 id={title}>
            {finished
              ? result?.preview
                ? "仿真邮件已提交"
                : "邮件已提交"
              : prepared
                ? "确认发送"
                : "写邮件"}
          </h2>
          <button
            type="button"
            aria-label="关闭写邮件"
            title="关闭（保留草稿）"
            disabled={busy}
            onClick={dismiss}
          >
            <X size={18} />
          </button>
        </header>
        <div className="mail-compose-content">
          <div className="mail-compose-from">
            <span>发件人</span>
            <strong>{config?.account || "未配置交大邮箱"}</strong>
          </div>
          {config && !config.configured && (
            <p role="alert">
              请先在总设置 → 账户与连接中保存交大邮箱账号和密码。
            </p>
          )}
          {!prepared ? (
            <form
              id={`${title}-form`}
              onSubmit={(event) => {
                event.preventDefault();
                void review();
              }}
            >
              <label>
                收件人
                <input
                  ref={toInput}
                  value={draft.to}
                  onChange={(event) => change("to", event.target.value)}
                  placeholder="name@sjtu.edu.cn，多个地址用逗号分隔"
                  autoComplete="off"
                  maxLength={6000}
                  required
                />
              </label>
              <button
                className="mail-compose-expand"
                type="button"
                aria-expanded={expanded}
                onClick={() => setExpanded((value) => !value)}
              >
                抄送 / 密送
              </button>
              {expanded && (
                <div className="mail-compose-copies">
                  <label>
                    抄送
                    <input
                      value={draft.cc}
                      onChange={(event) => change("cc", event.target.value)}
                      maxLength={6000}
                    />
                  </label>
                  <label>
                    密送
                    <input
                      value={draft.bcc}
                      onChange={(event) => change("bcc", event.target.value)}
                      maxLength={6000}
                    />
                  </label>
                </div>
              )}
              <label>
                主题
                <input
                  value={draft.subject}
                  onChange={(event) => change("subject", event.target.value)}
                  maxLength={200}
                  required
                />
              </label>
              <label className="mail-compose-body-label">
                正文
                <textarea
                  value={draft.body}
                  onChange={(event) => change("body", event.target.value)}
                  placeholder="输入邮件正文"
                  maxLength={60000}
                  required={!draft.attachments?.length}
                />
              </label>
              <section
                className="mail-compose-attachment-zone"
                aria-label="邮件附件"
                onDragOver={(event) => {
                  event.preventDefault();
                  event.dataTransfer.dropEffect = "copy";
                }}
                onDrop={(event) => {
                  event.preventDefault();
                  void importFiles(Array.from(event.dataTransfer.files));
                }}
              >
                <div>
                  <Button
                    variant="ghost"
                    size="sm"
                    type="button"
                    disabled={busy}
                    onClick={() => void importFiles()}
                  >
                    {busy ? (
                      <LoaderCircle
                        className="mail-compose-spinner"
                        size={15}
                      />
                    ) : (
                      <Paperclip size={15} />
                    )}
                    添加附件
                  </Button>
                  <span>或拖入文件 · 最多20个 / 20MB</span>
                </div>
                {attachmentsView(draft.attachments ?? [], true)}
              </section>
            </form>
          ) : (
            <div className="mail-compose-review">
              <dl>
                {[
                  ["收件人", prepared.to.join(", ")],
                  ["抄送", prepared.cc.join(", ")],
                  ["密送", prepared.bcc.join(", ")],
                  ["主题", prepared.subject],
                ]
                  .filter(([, value]) => value)
                  .map(([label, value]) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
              </dl>
              <p className="mail-compose-preview">{prepared.body}</p>
              {Boolean(prepared.attachments?.length) && (
                <section aria-label="确认邮件附件">
                  <h3>附件 {prepared.attachments?.length}</h3>
                  {attachmentsView(prepared.attachments ?? [], false)}
                </section>
              )}
            </div>
          )}
          {result && (
            <p
              role="status"
              className={`mail-compose-result mail-compose-result--${result.status}`}
            >
              {result.message ||
                (result.status === "sending"
                  ? "服务器仍在处理，请稍后检查状态。"
                  : "尚未提交。")}
            </p>
          )}
          {error && <p role="alert">{error}</p>}
        </div>
        <footer>
          {prepared && !finished && !uncertain ? (
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() => {
                setPrepared(null);
                setResult(null);
                setError("");
                request.current = null;
              }}
            >
              返回修改
            </Button>
          ) : (
            <span />
          )}
          {finished ? (
            <Button
              onClick={() => {
                void Promise.allSettled(
                  (prepared?.attachments ?? []).map(removeMailAttachment),
                );
                setPrepared(null);
                setResult(null);
                request.current = null;
                onChange(emptyMailDraft());
                onClose();
              }}
            >
              完成
            </Button>
          ) : uncertain ? (
            <Button disabled={busy} onClick={() => void deliver(true)}>
              {busy ? (
                <LoaderCircle className="mail-compose-spinner" size={16} />
              ) : null}
              检查发送状态
            </Button>
          ) : prepared ? (
            <Button
              disabled={busy || result?.status === "failed"}
              onClick={() => void deliver()}
            >
              {busy ? (
                <LoaderCircle className="mail-compose-spinner" size={16} />
              ) : (
                <Send size={16} />
              )}{" "}
              {busy ? "正在发送…" : "确认发送"}
            </Button>
          ) : (
            <Button
              type="submit"
              form={`${title}-form`}
              disabled={busy || !config?.configured}
            >
              {busy ? (
                <LoaderCircle className="mail-compose-spinner" size={16} />
              ) : (
                <Send size={16} />
              )}
              确认邮件
            </Button>
          )}
        </footer>
      </section>
    </div>,
    document.body,
  );
}
