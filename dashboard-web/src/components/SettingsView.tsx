import {
  AudioLines,
  BookOpen,
  Bot,
  Cloud,
  Database,
  ExternalLink,
  KeyRound,
  Mail,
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
import { CanvasReadingSettings } from "@/components/CanvasReadingSettings";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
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
import { Button } from "@/components/ui/Button";
import { InfoTooltip } from "@/components/ui/InfoTooltip";
import { SecretInput } from "@/components/ui/SecretInput";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import {
  authorizeUnifiedKeychain,
  checkForUpdates,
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
import type { SettingsStatus, ThemeMode, UpdateCheckResult } from "@/lib/types";
import { useModalFocus } from "@/lib/useModalFocus";
import { V2SettingsSurface } from "@/v2/Settings";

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
const OFFICIAL_RELEASE_URL =
  "https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest";
type ConfigKind = "canvas" | "mail" | "cloud" | "ai";

const themeOptions = [
  {
    mode: "system",
    label: "跟随系统",
    description: "自动匹配系统外观",
  },
  { mode: "light", label: "浅色", description: "始终使用浅色外观" },
  { mode: "dark", label: "深色", description: "始终使用深色外观" },
  {
    mode: "aime",
    label: "Aime 风格",
    description: "绿色点缀与简洁面板",
  },
] as const;

const configMeta = {
  canvas: {
    title: "Canvas",
    secretLabel: "Canvas Access Token",
    placeholder: "粘贴 Canvas Access Token",
    icon: Database,
  },
  mail: {
    title: "交大邮箱",
    secretLabel: "邮箱密码",
    placeholder: "输入邮箱密码",
    icon: Mail,
  },
  cloud: {
    title: "交大云盘",
    secretLabel: "UserToken",
    placeholder: "粘贴交大云盘 UserToken",
    icon: Cloud,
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
}: {
  onArchiveChanged?: () => void;
  onThemeModeChange?: (mode: ThemeMode) => void;
}) {
  const [status, setStatus] = useState<SettingsStatus | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [editing, setEditing] = useState<ConfigKind | null>(null);
  const [asrEditing, setASREditing] = useState(false);
  const [mailAccount, setMailAccount] = useState("");
  const [aiBaseUrl, setAiBaseUrl] = useState("");
  const [aiModel, setAiModel] = useState("");
  const [secret, setSecret] = useState("");
  const [updateError, setUpdateError] = useState("");
  const [updateResult, setUpdateResult] = useState<UpdateCheckResult | null>(
    null,
  );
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
      setMailAccount(next.mail_account);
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
    if (!editing) return;
    startBusy(`save-${editing}`);
    // 非敏感字段已写入但随后凭据保存失败时，仍需同步界面状态，避免显示旧值。
    let partial: SettingsStatus | null = null;
    try {
      let next = status as SettingsStatus;
      if (editing === "mail") {
        next = await updateSettings({ mail_account: mailAccount.trim() });
        partial = next;
        if (secret.trim()) {
          next = await saveCredential("mail", secret, mailAccount.trim());
        }
      } else if (editing === "ai") {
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
      setEditing(null);
      showToast({
        id: "settings-credential",
        kind: "success",
        message: `${configMeta[editing].title} 配置已保存。敏感信息仅存入 ${next.credential_storage_name}。`,
      });
    } catch (reason) {
      if (partial) applyStatus(partial);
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
      applyStatus(
        await deleteCredential(
          editing,
          editing === "mail"
            ? (status?.mail_account ?? mailAccount).trim()
            : "",
        ),
      );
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
    startBusy("update-check");
    setUpdateError("");
    setUpdateResult(null);
    try {
      const result = await checkForUpdates();
      setUpdateResult(result);
      showToast({
        id: "update-check",
        kind: result.update_available ? "info" : "success",
        message: result.update_available
          ? result.automatic_install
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
    startBusy("organize");
    try {
      const result = await organizeArchive();
      showToast({
        id: "settings-organize",
        kind:
          result.failed > 0 || result.knowledge_issues?.length
            ? "info"
            : "success",
        message: `整理完成：移动 ${result.moved}，无需移动 ${result.unchanged}，失败 ${result.failed}；知识稿路径更新 ${result.knowledge_migrated ?? 0}。${result.knowledge_issues?.length ? " 部分知识稿需核对：" + result.knowledge_issues.slice(0, 3).join("；") : ""}`,
      });
      onArchiveChanged?.();
    } catch (reason) {
      showToast({
        id: "settings-organize",
        kind: "error",
        message: reason instanceof Error ? reason.message : "整理失败",
      });
    } finally {
      setBusy("");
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
    mail: status.mail_password_saved,
    cloud: status.cloud_token_saved,
    ai: status.ai_key_saved,
  };
  const isFirstConfig = !Object.values(savedByKind).some(Boolean);

  return (
    <V2SettingsSurface>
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
            <ExternalLink aria-hidden="true" />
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
                    {savedByKind[kind] ? "已配置" : "未配置"}
                  </span>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  className="configuration-edit-button"
                  // 弹窗在 busy 时不可关闭；长任务（如 AI 归档整理）进行中打开会把用户困在弹窗里。
                  disabled={Boolean(busy)}
                  onClick={(event) => {
                    configTriggerRef.current = event.currentTarget;
                    setSecret("");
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
            disabled={Boolean(busy)}
            onChange={(checked) =>
              void update({ auto_download_current_term: checked })
            }
          />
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
          <Button disabled={Boolean(busy)} onClick={() => void organize()}>
            {busy === "organize"
              ? "正在整理…"
              : status.organize_by_category
                ? "AI 归档分类/整理"
                : "按 Canvas 路径整理"}
          </Button>
          <span>
            {status.organize_by_category
              ? "仅处理最近同步的 Canvas active 课程。"
              : "整理全部已下载课程，课程知识库同步更新；保留人工分类。"}
          </span>
        </div>
      </section>

      <section
        className="settings-panel"
        aria-labelledby="debug-feedback-title"
      >
        <div className="section-header">
          <div className="heading-with-info">
            <h3 id="debug-feedback-title">Debug 与反馈</h3>
            <InfoTooltip label="诊断包内容">
              导出脱敏后的运行与同步诊断信息，不包含账号凭据或学习内容。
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
            disabled={Boolean(busy)}
            loading={busy === "update-check"}
            onClick={() => void checkUpdate()}
          >
            检查更新
          </Button>
        </div>
        <div className="settings-list">
          <div className="settings-row">
            <div>
              <strong>版本状态</strong>
              <span>
                {updateResult
                  ? `当前 ${updateResult.current_version} · 最新 ${updateResult.latest_version}`
                  : updateError
                    ? `未能确认最新版本：${updateError}`
                    : "尚未检查"}
              </span>
            </div>
            {(updateError || updateResult?.update_available) && (
              <Button variant="outline" onClick={() => void openReleasePage()}>
                <ExternalLink aria-hidden="true" />
                查看发布页
              </Button>
            )}
          </div>
        </div>
        <AppUpdateStatus initial={updateResult?.installation} />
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
      <AnimatePresence initial={false}>
        {editing && (
          <ConfigDialog
            kind={editing}
            saved={
              editing === "ai" ? status.ai_key_saved : savedByKind[editing]
            }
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
            mailAccount={mailAccount}
            aiBaseUrl={aiBaseUrl}
            aiModel={aiModel}
            secret={secret}
            storageName={status.credential_storage_name}
            triggerRef={configTriggerRef}
            onMailAccount={setMailAccount}
            onAiBaseUrl={setAiBaseUrl}
            onAiModel={setAiModel}
            onSecret={setSecret}
            onClose={() => {
              if (busy) return;
              setMailAccount(status.mail_account);
              setAiBaseUrl(status.ai_base_url);
              setAiModel(status.ai_model);
              // 关闭即清掉内存中未提交的明文凭据，避免残留在组件 state。
              setSecret("");
              setEditing(null);
            }}
            onSave={saveConfig}
            onDelete={() => void removeCredential()}
            onTestAI={() => void testAI()}
            onSchoolConnected={applyStatus}
            onSchoolBusy={handleSchoolBusy}
            onSchoolModel={(model) => void update({ ai_model: model })}
            onCloudConnected={() =>
              void getSettings()
                .then(applyStatus)
                .catch(() => setError("云盘凭据已保存，但状态暂时无法刷新。"))
            }
          />
        )}
      </AnimatePresence>
    </V2SettingsSurface>
  );
}

function ConfigDialog({
  kind,
  saved,
  busy,
  busyAction,
  mailAccount,
  aiBaseUrl,
  aiModel,
  secret,
  storageName,
  triggerRef,
  onMailAccount,
  onAiBaseUrl,
  onAiModel,
  onSecret,
  onClose,
  onSave,
  onDelete,
  onTestAI,
  onCloudConnected,
  onSchoolConnected,
  onSchoolBusy,
  onSchoolModel,
}: {
  kind: ConfigKind;
  saved: boolean;
  busy: boolean;
  busyAction: "save" | "delete" | "test" | null;
  mailAccount: string;
  aiBaseUrl: string;
  aiModel: string;
  secret: string;
  storageName: string;
  triggerRef: RefObject<HTMLButtonElement | null>;
  onMailAccount: (value: string) => void;
  onAiBaseUrl: (value: string) => void;
  onAiModel: (value: string) => void;
  onSecret: (value: string) => void;
  onClose: () => void;
  onSave: (event: FormEvent) => void;
  onDelete: () => void;
  onTestAI: () => void;
  onCloudConnected?: () => void;
  onSchoolConnected: (status: SettingsStatus) => void;
  onSchoolBusy: (busy: boolean) => void;
  onSchoolModel: (model: string) => void;
}) {
  const dialogRef = useRef<HTMLElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const isPresent = useIsPresent();
  const reduceMotion = useReducedMotion();
  const meta = configMeta[kind];
  const [aiSource, setAiSource] = useState(() =>
    localStorage.getItem(AI_SOURCE_PREFERENCE) === "school"
      ? "school"
      : "custom",
  );
  const schoolMode = kind === "ai" && aiSource === "school";
  const [webLogin, setWebLogin] = useState("");
  const [webLoginActive, setWebLoginActive] = useState(false);
  useEffect(() => {
    if (kind !== "cloud" || !webLoginActive) return;
    let alive = true;
    const timer = window.setInterval(() => {
      void invoke<{ cloud_connection?: { status: string } }>(
        "campus_web_status",
      )
        .then((row) => {
          if (!alive) return;
          if (row.cloud_connection?.status === "connected") {
            setWebLogin("已自动连接，无需复制 UserToken。");
            setWebLoginActive(false);
            onCloudConnected?.();
          } else if (row.cloud_connection?.status === "failed") {
            setWebLogin("自动验证未完成，将稍后重试；可继续使用手动配置。");
          }
        })
        .catch(() => {
          if (alive) setWebLogin("暂时无法读取自动连接状态。");
        });
    }, 1500);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [kind, webLoginActive, onCloudConnected]);
  const canSave =
    (kind === "mail" ? Boolean(mailAccount.trim()) : true) &&
    (kind === "ai" || kind === "mail" ? true : Boolean(secret.trim()));

  useModalFocus(dialogRef, onClose, {
    initialFocusRef: closeButtonRef,
    triggerRef,
    dismissible: !busy,
    active: isPresent,
  });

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
        // 仅主键（通常是左键）点空白处关闭，避免右键/中键按下即丢草稿。
        if (
          !busy &&
          event.button === 0 &&
          event.target === event.currentTarget
        ) {
          onClose();
        }
      }}
    >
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
      <motion.section
        ref={dialogRef}
        className="config-dialog"
        style={{ position: "relative" }}
        role="dialog"
        aria-modal="true"
        aria-labelledby="config-dialog-title"
        aria-hidden={isPresent ? undefined : true}
        data-motion-surface="modal"
        tabIndex={-1}
        initial={reduceMotion ? false : { opacity: 0.55 }}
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
        <header>
          <div className="heading-with-info">
            <h3 id="config-dialog-title">{meta.title} 配置</h3>
          </div>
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
        </header>
        <div id="ai-config-panel-chat">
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
            {!schoolMode && (
              <div className="credential-note">
                <ShieldCheck aria-hidden="true" />
                <span>
                  敏感信息只保存在 {storageName}。已保存的内容不会回显。
                </span>
              </div>
            )}
            {schoolMode && (
              <SchoolModelAPI
                onChange={onSchoolConnected}
                onBusyChange={onSchoolBusy}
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
            {kind === "mail" && (
              <label>
                <span>邮箱账号</span>
                <input
                  aria-label="邮箱账号"
                  type="text"
                  value={mailAccount}
                  onChange={(event) => onMailAccount(event.target.value)}
                  placeholder="name@sjtu.edu.cn"
                  inputMode="email"
                  autoCapitalize="off"
                  autoCorrect="off"
                  spellCheck={false}
                  autoComplete="username"
                  required
                />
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
            {kind === "cloud" && (
              <div className="credential-note">
                <Button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    void invoke("campus_web_open", {
                      site: "drive",
                      profile: "default",
                    })
                      .then(() => {
                        setWebLogin("请在官方网页完成登录，登录后自动连接。");
                        setWebLoginActive(true);
                      })
                      .catch((reason) =>
                        setWebLogin(
                          reason instanceof Error
                            ? reason.message
                            : "网页登录入口未打开。",
                        ),
                      );
                  }}
                >
                  网页登录并自动连接
                </Button>
                {webLogin && <span role="status">{webLogin}</span>}
              </div>
            )}
            {!schoolMode && (
              <SecretInput
                key={kind}
                label={meta.secretLabel}
                hint={`${meta.secretLabel}${
                  saved
                    ? kind === "mail" || kind === "ai"
                      ? "（留空则保持不变）"
                      : "（已保存；如需更换请输入新的凭据）"
                    : ""
                }`}
                value={secret}
                onChange={onSecret}
                placeholder={meta.placeholder}
                autoComplete={
                  kind === "mail" && saved ? "current-password" : "new-password"
                }
                required={kind !== "mail" && kind !== "ai" && !saved}
                active={!busy && isPresent}
              />
            )}
            <footer>
              {saved && !schoolMode && (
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
              {kind === "ai" && saved && !schoolMode && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={onTestAI}
                >
                  {busyAction === "test" ? "测试中…" : "测试连接"}
                </Button>
              )}
              <span />
              <Button
                type="button"
                variant="ghost"
                disabled={busy}
                onClick={onClose}
              >
                {schoolMode ? "完成" : "取消"}
              </Button>
              {!schoolMode && (
                <Button type="submit" disabled={busy || !canSave}>
                  {busyAction === "save" ? "保存中…" : "保存配置"}
                </Button>
              )}
            </footer>
          </form>
        </div>
      </motion.section>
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
