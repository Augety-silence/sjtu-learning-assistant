import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import {
  type AIWebsiteId,
  isAIWebsiteRequest,
  requestAIWebsite,
} from "@/lib/aiWebsiteNavigation";
import { getSettings, invoke, openExternal } from "@/lib/api";
import { createBoundedReadPool } from "@/lib/boundedReadPool";
import { runWithSystemBrowser } from "@/lib/inAppBrowser";
import type { SettingsStatus } from "@/lib/types";
import { uiClock } from "@/lib/uiClock";

const statusReads = createBoundedReadPool();

export const SCHOOL_MODEL_URL = "https://models.sjtu.edu.cn/api/v1";
export const AI_SOURCE_PREFERENCE = "sjtu.ai.connection-source";
export const SCHOOL_MODEL_APPLICATION_URL =
  "https://form.sjtu.edu.cn/infoplus/form/net_ai_api_apply/start";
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
  onManualKey,
  onOpenBrowser,
  onConfigured,
  guided = false,
  verified = false,
}: {
  onChange: (status: SettingsStatus) => void;
  onConfigured?: () => void;
  guided?: boolean;
  verified?: boolean;
  onBusyChange?: (busy: boolean) => void;
  onManualKey?: () => void;
  onOpenBrowser?: (site: string, url?: string) => void | Promise<void>;
}) {
  const [status, setStatus] = useState<SchoolStatus | null>(null);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [navigation, setNavigation] = useState<
    "application" | "progress" | "external" | null
  >(null);
  const [browserFailed, setBrowserFailed] = useState(false);
  const [browserNotice, setBrowserNotice] = useState("");
  const navigationOperation = useRef<object | null>(null);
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
  const configured = useRef(onConfigured);
  configured.current = onConfigured;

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
      if (row.saved) configured.current?.();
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
      navigationOperation.current = null;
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
    const timer = uiClock.setInterval(() => {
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
      uiClock.clearInterval(timer);
    };
  }, [importing, readStatus]);

  const acquire = async () => {
    if (navigationOperation.current || sending || importing) return;
    statusRevision.current += 1;
    setSending(true);
    setError("");
    setBrowserNotice("");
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
  const openBrowser = async (kind: "application" | "progress") => {
    if (navigationOperation.current || sending || importing) return;
    const operation = {};
    navigationOperation.current = operation;
    setNavigation(kind);
    setError("");
    setBrowserNotice("");
    try {
      if (onOpenBrowser) {
        await onOpenBrowser(
          "portal",
          kind === "application" ? SCHOOL_MODEL_APPLICATION_URL : undefined,
        );
        if (!alive.current || navigationOperation.current !== operation) return;
        if (guided && kind === "application")
          setBrowserNotice(
            "已切换到申请浏览器。页面加载后，请先阅读申请须知与责任承诺，由本人确认符合后勾选，再点击“Start（开始）”进入正式表单；填写本人联系邮箱与真实用途，核对后提交并等待审批。",
          );
        return;
      }
      const result =
        kind === "application"
          ? await invoke<{ site: string }>("campus_web_navigate", {
              site: "portal",
              profile: "default",
              action: "url",
              url: SCHOOL_MODEL_APPLICATION_URL,
            })
          : await invoke<{ site: string }>("campus_web_open", {
              site: "portal",
              profile: "default",
            });
      if (!alive.current || navigationOperation.current !== operation) return;
      if (!result || typeof result.site !== "string" || !result.site)
        throw new Error("未确认官方页面已打开，请重试或在系统浏览器打开申请。");
      localStorage.setItem("sjtu.ai.browser-site", result.site);
      localStorage.setItem("sjtu.ai.browser-open", "true");
      localStorage.setItem("sjtu.campus.panel-open", "true");
      localStorage.setItem("sjtu.campus.panel-tab", "browser");
      window.location.hash = "/ai-chat";
      if (isAIWebsiteRequest({ site: result.site, profile: "default" })) {
        requestAIWebsite(result.site as AIWebsiteId, "default");
      }
      window.dispatchEvent(new Event("sjtu-open-ai-browser"));
    } catch (reason) {
      if (alive.current && navigationOperation.current === operation) {
        setBrowserFailed(true);
        setError(
          reason instanceof Error
            ? reason.message
            : "官方页面未打开，请重试或在浏览器打开申请。",
        );
      }
    } finally {
      if (alive.current && navigationOperation.current === operation) {
        navigationOperation.current = null;
        setNavigation(null);
      }
    }
  };
  const openInSystemBrowser = async () => {
    if (navigationOperation.current || sending || importing) return;
    const operation = {};
    navigationOperation.current = operation;
    setNavigation("external");
    setError("");
    try {
      await runWithSystemBrowser(() =>
        openExternal(SCHOOL_MODEL_APPLICATION_URL),
      );
      if (alive.current && navigationOperation.current === operation)
        setBrowserNotice(
          "已请求在系统浏览器打开申请；该浏览器不共享 App 认证。",
        );
    } catch (reason) {
      if (alive.current && navigationOperation.current === operation)
        setError(
          reason instanceof Error
            ? reason.message
            : "系统浏览器未打开，可重试或手动填写本人密钥。",
        );
    } finally {
      if (alive.current && navigationOperation.current === operation) {
        navigationOperation.current = null;
        setNavigation(null);
      }
    }
  };
  const connectionMessage = verified
    ? "AI 连接已验证，可继续下一步。"
    : status?.phase === "not_applied"
      ? guided
        ? "尚未找到已批准申请。已提交的申请请查看进度并等待审批，不要重复申请。"
        : "未匹配到已批准申请，请查看进度。"
      : status?.phase === "key_missing"
        ? "未取得可用密钥，请查看进度或手动填写。"
        : status?.message ||
          (status?.saved ? "密钥已保存，连接未验证。" : "连接状态待确认。");
  return (
    <div className="school-model-connection" aria-label="致远一号连接">
      <div className="school-model-actions" role="group" aria-label="模型操作">
        <Button
          type="button"
          disabled={sending || importing || Boolean(navigation)}
          onClick={() => void openBrowser("application")}
        >
          {navigation === "application" ? "正在打开申请…" : "打开申请"}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={sending || importing || Boolean(navigation)}
          onClick={() => void acquire()}
        >
          {sending || importing ? "正在连接…" : "自动连接"}
        </Button>
      </div>
      <p role="status">{browserNotice || connectionMessage}</p>
      <div
        className="school-model-tools"
        role="group"
        aria-label="其他模型操作"
      >
        <Button
          type="button"
          variant={guided ? "outline" : "ghost"}
          disabled={sending || importing || Boolean(navigation)}
          onClick={() => void openBrowser("progress")}
        >
          查看进度
        </Button>
        {onManualKey && (
          <Button
            type="button"
            variant={guided ? "outline" : "ghost"}
            disabled={sending || importing || Boolean(navigation)}
            onClick={onManualKey}
          >
            {guided ? "已有 API Key" : "手动填写"}
          </Button>
        )}
        {browserFailed && !guided && (
          <Button
            type="button"
            variant={guided ? "outline" : "ghost"}
            disabled={sending || importing || Boolean(navigation)}
            onClick={() => void openInSystemBrowser()}
          >
            浏览器打开
          </Button>
        )}
      </div>
      <details className="school-model-guide" open={guided || undefined}>
        <summary>申请与审批说明</summary>
        <ol>
          <li>
            点击“打开申请”，在当前引导内登录交我办；也可搜索“‘致远一号’AI模型API申请（测试）”。
          </li>
          <li>
            先阅读申请须知与责任承诺，由本人确认符合后勾选承诺，再点击“Start（开始）”进入正式表单。
          </li>
          <li>
            填写本人联系邮箱与真实用途，例如课程学习或本人科研，由本人核对并提交。
          </li>
          <li>提交后等待邮箱发送 API 密钥，收到后点击“自动连接”。</li>
          <li>
            学校 Base URL 为 https://models.sjtu.edu.cn/api/v1，默认模型
            deepseek-chat；调用时连接校园网或学校 VPN。
          </li>
        </ol>
      </details>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
