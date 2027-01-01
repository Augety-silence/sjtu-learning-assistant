import {
  ArrowUpRight,
  AudioLines,
  BookOpen,
  Bot,
  Database,
  KeyRound,
  PackageOpen,
  Pencil,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  AnimatePresence,
  motion,
  useIsPresent,
  useReducedMotion,
} from "motion/react";
import {
  type FormEvent,
  type RefObject,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import settingsFirstConfigIllustration from "@/assets/empty-states/settings-first-config.webp";
import { AIExternalMCP } from "@/components/AIExternalMCP";
import { AppUpdateStatus } from "@/components/AppUpdateStatus";
import { ASRSettingsPanel } from "@/components/ASRSettingsPanel";
import { CampusBrowserScreen } from "@/components/CampusBrowserScreen";
import { CanvasReadingSettings } from "@/components/CanvasReadingSettings";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
import {
  GuidedConfigurationBrowserHelp,
  GuidedConfigurationHelp,
} from "@/components/GuidedConfigurationHelp";
import { JAccountConnections } from "@/components/JAccountConnections";
import {
  AI_SOURCE_PREFERENCE,
  SCHOOL_MODEL_URL,
  SchoolModelAPI,
} from "@/components/SchoolModelAPI";
import {
  AIReplyPreferences,
  GeneralPreferences,
} from "@/components/SettingsPreferences";
import { ErrorState, LoadingState } from "@/components/States";
import { ThemePreview } from "@/components/ThemePreview";
import { useToast } from "@/components/Toast";
import { TokenUsageDashboard } from "@/components/TokenUsageDashboard";
import { UserMemoryPanel } from "@/components/UserMemoryPanel";
import { Button } from "@/components/ui/Button";
import { InfoTooltip } from "@/components/ui/InfoTooltip";
import { SecretInput } from "@/components/ui/SecretInput";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import {
  authorizeUnifiedKeychain,
  checkForUpdates,
  connectCanvasWeb,
  deleteCredential,
  exportDebugBundle,
  getSettings,
  invoke,
  openExternal,
  organizeArchive,
  pickArchiveRoot,
  saveCredential,
  testAiConnection,
  updateSettings,
} from "@/lib/api";
import { applyChatDisplay } from "@/lib/chatDisplay";
import { applyMailResourcePolicy } from "@/lib/mailResourcePolicy";
import { motionDuration, motionEase } from "@/lib/motion";
import { type OnboardingCheck, verifyOnboarding } from "@/lib/onboarding";
import {
  takeCanvasSetupRequest,
  takeSchoolModelSetupRequest,
} from "@/lib/schoolModelSetup";
import type {
  AppInstallationStatus,
  SettingsStatus,
  ThemeMode,
  UpdateCheckResult,
} from "@/lib/types";
import { useModalFocus } from "@/lib/useModalFocus";
import { V2SettingsSurface } from "@/v2/Settings";
import { StorageManagement } from "./StorageManagement";

const AI_MODELS = [
  "deepseek-chat",
  "deepseek-reasoner",
  "minimax",
  "minimax-m2.7",
  "qwen",
  "qwen3.8-27b",
] as const;
const CONFIGURATION_GUIDE_URL =
  "https://my.feishu.cn/wiki/S1RywYx2gilgEtkOne0cTsqpnzd";
const CANVAS_DASHBOARD_URL = "https://oc.sjtu.edu.cn/";
const CANVAS_ACCOUNT_SETTINGS_URL =
  "https://oc.sjtu.edu.cn/profile/settings#access_tokens_holder";
const canvasConnectionMessages: Record<string, string> = {
  signed_in: "Canvas 网页已连接。",
  opening: "正在打开 Canvas 登录页。",
  needs_login: "请在 Canvas 官方页面登录。",
  missing_token: "未保存 Canvas 令牌，可手动配置。",
  invalid_token: "Canvas 令牌已失效，请重新配置。",
  forbidden: "Canvas 登录权限不足，可手动登录。",
  network_error: "Canvas 网络未连接，请稍后重试。",
  invalid_response: "未确认 Canvas 连接状态，可手动登录。",
  busy: "Canvas 正在连接，请稍后重试。",
  cancelled: "已取消连接，可继续手动配置。",
  unsupported: "当前平台不支持本机连接，可手动登录。",
  server_error: "Canvas 服务暂不可用，请稍后重试。",
  credential_unavailable: "本机凭据暂不可用，可手动配置。",
};

const OFFICIAL_RELEASE_URL =
  "https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest";
type ConfigKind = "canvas" | "ai";

const themeOptions = [
  {
    mode: "system",
    label: "跟随系统",
    description: "自动匹配系统外观",
  },
  { mode: "light", label: "浅色", description: "始终使用浅色外观" },
  { mode: "dark", label: "深色", description: "始终使用深色外观" },
] as const;

const configMeta = {
  canvas: {
    title: "Canvas",
    secretLabel: "Canvas 令牌",
    placeholder: "输入 Canvas 令牌",
    icon: Database,
  },
  ai: {
    title: "AI 模型",
    secretLabel: "API Key",
    placeholder: "粘贴 API Key",
    icon: Bot,
  },
} as const;

export function SettingsView({
  onArchiveChanged,
  onThemeModeChange,
  initialSection,
  guidedConfiguration,
  guideStep,
  configurationVerified = false,
  onConfigurationClosed,
  onConfigured,
  onBusyChange,
}: {
  initialSection?: string;
  guidedConfiguration?: ConfigKind | "speech";
  guideStep?: number;
  configurationVerified?: boolean;
  onConfigurationClosed?: () => void;
  onConfigured?: (kind: ConfigKind) => void;
  onBusyChange?: (busy: boolean) => void;
  onArchiveChanged?: () => void;
  onThemeModeChange?: (mode: ThemeMode) => void;
}) {
  const [status, setStatus] = useState<SettingsStatus | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [isOrganizing, setIsOrganizing] = useState(false);
  const organizePendingRef = useRef(false);
  const [interactionBusy, setInteractionBusy] = useState(false);
  const [canvasCheck, setCanvasCheck] = useState<OnboardingCheck | null>(null);
  const [setupTarget, setSetupTarget] = useState<ConfigKind | null>(() => {
    if (guidedConfiguration)
      return guidedConfiguration === "speech" ? null : guidedConfiguration;
    const canvas = takeCanvasSetupRequest();
    const school = takeSchoolModelSetupRequest();
    return canvas ? "canvas" : school ? "ai" : null;
  });
  const [schoolTargetActive, setSchoolTargetActive] = useState(
    setupTarget === "ai",
  );
  const [editing, setEditing] = useState<ConfigKind | null>(setupTarget);
  const [asrEditing, setASREditing] = useState(false);
  const [aiBaseUrl, setAiBaseUrl] = useState("");
  const [aiModel, setAiModel] = useState("");
  const [secret, setSecret] = useState("");
  const [configurationNotice, setConfigurationNotice] = useState("");
  const [configurationError, setConfigurationError] = useState("");
  useEffect(() => {
    onBusyChange?.(Boolean(busy) || interactionBusy || isOrganizing);
  }, [busy, interactionBusy, isOrganizing, onBusyChange]);
  useEffect(() => () => onBusyChange?.(false), [onBusyChange]);
  const [updateError, setUpdateError] = useState("");
  const [updateResult, setUpdateResult] = useState<UpdateCheckResult | null>(
    null,
  );
  const [updateInstallation, setUpdateInstallation] =
    useState<AppInstallationStatus>();
  const updatePending = useRef(false);
  const handleUpdateInstallation = useCallback(
    (next: AppInstallationStatus) => setUpdateInstallation(next),
    [],
  );
  const windowsManualUpdate =
    (updateResult?.delivery_mode ?? updateInstallation?.delivery_mode) ===
    "windows_manual";
  const updateReady = updateInstallation?.phase === "ready_to_install";
  const updateActive = [
    "downloading",
    "verifying",
    "preparing",
    "waiting",
    "installing",
  ].includes(updateInstallation?.phase ?? "");
  const handleASRBusy = useCallback(
    (active: boolean) => setBusy(active ? "asr-task" : ""),
    [],
  );
  const handleSchoolBusy = useCallback(
    (active: boolean) => setBusy(active ? "school-api" : ""),
    [],
  );
  const configTriggerRef = useRef<HTMLButtonElement>(null);
  const { showToast } = useToast();

  const applyStatus = useCallback(
    (next: SettingsStatus) => {
      setStatus(next);
      applyChatDisplay(next);
      applyMailResourcePolicy(next);
      setAiBaseUrl(next.ai_base_url);
      setAiModel(next.ai_model);
      onThemeModeChange?.(next.theme_mode);
    },
    [onThemeModeChange],
  );

  const load = useCallback(async () => {
    setError("");
    try {
      applyStatus(await getSettings());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "设置状态读取失败");
    }
  }, [applyStatus]);

  useEffect(() => {
    void load();
  }, [load]);

  // 操作进行中会禁用整组控件；Chromium/WebView2 会把已聚焦的禁用控件的焦点
  // 移到 <body>。记录发起操作时的焦点，结束后若焦点仍落在 body 上则归还。
  const busyFocusRef = useRef<HTMLElement | null>(null);
  const startBusy = (action: string) => {
    const active = document.activeElement;
    busyFocusRef.current =
      active instanceof HTMLElement && active !== document.body ? active : null;
    setBusy(action);
  };
  const authorizeKeychain = async () => {
    startBusy("keychain");
    try {
      const next = await authorizeUnifiedKeychain();
      applyStatus(next);
      showToast({
        id: "keychain-authorize",
        kind: next.unified_keychain?.state === "ready" ? "success" : "error",
        message: next.unified_keychain?.message ?? "钥匙串状态已更新。",
      });
    } catch (reason) {
      showToast({
        id: "keychain-authorize",
        kind: "error",
        message: reason instanceof Error ? reason.message : "钥匙串授权失败。",
      });
    } finally {
      setBusy("");
    }
  };
  useEffect(() => {
    if (busy) return;
    const target = busyFocusRef.current;
    busyFocusRef.current = null;
    const current = document.activeElement;
    if (
      !target?.isConnected ||
      (current && current !== document.body) ||
      target.matches(":disabled") ||
      target.closest('[inert], [aria-hidden="true"]')
    ) {
      return;
    }
    target.focus({ preventScroll: true });
  }, [busy]);

  const update = async (
    changes: Partial<
      Pick<
        SettingsStatus,
        | "auto_download_current_term"
        | "current_term_md_enabled"
        | "material_scope"
        | "original_policy"
        | "canvas_skipped_course_ids"
        | "organize_by_category"
        | "mail_account"
        | "ai_enabled"
        | "ai_base_url"
        | "ai_model"
        | "theme_mode"
        | "ai_chat_font_size"
        | "ai_chat_send_shortcut"
        | "ai_reply_language"
        | "ai_attachment_context_budget"
        | "ai_code_line_numbers"
        | "mail_block_external_resources"
      >
    >,
  ) => {
    startBusy("update");
    try {
      applyStatus(await updateSettings(changes));
      showToast({
        id: "settings-update",
        kind: "success",
        message: "设置已保存。",
      });
    } catch (reason) {
      showToast({
        id: "settings-update",
        kind: "error",
        message: reason instanceof Error ? reason.message : "设置保存失败",
      });
    } finally {
      setBusy("");
    }
  };

  const saveConfig = async (event: FormEvent) => {
    event.preventDefault();
    if (!editing || busy) return;
    const kind = editing;
    if (guidedConfiguration && kind === "canvas" && !secret.trim()) {
      if (!status?.canvas_token_saved) return;
      setConfigurationError("");
      setConfigurationNotice(
        "使用已保存的 Canvas 令牌。连接验证结果显示在本步骤上方。",
      );
      onConfigured?.("canvas");
      return;
    }
    startBusy(`save-${kind}`);
    setConfigurationNotice("");
    setConfigurationError("");
    // 非敏感字段已写入但随后凭据保存失败时，仍需同步界面状态，避免显示旧值。
    let partial: SettingsStatus | null = null;
    try {
      let next = status as SettingsStatus;
      if (editing === "ai") {
        next = await updateSettings({
          ai_base_url: aiBaseUrl.trim(),
          ai_model: aiModel,
        });
        partial = next;
        if (secret.trim()) next = await saveCredential("ai", secret);
        localStorage.setItem(AI_SOURCE_PREFERENCE, "custom");
      } else if (secret.trim()) {
        next = await saveCredential(editing, secret);
      }
      applyStatus(next);
      setSecret("");
      if (kind === "canvas") setCanvasCheck(null);
      if (guidedConfiguration) {
        setConfigurationNotice("配置已保存。连接验证结果显示在本步骤上方。");
      } else {
        setEditing(null);
        onConfigurationClosed?.();
      }
      if (kind === "canvas" ? next.canvas_token_saved : next.ai_key_saved)
        onConfigured?.(kind);
      if (!guidedConfiguration)
        showToast({
          id: "settings-credential",
          kind: "success",
          message: `${configMeta[editing].title} 配置已保存。敏感信息仅存入 ${next.credential_storage_name}。`,
        });
    } catch (reason) {
      if (partial) applyStatus(partial);
      setConfigurationError(
        reason instanceof Error ? reason.message : "配置保存失败",
      );
      if (!guidedConfiguration)
        showToast({
          id: "settings-credential",
          kind: "error",
          message: reason instanceof Error ? reason.message : "配置保存失败",
        });
    } finally {
      setBusy("");
    }
  };

  const removeCredential = async () => {
    if (
      !editing ||
      !window.confirm(
        `确定删除${configMeta[editing].secretLabel}？删除后该连接将停止同步，需重新填写凭据才能恢复。`,
      )
    )
      return;
    startBusy(`delete-${editing}`);
    try {
      applyStatus(await deleteCredential(editing));
      setSecret("");
      // 关闭弹窗以把焦点还给“修改配置”触发按钮；否则删除后焦点会落到 <body>。
      setEditing(null);
      showToast({
        id: "settings-credential",
        kind: "success",
        message: "凭据已删除。",
      });
    } catch (reason) {
      showToast({
        id: "settings-credential",
        kind: "error",
        message: reason instanceof Error ? reason.message : "凭据删除失败",
      });
    } finally {
      setBusy("");
    }
  };

  const openConfigurationGuide = async () => {
    try {
      await openExternal(CONFIGURATION_GUIDE_URL);
    } catch (reason) {
      showToast({
        id: "settings-guide",
        kind: "error",
        message: reason instanceof Error ? reason.message : "配置指南打开失败",
      });
    }
  };

  const exportDiagnostics = async () => {
    startBusy("debug-bundle");
    showToast({
      id: "debug-bundle",
      kind: "info",
      message: "正在打包已脱敏的运行日志…",
      duration: 0,
    });
    try {
      const result = await exportDebugBundle();
      if (result.status === "cancelled") {
        showToast({
          id: "debug-bundle",
          kind: "info",
          message: "已取消保存调试包。",
        });
        return;
      }
      showToast({
        id: "debug-bundle",
        kind: "success",
        message: `调试包已保存：${result.filename ?? "debug.zip"}`,
      });
    } catch (reason) {
      showToast({
        id: "debug-bundle",
        kind: "error",
        message: reason instanceof Error ? reason.message : "调试包生成失败",
      });
    } finally {
      setBusy("");
    }
  };

  const checkUpdate = async () => {
    if (updatePending.current || updateActive) return;
    updatePending.current = true;
    startBusy("update-check");
    setUpdateError("");
    try {
      const result = await checkForUpdates();
      setUpdateResult(result);
      if (result.installation) setUpdateInstallation(result.installation);
      showToast({
        id: "update-check",
        kind: result.update_available ? "info" : "success",
        message: result.update_available
          ? result.delivery_mode === "windows_manual" && result.installation
            ? result.installation.phase === "ready_to_install"
              ? `新版 ${result.latest_version} 安装包已保存到桌面，请双击安装。`
              : `发现新版本 ${result.latest_version}，正在下载到桌面。`
            : result.automatic_install
              ? `发现新版本 ${result.latest_version}，已开始自动更新。`
              : `发现新版本 ${result.latest_version}。`
          : "当前已是最新版本。",
      });
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : "更新检查失败";
      setUpdateError(message);
      showToast({
        id: "update-check",
        kind: "error",
        message,
      });
    } finally {
      updatePending.current = false;
      setBusy("");
    }
  };

  const openReleasePage = async () => {
    const url =
      updateResult?.download_plan?.release_page_url ??
      updateResult?.release?.page_url ??
      OFFICIAL_RELEASE_URL;
    try {
      await openExternal(url);
    } catch (reason) {
      showToast({
        id: "update-release",
        kind: "error",
        message: reason instanceof Error ? reason.message : "发布页打开失败",
      });
    }
  };

  const chooseFolder = async () => {
    startBusy("pick");
    try {
      const result = await pickArchiveRoot();
      applyStatus(result.settings);
      showToast({
        id: "settings-pick-folder",
        kind: result.cancelled ? "info" : "success",
        message: result.cancelled ? "已取消选择。" : "归档目录已更新。",
      });
    } catch (reason) {
      showToast({
        id: "settings-pick-folder",
        kind: "error",
        message: reason instanceof Error ? reason.message : "目录选择失败",
      });
    } finally {
      setBusy("");
    }
  };

  const organize = async () => {
    if (organizePendingRef.current) return;
    organizePendingRef.current = true;
    setIsOrganizing(true);
    startBusy("organize");
    try {
      const result = await organizeArchive();
      showToast({
        id: "settings-organize",
        kind:
          result.failed > 0 || result.knowledge_issues?.length
            ? "info"
            : "success",
        message: `整理完成：移动 ${result.moved}，失败 ${result.failed}${result.knowledge_issues?.length ? "；知识库需核对" : ""}。`,
      });
      onArchiveChanged?.();
    } catch (reason) {
      showToast({
        id: "settings-organize",
        kind: "error",
        message: reason instanceof Error ? reason.message : "整理失败",
      });
    } finally {
      organizePendingRef.current = false;
      setIsOrganizing(false);
      setBusy((current) => (current === "organize" ? "" : current));
    }
  };

  const testAI = async () => {
    startBusy("ai-test");
    try {
      const result = await testAiConnection();
      showToast({
        id: "settings-ai-test",
        kind: "success",
        message: `AI 连接测试成功：${result.model}。`,
      });
    } catch (reason) {
      showToast({
        id: "settings-ai-test",
        kind: "error",
        message: reason instanceof Error ? reason.message : "AI 连接测试失败",
      });
    } finally {
      setBusy("");
    }
  };

  if (!status && error) return <ErrorState message={error} retry={load} />;
  if (!status) return <LoadingState label="正在读取系统设置…" />;

  const savedByKind: Record<ConfigKind, boolean> = {
    canvas: status.canvas_token_saved,
    ai: status.ai_key_saved,
  };
  const isFirstConfig = !Object.values(savedByKind).some(Boolean);
  const configuration = (
    <AnimatePresence initial={false}>
      {editing && (
        <ConfigDialog
          kind={editing}
          inline={Boolean(guidedConfiguration)}
          guideStep={guideStep}
          configurationVerified={configurationVerified}
          configurationNotice={configurationNotice}
          configurationError={configurationError}
          onInteractionBusy={setInteractionBusy}
          forceSchoolSource={schoolTargetActive}
          saved={editing === "ai" ? status.ai_key_saved : savedByKind[editing]}
          busy={Boolean(busy)}
          busyAction={
            busy === `save-${editing}`
              ? "save"
              : busy === `delete-${editing}`
                ? "delete"
                : busy === "ai-test"
                  ? "test"
                  : null
          }
          aiBaseUrl={aiBaseUrl}
          aiModel={aiModel}
          secret={secret}
          storageName={status.credential_storage_name}
          triggerRef={configTriggerRef}
          onAiBaseUrl={setAiBaseUrl}
          onAiModel={setAiModel}
          onSecret={setSecret}
          onClose={() => {
            if (busy) return;
            if (guidedConfiguration) {
              onConfigurationClosed?.();
              return;
            }
            setAiBaseUrl(status.ai_base_url);
            setAiModel(status.ai_model);
            // 关闭即清掉内存中未提交的明文凭据，避免残留在组件 state。
            setSecret("");
            setEditing(null);
            setSchoolTargetActive(false);
            setSetupTarget(null);
            onConfigurationClosed?.();
          }}
          onSave={saveConfig}
          onDelete={() => void removeCredential()}
          onTestAI={() => void testAI()}
          onSchoolConnected={applyStatus}
          onSchoolConfigured={() => {
            setConfigurationError("");
            if (guidedConfiguration)
              setConfigurationNotice(
                "配置已保存。连接验证结果显示在本步骤上方。",
              );
            onConfigured?.("ai");
          }}
          onSchoolBusy={handleSchoolBusy}
          onSchoolModel={(model) => void update({ ai_model: model })}
        />
      )}
    </AnimatePresence>
  );
  if (guidedConfiguration === "speech")
    return (
      <section
        className="config-dialog speech-config-inline"
        aria-label="语音配置"
      >
        <header>
          <h3>语音配置</h3>
        </header>
        <ASRSettingsPanel
          guided
          guideStep={guideStep}
          status={status}
          onChange={applyStatus}
          onBusyChange={handleASRBusy}
          onSaved={onConfigurationClosed}
        />
        <footer className="config-dialog-footer">
          <Button
            type="button"
            variant="ghost"
            disabled={Boolean(busy)}
            onClick={onConfigurationClosed}
          >
            返回引导
          </Button>
        </footer>
      </section>
    );
  if (guidedConfiguration) return configuration;

  return (
    <V2SettingsSurface
      initialSection={setupTarget ? "configuration-title" : initialSection}
    >
      <GeneralPreferences
        status={status}
        busy={Boolean(busy)}
        onChange={(changes) => void update(changes)}
        aria-labelledby="general-settings-title"
      />
      <section className="settings-panel" aria-labelledby="mcp-settings-title">
        <div className="section-header">
          <h3 id="mcp-settings-title">MCP 服务</h3>
        </div>
        <AIExternalMCP />
      </section>
      <AIReplyPreferences
        status={status}
        busy={Boolean(busy)}
        onChange={(changes) => void update(changes)}
        aria-labelledby="ai-preferences-title"
      />
      <section className="settings-panel" aria-labelledby="user-memory-title">
        <UserMemoryPanel />
      </section>
      {status.credential_status_error && (
        <p className="settings-warning" role="status">
          {status.credential_status_error}
        </p>
      )}

      <section
        className="settings-panel settings-appearance"
        aria-labelledby="appearance-title"
      >
        <div className="section-header">
          <div>
            <h3 id="appearance-title">外观</h3>
          </div>
        </div>
        <div
          className="theme-options theme-preview-options"
          role="radiogroup"
          aria-labelledby="appearance-title"
        >
          {themeOptions.map(({ mode, label, description }) => {
            const selected = status.theme_mode === mode;
            return (
              <label
                key={mode}
                title={description}
                className={
                  selected ? "theme-option is-selected" : "theme-option"
                }
              >
                <input
                  className="sr-only"
                  type="radio"
                  name="theme-mode"
                  value={mode}
                  checked={selected}
                  disabled={Boolean(busy)}
                  onChange={() => void update({ theme_mode: mode })}
                />
                <ThemePreview mode={mode} />
                <span>
                  <strong>{label}</strong>
                </span>
              </label>
            );
          })}
        </div>
      </section>

      <TokenUsageDashboard />

      <section
        className="configuration-section"
        aria-labelledby="configuration-title"
      >
        <div className="section-header">
          <div className="heading-with-info">
            <h3 id="configuration-title">连接配置</h3>
            <InfoTooltip label="凭据存储说明">
              集中管理连接凭据；敏感信息只保存到{" "}
              {status.credential_storage_name}。
            </InfoTooltip>
          </div>
          <button
            type="button"
            className="configuration-guide-link"
            aria-label="打开连接配置指南"
            onClick={() => void openConfigurationGuide()}
          >
            <BookOpen aria-hidden="true" />
            <span>配置指南</span>
            <ArrowUpRight aria-hidden="true" />
          </button>
        </div>
        {status.unified_keychain?.supported && (
          <div className="settings-keychain-status" role="status">
            <KeyRound aria-hidden="true" />
            <div>
              <strong>本机配置</strong>
              <p>{status.unified_keychain.message}</p>
            </div>
            <Button
              variant="outline"
              disabled={Boolean(busy)}
              onClick={() => void authorizeKeychain()}
            >
              {busy === "keychain"
                ? "连接中…"
                : status.unified_keychain.state === "migration_required"
                  ? "迁移旧配置"
                  : "重试连接"}
            </Button>
          </div>
        )}
        {isFirstConfig && (
          <div
            className="settings-first-config-illustration"
            aria-hidden="true"
          >
            <img src={settingsFirstConfigIllustration} alt="" />
          </div>
        )}
        <div className="configuration-grid">
          <JAccountConnections />
          {(Object.keys(configMeta) as ConfigKind[]).map((kind) => {
            const meta = configMeta[kind];
            const Icon = meta.icon;
            return (
              <article className="configuration-card" key={kind}>
                <span className="configuration-icon">
                  <Icon aria-hidden="true" />
                </span>
                <div>
                  <h4>{meta.title}</h4>
                  <span
                    className={
                      savedByKind[kind]
                        ? "config-status configured"
                        : "config-status"
                    }
                  >
                    {kind === "canvas"
                      ? !savedByKind[kind]
                        ? "未配置"
                        : canvasCheck
                          ? canvasCheck.verified
                            ? "连接已验证"
                            : "验证未通过"
                          : "令牌已保存"
                      : savedByKind[kind]
                        ? "已配置"
                        : "未配置"}
                  </span>
                  {kind === "canvas" && savedByKind[kind] && canvasCheck && (
                    <p role={canvasCheck.verified ? "status" : "alert"}>
                      {canvasCheck.message}
                    </p>
                  )}
                </div>
                {kind === "canvas" && (
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={Boolean(busy) || !status.canvas_token_saved}
                    loading={busy === "canvas-verify"}
                    loadingLabel="验证中…"
                    onClick={async () => {
                      startBusy("canvas-verify");
                      setCanvasCheck(null);
                      try {
                        setCanvasCheck(
                          (await verifyOnboarding("canvas")).checks.canvas,
                        );
                      } catch (reason) {
                        setCanvasCheck({
                          verified: false,
                          status: "error",
                          message:
                            reason instanceof Error
                              ? reason.message
                              : "Canvas 连接验证失败，请检查凭据和网络。",
                        });
                      } finally {
                        setBusy("");
                      }
                    }}
                  >
                    {canvasCheck ? "重新验证" : "验证连接"}
                  </Button>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  className="configuration-edit-button"
                  // 弹窗在 busy 时不可关闭；长任务（如 AI 归档整理）进行中打开会把用户困在弹窗里。
                  disabled={Boolean(busy)}
                  onClick={(event) => {
                    configTriggerRef.current = event.currentTarget;
                    setSecret("");
                    setSchoolTargetActive(false);
                    setSetupTarget(null);
                    setEditing(kind);
                  }}
                >
                  <Pencil aria-hidden="true" />
                  修改配置
                </Button>
              </article>
            );
          })}
          <article className="configuration-card">
            <span className="configuration-icon">
              <AudioLines aria-hidden="true" />
            </span>
            <div>
              <h4>语音识别</h4>
              <span
                className={
                  status.asr_key_saved
                    ? "config-status configured"
                    : "config-status"
                }
              >
                {status.asr_provider === "sjtu"
                  ? "交大转录"
                  : status.asr_key_saved
                    ? "已配置"
                    : "未配置"}
              </span>
            </div>
            <Button
              variant="outline"
              size="sm"
              className="configuration-edit-button"
              disabled={Boolean(busy)}
              onClick={() => setASREditing(true)}
            >
              <Pencil aria-hidden="true" />
              修改配置
            </Button>
          </article>
        </div>
        <CanvasReadingSettings
          skipped={status.canvas_skipped_course_ids ?? []}
          busy={Boolean(busy)}
          onChange={(ids) => void update({ canvas_skipped_course_ids: ids })}
        />
      </section>

      <section
        className="settings-panel"
        aria-labelledby="archive-settings-title"
      >
        <div className="section-header">
          <div>
            <h3 id="archive-settings-title">归档偏好</h3>
          </div>
        </div>
        <div className="settings-list">
          <div className="settings-row settings-path-row">
            <div>
              <strong>资料归档目录</strong>
              <span title={status.archive_root}>{status.archive_root}</span>
            </div>
            <Button
              variant="outline"
              disabled={Boolean(busy)}
              onClick={() => void chooseFolder()}
            >
              {busy === "pick" ? "选择中…" : "选择目录"}
            </Button>
          </div>
          <ToggleRow
            label="自动下载本学期资料"
            description="Canvas 同步后下载最近 active 课程资料。"
            checked={status.auto_download_current_term}
            disabled={Boolean(busy) || Boolean(status.current_term_md_enabled)}
            onChange={(checked) =>
              void update({ auto_download_current_term: checked })
            }
          />
          <ToggleRow
            label="逐个拉取并生成知识稿"
            description="启用后关闭上方批量下载。每次处理一份资料，与录播共享 1 GiB 临时空间。低电量时暂停新下载。"
            checked={Boolean(status.current_term_md_enabled)}
            disabled={Boolean(busy)}
            onChange={(checked) =>
              void update({
                current_term_md_enabled: checked,
                ...(checked ? { auto_download_current_term: false } : {}),
              })
            }
          />
          <label className="settings-row">
            <strong>Canvas 资料范围</strong>
            <select
              value={status.material_scope ?? "current_term"}
              disabled={Boolean(busy)}
              onChange={(e) => void update({ material_scope: e.target.value })}
            >
              <option value="current_term">当前学期</option>
              {status.material_terms?.map((term) => (
                <option key={term.id} value={term.id}>
                  {term.name}
                </option>
              ))}
              <option value="all_unfinished">全部未转录资料</option>
            </select>
          </label>
          <label className="settings-row">
            <div>
              <strong>处理后保留的原件</strong>
              <span>
                适用于新拉取的资料和录播。录播范围和授权在语音识别设置中单独管理。
              </span>
              {(status.original_policy ?? "knowledge") === "knowledge" && (
                <span>
                  仅收录文字。图片及附件可随原件重新下载，无法提取文字时保留临时文件。
                </span>
              )}
              {status.original_policy === "cloud" && (
                <span>将原件上传到交大云盘，回读校验通过后删除临时副本。</span>
              )}
              {status.original_policy === "local" && (
                <span>
                  先归档 Canvas
                  资料及已登记的交大云盘课件，再尝试生成知识稿。补齐缺失原件会占用本地空间。
                </span>
              )}
            </div>
            <select
              value={status.original_policy ?? "knowledge"}
              disabled={Boolean(busy)}
              onChange={(e) => {
                const policy = e.target
                  .value as SettingsStatus["original_policy"];
                if (
                  policy !== "cloud" ||
                  window.confirm(
                    "将后续拉取的 Canvas 资料和已授权录播原件上传到交大云盘，回读校验后删除临时副本。确认启用？",
                  )
                )
                  void update({ original_policy: policy });
              }}
            >
              <option value="knowledge">仅留知识稿（推荐）</option>
              <option value="cloud">转存交大云盘</option>
              <option value="local">保留本地原件</option>
            </select>
          </label>
          <ToggleRow
            label="按类别整理"
            description="开启后按类别整理；关闭后保留 Canvas 文件夹层级和名称。"
            checked={status.organize_by_category}
            disabled={Boolean(busy)}
            onChange={(checked) =>
              void update({ organize_by_category: checked })
            }
          />
          <ToggleRow
            label="启用 AI 归档分类"
            description={
              status.ai_key_saved
                ? "使用已保存的 AI 配置辅助归档。"
                : "未配置时自动回退规则分类。"
            }
            checked={status.ai_enabled}
            disabled={Boolean(busy)}
            onChange={(checked) => void update({ ai_enabled: checked })}
          />
        </div>
        <div className="settings-actions">
          <Button
            disabled={Boolean(busy) || isOrganizing}
            aria-busy={isOrganizing || undefined}
            onClick={() => void organize()}
          >
            {isOrganizing
              ? "正在整理…"
              : status.organize_by_category
                ? "AI 归档分类/整理"
                : "按 Canvas 路径整理"}
          </Button>
          <span role={isOrganizing ? "status" : undefined}>
            {isOrganizing
              ? "正在整理资料并更新知识库… 请保持应用开启。"
              : status.organize_by_category
                ? "仅处理最近同步的 Canvas active 课程。"
                : "整理全部已下载课程，课程知识库同步更新；保留人工分类。"}
          </span>
        </div>
        <StorageManagement />
      </section>

      <section
        className="settings-panel"
        aria-labelledby="debug-feedback-title"
      >
        <div className="section-header">
          <div className="heading-with-info">
            <h3 id="debug-feedback-title">Debug 与反馈</h3>
            <InfoTooltip label="诊断包内容">
              导出脱敏后的运行、启动与同步诊断信息，保存 ZIP
              后可直接发给开发者；不包含账号凭据或学习内容。
            </InfoTooltip>
          </div>
          <Button
            variant="outline"
            disabled={Boolean(busy)}
            loading={busy === "debug-bundle"}
            loadingLabel="正在打包…"
            onClick={() => void exportDiagnostics()}
          >
            <PackageOpen aria-hidden="true" />
            打包运行日志
          </Button>
        </div>
      </section>

      <section
        className="settings-panel"
        aria-labelledby="update-settings-title"
      >
        <div className="section-header">
          <div>
            <h3 id="update-settings-title">应用更新</h3>
          </div>
          <Button
            variant="outline"
            disabled={Boolean(busy) || updateActive}
            loading={busy === "update-check"}
            onClick={() => void checkUpdate()}
          >
            {windowsManualUpdate
              ? updateReady
                ? "重新下载"
                : "下载到桌面"
              : "检查更新"}
          </Button>
        </div>
        <div className="settings-list">
          <div className="settings-row">
            <div>
              <strong>版本状态</strong>
              <span>
                {updateError
                  ? `未能确认最新版本：${updateError}`
                  : updateResult
                    ? `当前 ${updateResult.current_version} · 最新 ${updateResult.latest_version}`
                    : "尚未检查"}
              </span>
            </div>
            {(updateError || updateResult?.update_available) && (
              <Button variant="outline" onClick={() => void openReleasePage()}>
                <ArrowUpRight aria-hidden="true" />
                查看发布页
              </Button>
            )}
          </div>
        </div>
        <AppUpdateStatus
          initial={updateResult?.installation}
          onChange={handleUpdateInstallation}
          deliveryMode={updateResult?.delivery_mode}
        />
      </section>

      {asrEditing && (
        <ExtensionConfigDialog
          title="语音识别配置"
          className="speech-config-dialog"
          stableFrame
          onClose={() => {
            if (!busy) setASREditing(false);
          }}
        >
          <ASRSettingsPanel
            status={status}
            onChange={applyStatus}
            onBusyChange={handleASRBusy}
          />
        </ExtensionConfigDialog>
      )}
      {configuration}
    </V2SettingsSurface>
  );
}

function ConfigDialog({
  inline = false,
  guideStep,
  configurationVerified = false,
  configurationNotice,
  configurationError,
  onInteractionBusy,
  forceSchoolSource = false,
  kind,
  saved,
  busy,
  busyAction,
  aiBaseUrl,
  aiModel,
  secret,
  storageName,
  triggerRef,
  onAiBaseUrl,
  onAiModel,
  onSecret,
  onClose,
  onSave,
  onDelete,
  onTestAI,
  onSchoolConnected,
  onSchoolConfigured,
  onSchoolBusy,
  onSchoolModel,
}: {
  inline?: boolean;
  guideStep?: number;
  configurationVerified?: boolean;
  configurationNotice?: string;
  configurationError?: string;
  onInteractionBusy: (busy: boolean) => void;
  forceSchoolSource?: boolean;
  kind: ConfigKind;
  saved: boolean;
  busy: boolean;
  busyAction: "save" | "delete" | "test" | null;
  aiBaseUrl: string;
  aiModel: string;
  secret: string;
  storageName: string;
  triggerRef: RefObject<HTMLButtonElement | null>;
  onAiBaseUrl: (value: string) => void;
  onAiModel: (value: string) => void;
  onSecret: (value: string) => void;
  onClose: () => void;
  onSave: (event: FormEvent) => void;
  onDelete: () => void;
  onTestAI: () => void;
  onSchoolConnected: (status: SettingsStatus) => void;
  onSchoolConfigured: () => void;
  onSchoolBusy: (busy: boolean) => void;
  onSchoolModel: (model: string) => void;
}) {
  const dialogRef = useRef<HTMLElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const isPresent = useIsPresent();
  const reduceMotion = useReducedMotion();
  const meta = configMeta[kind];
  const [aiSource, setAiSource] = useState(() => {
    if (forceSchoolSource) return "school";
    const schoolBase =
      (aiBaseUrl.endsWith("/") ? aiBaseUrl.slice(0, -1) : aiBaseUrl) ===
      SCHOOL_MODEL_URL;
    if (!schoolBase) return "custom";
    if (!saved) return "school";
    return localStorage.getItem(AI_SOURCE_PREFERENCE) === "school"
      ? "school"
      : "custom";
  });
  const [manualKeyFocus, setManualKeyFocus] = useState(false);
  const [browserFailure, setBrowserFailure] = useState("");
  const [browserTarget, setBrowserTarget] = useState<{
    site: string;
    url?: string;
    title: string;
    preserveSession?: boolean;
  } | null>(null);
  const browserTargetRef = useRef(browserTarget);
  browserTargetRef.current = browserTarget;
  const openConfigurationBrowser = (site: string, url?: string) => {
    if (busy) throw new Error("正在保存配置，请等待完成后再打开官方页面。");
    setBrowserFailure("");
    if (site === "canvas") setCanvasConnection("");
    setBrowserTarget({
      site,
      url,
      title:
        site === "canvas"
          ? "Canvas 官方账户设置"
          : url === "https://claw.sjtu.edu.cn/guide/sjtu-api/"
            ? "学校模型官方说明"
            : "致远一号官方申请",
    });
  };
  const [canvasConnecting, setCanvasConnecting] = useState(false);
  const [canvasConnection, setCanvasConnection] = useState("");
  useEffect(() => {
    onInteractionBusy(Boolean(browserTarget) || canvasConnecting);
  }, [browserTarget, canvasConnecting, onInteractionBusy]);
  useEffect(() => () => onInteractionBusy(false), [onInteractionBusy]);
  const canvasRequest = useRef(0);
  const canvasPending = useRef(false);
  useEffect(
    () => () => {
      canvasRequest.current += 1;
    },
    [],
  );
  const openCanvasAccessSettings = () => {
    setBrowserTarget((current) =>
      current?.site === "canvas"
        ? {
            ...current,
            url: CANVAS_ACCOUNT_SETTINGS_URL,
            title: "Canvas 官方账户设置",
          }
        : current,
    );
    void invoke("campus_web_navigate", {
      site: "canvas",
      profile: "default",
      action: "url",
      url: CANVAS_ACCOUNT_SETTINGS_URL,
    }).catch(() => {
      browserTargetRef.current = null;
      setBrowserTarget(null);
      setCanvasConnection("账户设置暂时无法打开，请点击“定位访问许可证”重试。");
    });
  };
  const connectLocalCanvas = async () => {
    if (busy || canvasPending.current) return;
    const request = ++canvasRequest.current;
    canvasPending.current = true;
    setCanvasConnecting(true);
    setCanvasConnection("正在连接 Canvas 网页…");
    setBrowserTarget({
      site: "canvas",
      url: CANVAS_DASHBOARD_URL,
      title: "Canvas 课程",
      preserveSession: true,
    });
    try {
      const result = await connectCanvasWeb();
      if (request !== canvasRequest.current) return;
      if (
        result.status === "unsupported" ||
        result.supported === false ||
        result.presentation === "unavailable"
      ) {
        browserTargetRef.current = null;
        setBrowserTarget(null);
        setCanvasConnection(canvasConnectionMessages.unsupported);
        return;
      } else if (inline && result.status === "signed_in")
        openCanvasAccessSettings();
      setCanvasConnection(
        canvasConnectionMessages[result.status] ??
          "未确认 Canvas 连接状态，可手动登录。",
      );
    } catch (reason) {
      if (request === canvasRequest.current) {
        browserTargetRef.current = null;
        setBrowserTarget(null);
        setCanvasConnection(
          reason instanceof Error
            ? reason.message
            : "Canvas 暂时无法连接，可手动登录。",
        );
      }
    } finally {
      if (request === canvasRequest.current) {
        canvasPending.current = false;
        setCanvasConnecting(false);
      }
    }
  };
  const closeConfigurationBrowser = () => {
    if (canvasPending.current) {
      canvasRequest.current += 1;
      canvasPending.current = false;
      setCanvasConnecting(false);
      setCanvasConnection("已返回配置，可继续手动配置。");
    }
    browserTargetRef.current = null;
    setBrowserTarget(null);
  };
  const schoolMode = kind === "ai" && aiSource === "school";
  const reusingCanvas = inline && kind === "canvas" && saved && !secret.trim();
  const canSave =
    kind === "ai"
      ? !inline ||
        Boolean(aiBaseUrl.trim() && aiModel.trim() && (saved || secret.trim()))
      : Boolean(secret.trim()) || (inline && saved);
  useEffect(() => {
    if (!manualKeyFocus || schoolMode || !isPresent) return;
    dialogRef.current
      ?.querySelector<HTMLInputElement>('input[autocomplete="new-password"]')
      ?.focus();
    setManualKeyFocus(false);
  }, [manualKeyFocus, schoolMode, isPresent]);
  const browserWasOpen = useRef(false);
  useEffect(() => {
    const returning = browserWasOpen.current && !browserTarget;
    browserWasOpen.current = Boolean(browserTarget);
    if (!returning || !inline || schoolMode || !isPresent) return;
    const input = dialogRef.current?.querySelector<HTMLInputElement>(
      'input[autocomplete="new-password"]:not(:disabled)',
    );
    if (!input || input.closest('[aria-hidden="true"]')) return;
    input.focus({ preventScroll: true });
    input.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [browserTarget, inline, schoolMode, isPresent]);

  useModalFocus(dialogRef, onClose, {
    initialFocusRef: closeButtonRef,
    triggerRef,
    dismissible: !busy,
    active: isPresent && !inline && !browserTarget,
  });

  const content = (
    <>
      {!inline && (
        <motion.div
          aria-hidden="true"
          style={{
            position: "absolute",
            inset: 0,
            background: "var(--surface-mask-soft)",
            pointerEvents: isPresent ? "auto" : "none",
          }}
          initial={reduceMotion ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{
            type: "tween",
            duration: reduceMotion
              ? 0
              : isPresent
                ? motionDuration.control
                : motionDuration.fast,
          }}
          onMouseDown={(event) => {
            if (!busy && event.button === 0) onClose();
          }}
        />
      )}
      <motion.section
        ref={dialogRef}
        className="config-dialog"
        style={{
          position: "relative",
          ...(inline
            ? { width: "100%", maxWidth: "none", maxHeight: "none", margin: 0 }
            : {}),
          ...(inline && browserTarget ? { display: "none" } : {}),
        }}
        role={inline ? "region" : "dialog"}
        aria-modal={inline ? undefined : true}
        aria-labelledby="config-dialog-title"
        aria-hidden={isPresent && !browserTarget ? undefined : true}
        data-motion-surface={inline ? undefined : "modal"}
        tabIndex={-1}
        initial={inline || reduceMotion ? false : { opacity: 0.55 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{
          type: "tween",
          duration: reduceMotion
            ? 0
            : isPresent
              ? motionDuration.overlayEnter
              : motionDuration.fast,
          ease: motionEase.out,
        }}
      >
        <header hidden={inline}>
          <div className="heading-with-info">
            <h3 id="config-dialog-title">{meta.title} 配置</h3>
          </div>
          {!inline && (
            <Button
              ref={closeButtonRef}
              variant="ghost"
              size="icon"
              aria-label="关闭配置窗口"
              disabled={busy}
              onClick={onClose}
            >
              <X aria-hidden="true" />
            </Button>
          )}
        </header>
        <div id="ai-config-panel-chat">
          {browserFailure && <p role="alert">{browserFailure}</p>}
          {kind === "ai" && (
            <Tabs
              value={aiSource}
              onValueChange={(value) => {
                setAiSource(value);
                onSecret("");
              }}
            >
              <TabsList
                className="ai-source-switch"
                aria-label="AI 连接方式"
                data-source={aiSource}
              >
                <span className="ai-source-indicator" aria-hidden="true" />
                <TabsTrigger
                  value="school"
                  id="school-source-choice"
                  aria-controls="ai-config-source-panel"
                  disabled={busy}
                >
                  致远一号
                </TabsTrigger>
                <TabsTrigger
                  value="custom"
                  id="custom-source-choice"
                  aria-controls="ai-config-source-panel"
                  disabled={busy}
                >
                  自定义 API
                </TabsTrigger>
              </TabsList>
            </Tabs>
          )}
          <form
            onSubmit={schoolMode ? (event) => event.preventDefault() : onSave}
            id={kind === "ai" ? "ai-config-source-panel" : undefined}
            role={kind === "ai" ? "tabpanel" : undefined}
            aria-labelledby={
              kind === "ai" ? `${aiSource}-source-choice` : undefined
            }
          >
            {kind === "canvas" && (
              <>
                <div className="canvas-connection-actions">
                  <Button
                    type="button"
                    disabled={busy || canvasConnecting}
                    onClick={() => void connectLocalCanvas()}
                  >
                    {canvasConnecting ? "连接中…" : "使用本机登录"}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busy || canvasConnecting}
                    onClick={() =>
                      openConfigurationBrowser(
                        "canvas",
                        CANVAS_ACCOUNT_SETTINGS_URL,
                      )
                    }
                  >
                    打开账户设置
                  </Button>
                </div>
                {canvasConnection && <p role="status">{canvasConnection}</p>}
                {inline ? (
                  <GuidedConfigurationHelp kind="canvas" />
                ) : (
                  <details className="canvas-token-guide">
                    <summary>令牌说明</summary>
                    <p>仅支持个人令牌；多人接入需学校 OAuth 授权。</p>
                    <ol>
                      <li>
                        在账户设置的“允许融入使用的外部软件”（Approved
                        Integrations）中，点击“创建新访问许可证”，在“生成访问许可证”对话框中生成本人令牌。
                      </li>
                      <li>令牌仅显示一次，请自行保存。</li>
                      <li>返回此处粘贴并保存。</li>
                    </ol>
                  </details>
                )}
              </>
            )}
            {!schoolMode && (
              <div className="credential-note">
                <ShieldCheck aria-hidden="true" />
                <span>
                  {inline ? (
                    "保存在本机，已保存内容不回显。"
                  ) : (
                    <>敏感信息只保存在 {storageName}。已保存的内容不会回显。</>
                  )}
                </span>
              </div>
            )}
            {schoolMode && (
              <SchoolModelAPI
                guided={inline}
                verified={configurationVerified}
                onConfigured={onSchoolConfigured}
                onOpenBrowser={openConfigurationBrowser}
                onChange={onSchoolConnected}
                onBusyChange={onSchoolBusy}
                onManualKey={() => {
                  setAiSource("custom");
                  onAiBaseUrl(SCHOOL_MODEL_URL);
                  onAiModel("deepseek-chat");
                  onSecret("");
                  setManualKeyFocus(true);
                }}
              />
            )}
            {schoolMode &&
              saved &&
              aiBaseUrl.replace(/\/$/, "") === SCHOOL_MODEL_URL && (
                <label>
                  <span>默认模型</span>
                  <select
                    value={aiModel}
                    disabled={busy}
                    onChange={(event) => onSchoolModel(event.target.value)}
                  >
                    {AI_MODELS.map((model) => (
                      <option key={model} value={model}>
                        {model}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            {kind === "ai" && !schoolMode && (
              <>
                <label>
                  <span>Base URL</span>
                  <input
                    value={aiBaseUrl}
                    onChange={(event) => onAiBaseUrl(event.target.value)}
                    inputMode="url"
                    placeholder="https://models.sjtu.edu.cn/api/v1"
                    spellCheck={false}
                    autoCapitalize="off"
                    autoComplete="off"
                  />
                </label>
                <label>
                  <span>默认模型</span>
                  <select
                    value={aiModel}
                    onChange={(event) => onAiModel(event.target.value)}
                  >
                    {AI_MODELS.map((model) => (
                      <option key={model} value={model}>
                        {model}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}
            {inline && kind === "ai" && !schoolMode && (
              <GuidedConfigurationHelp
                kind="ai"
                onOpenBrowser={openConfigurationBrowser}
              />
            )}
            {!schoolMode && (
              <SecretInput
                key={kind}
                label={meta.secretLabel}
                hint={`${meta.secretLabel}${
                  saved
                    ? kind === "ai"
                      ? "（留空则保持不变）"
                      : "（已保存，留空可直接验证）"
                    : ""
                }`}
                value={secret}
                onChange={onSecret}
                placeholder={meta.placeholder}
                autoComplete="new-password"
                required={kind !== "ai" && !saved}
                active={!busy && isPresent}
              />
            )}
            {inline && configurationError && (
              <p role="alert">{configurationError}</p>
            )}
            {inline && configurationNotice && (
              <p role="status">{configurationNotice}</p>
            )}
            {(!inline || !schoolMode) && (
              <footer className="config-dialog-footer">
                {saved && !schoolMode && !inline && (
                  <Button
                    type="button"
                    variant="ghost"
                    className="aura-tone-danger"
                    disabled={busy}
                    onClick={onDelete}
                  >
                    {busyAction === "delete" ? "删除中…" : "删除凭据"}
                  </Button>
                )}
                {kind === "ai" && saved && !schoolMode && !inline && (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busy}
                    onClick={onTestAI}
                  >
                    {busyAction === "test" ? "测试中…" : "测试连接"}
                  </Button>
                )}
                {!inline && (
                  <>
                    <span />
                    <Button
                      type="button"
                      variant="ghost"
                      disabled={busy}
                      onClick={onClose}
                    >
                      {schoolMode ? "完成" : "取消"}
                    </Button>
                  </>
                )}
                {!schoolMode && (
                  <Button
                    type="submit"
                    disabled={busy || canvasConnecting || !canSave}
                  >
                    {busyAction === "save"
                      ? "保存中…"
                      : reusingCanvas
                        ? "使用已保存配置并验证"
                        : "保存配置"}
                  </Button>
                )}
              </footer>
            )}
          </form>
        </div>
      </motion.section>
      {browserTarget && (
        <CampusBrowserScreen
          inline={inline}
          fitContent={inline}
          site={browserTarget.site}
          url={browserTarget.url}
          preserveSession={browserTarget.preserveSession}
          onUnavailable={(message) => {
            closeConfigurationBrowser();
            if (kind === "canvas") setCanvasConnection(message);
            else setBrowserFailure(message);
          }}
          onSessionStatus={
            browserTarget.preserveSession
              ? (status) => {
                  if (browserTargetRef.current !== browserTarget) return;
                  const connection = status.canvas_connection;
                  if (!connection) return;
                  if (
                    canvasPending.current &&
                    connection.status === "needs_login"
                  )
                    return;
                  if (
                    inline &&
                    connection.status === "signed_in" &&
                    browserTarget.url === CANVAS_DASHBOARD_URL
                  )
                    openCanvasAccessSettings();
                  setCanvasConnection(
                    canvasConnectionMessages[connection.status] ??
                      "未确认 Canvas 连接状态，可手动登录。",
                  );
                }
              : undefined
          }
          headerContent={
            inline || (browserTarget.preserveSession && canvasConnection) ? (
              <>
                {inline && (kind === "canvas" || kind === "ai") && (
                  <GuidedConfigurationBrowserHelp
                    kind={kind}
                    url={browserTarget.url}
                    preserveSession={browserTarget.preserveSession}
                    signedIn={
                      canvasConnection === canvasConnectionMessages.signed_in
                    }
                    onOpenSettings={
                      kind === "canvas" ? openCanvasAccessSettings : undefined
                    }
                  />
                )}
                {browserTarget.preserveSession && canvasConnection && (
                  <p role="status">{canvasConnection}</p>
                )}
              </>
            ) : undefined
          }
          title={`${inline ? `${guideStep ?? (kind === "canvas" ? 2 : 3)}/4 · ` : ""}${browserTarget.title}`}
          backLabel="返回配置"
          onClose={closeConfigurationBrowser}
        />
      )}
    </>
  );
  if (inline) return content;
  return createPortal(
    <div
      className="config-dialog-layer"
      data-stable-frame={kind === "ai" || undefined}
      style={{ background: "transparent" }}
      data-modal-layer
      data-motion-layer="modal"
      role="presentation"
      aria-hidden={isPresent ? undefined : true}
      onMouseDown={(event) => {
        if (!busy && event.button === 0 && event.target === event.currentTarget)
          onClose();
      }}
    >
      {content}
    </div>,
    document.body,
  );
}

function ToggleRow({
  label,
  description,
  checked,
  disabled,
  onChange,
}: {
  label: string;
  description: string;
  checked: boolean;
  disabled: boolean;
  onChange: (checked: boolean) => void;
}) {
  const id = useId();
  return (
    <div className="settings-row settings-toggle-row">
      <div className="heading-with-info">
        <label htmlFor={id}>
          <strong>{label}</strong>
        </label>
        <InfoTooltip label={`${label}说明`}>{description}</InfoTooltip>
      </div>
      <input
        id={id}
        type="checkbox"
        role="switch"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
      />
    </div>
  );
}
