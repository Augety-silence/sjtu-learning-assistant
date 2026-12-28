import { Cable, Download, ExternalLink, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
import { Button } from "@/components/ui/Button";
import { invoke } from "@/lib/api";
import { uiClock } from "@/lib/uiClock";

type Request = { kind: "mcp" | "skill"; id: string };
type Field = {
  name: string;
  label: string;
  secret?: boolean;
  required?: boolean;
};
type Item = {
  id: string;
  title?: string;
  name: string;
  description: string;
  documentation?: string;
  repository?: string;
  licenseStatus?: string;
  setupNotes?: string;
  connection?: Record<string, unknown>;
  auth?: {
    method: string;
    label?: string;
    notes?: string;
    credentialFields?: Field[];
  };
};
type Draft = { draftId: string; kind: "mcp" | "skill"; item: Item };
type Job = {
  jobId: string;
  serviceId: string;
  status: string;
  message?: string;
};

/** 网页不传凭据：目录预览、配置与第三方授权都在本机完成。 */
export function MarketSetupDialog({
  onOpenSettings,
  onActiveChange,
}: {
  onOpenSettings: () => void;
  onActiveChange?: (active: boolean) => void;
}) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [serviceId, setServiceId] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const open = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    let reading = false;
    const poll = async () => {
      const preview =
        document.documentElement.dataset.productPreview === "true" ||
        Boolean(window.__SJTU_GALLERY_AUDIT__);
      const bridgeReady = typeof window.pywebview?.api?.invoke === "function";
      if (preview || !bridgeReady || open.current || reading) return;
      reading = true;
      try {
        const pending = await invoke<{ request: Request | null }>(
          "market_pending",
        );
        if (!pending.request || !alive.current) return;
        open.current = true;
        onActiveChange?.(true);
        const prepared = await invoke<Draft>("market_prepare", pending.request);
        if (alive.current) {
          setDraft(prepared);
          setError("");
          setMessage("");
          setServiceId("");
          setJob(null);
        }
      } catch (reason) {
        if (open.current && alive.current) {
          setError(
            reason instanceof Error ? reason.message : "市场资源读取失败。",
          );
          open.current = false;
          onActiveChange?.(false);
        }
      } finally {
        reading = false;
      }
    };
    const interval = uiClock.setInterval(() => {
      void poll();
    }, 2000);
    void poll();
    return () => {
      alive.current = false;
      uiClock.clearInterval(interval);
      onActiveChange?.(false);
    };
  }, [onActiveChange]);
  useEffect(() => {
    if (!job || job.status !== "waiting_login") return;
    let stopped = false;
    const interval = uiClock.setInterval(() => {
      void invoke<Job>("market_oauth_status", { jobId: job.jobId })
        .then((value) => {
          if (!stopped) {
            setJob(value);
            setMessage(value.message || "等待第三方登录完成。");
          }
        })
        .catch(() => {
          if (!stopped) setError("登录状态暂时无法读取，请稍后重试。");
        });
    }, 1500);
    return () => {
      stopped = true;
      uiClock.clearInterval(interval);
    };
  }, [job]);
  const close = () => {
    if (job?.status === "waiting_login")
      void invoke("market_oauth_cancel", { jobId: job.jobId }).catch(() => {});
    setDraft(null);
    setFields({});
    setClientId("");
    setClientSecret("");
    setJob(null);
    setError("");
    open.current = false;
    onActiveChange?.(false);
  };
  const perform = async () => {
    if (!draft) return;
    setBusy(true);
    setError("");
    try {
      const result = await invoke<{
        status: string;
        serviceId?: string;
        oauth?: boolean;
      }>("market_confirm", { draftId: draft.draftId, fields, confirmed: true });
      if (!open.current) return;
      setServiceId(result.serviceId || "");
      setMessage(
        result.oauth
          ? "配置已保存，继续完成第三方登录。"
          : result.status === "imported"
            ? "技能已导入。脚本按应用原设置保持关闭。"
            : "服务已连接，请在 MCP 配置中选择需要的工具。",
      );
      setFields({});
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "配置未完成，请重试。",
      );
    } finally {
      setBusy(false);
    }
  };
  const login = async () => {
    setBusy(true);
    setError("");
    try {
      const value = await invoke<Job>("market_oauth_start", {
        serviceId,
        ...(clientId ? { clientId } : {}),
        ...(clientSecret ? { clientSecret } : {}),
      });
      if (!open.current) {
        void invoke("market_oauth_cancel", { jobId: value.jobId }).catch(
          () => {},
        );
        return;
      }
      setJob(value);
      setMessage("请在系统浏览器中完成第三方授权。");
      setClientSecret("");
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "登录未开始，请重试。",
      );
    } finally {
      setBusy(false);
    }
  };
  if (!draft)
    return error ? (
      <div role="alert" className="extension-error">
        {error}
      </div>
    ) : null;
  const item = draft.item;
  return (
    <ExtensionConfigDialog
      title={`配置 ${item.title || item.name}`}
      onClose={close}
      stableFrame={false}
    >
      <div className="space-y-4 p-5 text-sm leading-6">
        <p>{item.description}</p>
        <p className="text-[var(--v2-muted)]">{item.licenseStatus}</p>
        {item.documentation && (
          <p>
            <a
              className="inline-flex items-center gap-1.5 underline underline-offset-4"
              href={item.documentation}
              target="_blank"
              rel="noopener noreferrer"
            >
              官方接入说明 <ExternalLink size={14} />
            </a>
          </p>
        )}
        {item.setupNotes && <p>{item.setupNotes}</p>}
        {item.auth?.notes && item.auth.notes !== item.setupNotes && (
          <p>{item.auth.notes}</p>
        )}
        {draft.kind === "mcp" && (
          <details className="space-y-3">
            <summary className="cursor-pointer font-medium">连接配置</summary>
            <pre className="max-h-52 overflow-auto whitespace-pre-wrap break-all rounded-md bg-[var(--v2-soft)] p-3 text-xs">
              {JSON.stringify(item.connection, null, 2)}
            </pre>
          </details>
        )}
        {!message &&
          (item.auth?.credentialFields || []).map((field) => (
            <label
              key={field.name}
              className="extension-config-field flex flex-col gap-2"
            >
              {field.label}
              {field.required ? "（必填）" : ""}
              <input
                className="w-full rounded-md border border-[var(--v2-line)] bg-[var(--v2-bg)] px-3 py-2"
                type={field.secret ? "password" : "text"}
                value={fields[field.name] || ""}
                autoComplete="off"
                required={field.required}
                onChange={(event) =>
                  setFields((values) => ({
                    ...values,
                    [field.name]: event.target.value,
                  }))
                }
              />
            </label>
          ))}
        {error && (
          <p role="alert" className="extension-error">
            {error}
          </p>
        )}
        {message && <p role="status">{message}</p>}
        {!message && (
          <Button
            type="button"
            className="inline-flex items-center gap-2"
            disabled={busy}
            onClick={() => {
              void perform();
            }}
          >
            {draft.kind === "skill" ? (
              <Download size={16} />
            ) : (
              <Cable size={16} />
            )}{" "}
            {busy
              ? "正在配置…"
              : draft.kind === "skill"
                ? "确认并导入技能"
                : "确认并配置服务"}
          </Button>
        )}
        {serviceId &&
          item.auth?.method === "oauth" &&
          job?.status !== "connected" &&
          job?.status !== "authorized" && (
            <>
              <details className="space-y-3">
                <summary className="cursor-pointer font-medium">
                  使用已注册的 OAuth 客户端
                </summary>
                <p>部分服务要求客户端预注册，请按官方说明填写。</p>
                <label className="flex flex-col gap-2">
                  客户端 ID
                  <input
                    className="w-full rounded-md border border-[var(--v2-line)] bg-[var(--v2-bg)] px-3 py-2"
                    value={clientId}
                    autoComplete="off"
                    onChange={(event) => setClientId(event.target.value)}
                  />
                </label>
                <label className="flex flex-col gap-2">
                  客户端密钥（如需）
                  <input
                    className="w-full rounded-md border border-[var(--v2-line)] bg-[var(--v2-bg)] px-3 py-2"
                    type="password"
                    value={clientSecret}
                    autoComplete="off"
                    onChange={(event) => setClientSecret(event.target.value)}
                  />
                </label>
              </details>
              <Button
                type="button"
                className="inline-flex items-center gap-2"
                disabled={busy || job?.status === "waiting_login"}
                onClick={() => {
                  void login();
                }}
              >
                <ExternalLink size={16} />{" "}
                {job?.status === "waiting_login"
                  ? "等待第三方授权…"
                  : "登录第三方并连接"}
              </Button>
              {job?.status === "waiting_login" && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    void invoke<Job>("market_oauth_cancel", {
                      jobId: job.jobId,
                    }).then(setJob);
                  }}
                >
                  取消登录
                </Button>
              )}
            </>
          )}
        {message && (
          <Button
            type="button"
            className="inline-flex items-center gap-2"
            variant="outline"
            onClick={() => {
              close();
              onOpenSettings();
            }}
          >
            <RefreshCw size={16} /> 查看应用配置
          </Button>
        )}
      </div>
    </ExtensionConfigDialog>
  );
}
