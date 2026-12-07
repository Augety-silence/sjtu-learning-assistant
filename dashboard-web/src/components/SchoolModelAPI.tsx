import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { getSettings, invoke } from "@/lib/api";
import { createBoundedReadPool } from "@/lib/boundedReadPool";
import type { SettingsStatus } from "@/lib/types";

const statusReads = createBoundedReadPool();

export const SCHOOL_MODEL_URL = "https://models.sjtu.edu.cn/api/v1";
export const AI_SOURCE_PREFERENCE = "sjtu.ai.connection-source";
type SchoolStatus = {
  phase: string;
  message: string;
  saved: boolean;
  active: boolean;
  text_verified: boolean;
  account_revision?: string;
  settings_revision?: number;
  selected_instance?: string;
};

export function SchoolModelAPI({
  onChange,
  onBusyChange,
}: {
  onChange: (status: SettingsStatus) => void;
  onBusyChange?: (busy: boolean) => void;
}) {
  const [status, setStatus] = useState<SchoolStatus | null>(null);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [importPending, setImportPending] = useState(false);
  const importing =
    importPending ||
    status?.phase === "checking" ||
    status?.phase === "importing";
  const autoImport = useRef(false);
  const importSent = useRef(false);
  const importOperation = useRef<object | null>(null);
  const alive = useRef(true);
  const statusKey = useId();
  const statusRevision = useRef(0);
  const changed = useRef(onChange);
  changed.current = onChange;

  const accept = useCallback((row: SchoolStatus) => {
    if (!row || !alive.current) return;
    setStatus(row);
    if (row.phase === "ready" && autoImport.current && !importSent.current) {
      importSent.current = true;
      setImportPending(true);
      const revision = statusRevision.current;
      const operation = {};
      importOperation.current = operation;
      void invoke<SchoolStatus>("school_model_import", {
        account_revision: row.account_revision,
        settings_revision: row.settings_revision,
        instance_id: row.selected_instance,
        connect_current: true,
      })
        .then((next) => {
          if (
            revision !== statusRevision.current ||
            importOperation.current !== operation
          )
            return;
          statusRevision.current += 1;
          accept(next);
        })
        .catch((reason) => {
          if (
            !alive.current ||
            revision !== statusRevision.current ||
            importOperation.current !== operation
          )
            return;
          autoImport.current = false;
          importSent.current = false;
          setError(
            reason instanceof Error ? reason.message : "连接未完成，请重试。",
          );
        })
        .finally(() => {
          if (alive.current && importOperation.current === operation) {
            importOperation.current = null;
            setImportPending(false);
          }
        });
    }
    if (row.phase === "connected" && importSent.current) {
      statusRevision.current += 1;
      importOperation.current = null;
      setImportPending(false);
      importSent.current = false;
      autoImport.current = false;
      localStorage.setItem(AI_SOURCE_PREFERENCE, "school");
      void getSettings()
        .then((next) => {
          if (alive.current) changed.current(next);
        })
        .catch(() => {
          if (alive.current) setError("连接已保存，配置状态暂时无法刷新。");
        });
    }
  }, []);

  const readStatus = useCallback(
    async (signal: AbortSignal, message: string) => {
      const revision = statusRevision.current;
      try {
        const next = await statusReads(
          "school-model-status",
          () => invoke<SchoolStatus>("school_model_status"),
          signal,
          message,
          statusKey + ":" + revision,
        );
        if (!signal.aborted && revision === statusRevision.current)
          accept(next);
      } catch {
        if (!signal.aborted && revision === statusRevision.current)
          setError(message);
      }
    },
    [accept, statusKey],
  );

  useEffect(() => {
    alive.current = true;
    const controller = new AbortController();
    void readStatus(controller.signal, "暂时无法读取连接状态。");
    return () => {
      alive.current = false;
      statusRevision.current += 1;
      controller.abort();
    };
  }, [readStatus]);
  useEffect(() => {
    onBusyChange?.(sending || importing);
  }, [sending, importing, onBusyChange]);
  useEffect(() => () => onBusyChange?.(false), [onBusyChange]);
  useEffect(() => {
    if (!importing) return;
    const controller = new AbortController();
    let pending = false;
    const timer = window.setInterval(() => {
      if (pending) return;
      pending = true;
      void readStatus(
        controller.signal,
        "正在后台连接，状态暂时无法刷新。",
      ).finally(() => {
        pending = false;
      });
    }, 1000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [importing, readStatus]);

  const acquire = async () => {
    if (sending || importing) return;
    statusRevision.current += 1;
    setSending(true);
    setError("");
    autoImport.current = true;
    importSent.current = false;
    try {
      accept(await invoke<SchoolStatus>("school_model_check"));
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "连接未完成，请重试。",
      );
    } finally {
      setSending(false);
    }
  };
  const login = async () => {
    setSending(true);
    setError("");
    try {
      await invoke("campus_web_open", { site: "portal", profile: "default" });
      localStorage.setItem("sjtu.ai.browser-site", "portal");
      localStorage.setItem("sjtu.ai.browser-open", "true");
      window.location.hash = "/ai-chat";
      window.dispatchEvent(new Event("sjtu-open-ai-browser"));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "交我办未打开。");
    } finally {
      setSending(false);
    }
  };
  return (
    <div className="school-model-connection" aria-label="致远一号连接">
      <p>自动获取已批准申请中的 API Key，并配置学校模型接口。</p>
      <Button
        type="button"
        disabled={sending || importing}
        onClick={() => void acquire()}
      >
        {sending || importing ? "正在连接…" : "使用致远一号配置"}
      </Button>
      <p role="status">
        {status?.message ||
          (status?.saved
            ? "密钥已保存，本次启动尚未验证。"
            : "尚未连接致远一号。")}
      </p>
      {status?.phase === "needs_login" && (
        <Button
          type="button"
          variant="outline"
          disabled={sending}
          onClick={() => void login()}
        >
          登录交我办
        </Button>
      )}
      <details
        className="school-model-guide"
        open={
          status?.phase === "not_applied" || status?.phase === "key_missing"
            ? true
            : undefined
        }
      >
        <summary>还没申请？查看申请指引</summary>
        <ol>
          <li>登录交我办，搜索“致远一号”并完成 API 申请。</li>
          <li>等待审批通过和密钥签发。</li>
          <li>返回 AI 配置，点击“使用致远一号配置”。</li>
        </ol>
        <Button
          type="button"
          variant="outline"
          disabled={sending || importing}
          onClick={() => void login()}
        >
          前往交我办
        </Button>
      </details>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
