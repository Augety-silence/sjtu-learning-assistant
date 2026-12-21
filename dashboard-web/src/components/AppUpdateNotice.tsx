import { ArrowUp, Download, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { AIFloatingMenu } from "@/components/AIFloatingMenu";
import { AppUpdateStatus } from "@/components/AppUpdateStatus";
import { Button } from "@/components/ui/Button";
import { checkForUpdates, openExternal } from "@/lib/api";
import type { AppInstallationStatus } from "@/lib/types";
import type { AppUpdateDiscovery } from "@/lib/useAppUpdateDiscovery";
import "./AppUpdateNotice.css";

const running = new Set([
  "downloading",
  "verifying",
  "preparing",
  "waiting",
  "installing",
]);

export function AppUpdateNotice({
  discovery,
}: {
  discovery: AppUpdateDiscovery;
}) {
  const [open, setOpen] = useState(false);
  const [starting, setStarting] = useState(false);
  const [installation, setInstallation] = useState<AppInstallationStatus>();
  const [observedInstallation, setObservedInstallation] =
    useState<AppInstallationStatus>();
  const [actionError, setActionError] = useState("");
  const anchor = useRef<HTMLButtonElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const mounted = useRef(false);
  const pending = useRef(false);
  const result = discovery.result;
  const installationChanged = useCallback((next: AppInstallationStatus) => {
    setObservedInstallation(next);
  }, []);
  const currentInstallation =
    observedInstallation ?? installation ?? result?.installation;
  const active = running.has(currentInstallation?.phase ?? "idle");
  const ready = currentInstallation?.phase === "ready_to_install";
  const windowsManual =
    (currentInstallation?.delivery_mode ?? result?.delivery_mode) ===
    "windows_manual";
  const downloadable = windowsManual && (result?.download_available || ready);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    if (open) closeButton.current?.focus({ preventScroll: true });
  }, [open]);
  useEffect(() => {
    if (!result?.update_available && !active && !ready) setOpen(false);
  }, [result?.update_available, active, ready]);
  const close = () => {
    setOpen(false);
    anchor.current?.focus({ preventScroll: true });
  };
  const update = async () => {
    if (pending.current || active) return;
    pending.current = true;
    setStarting(true);
    setActionError("");
    try {
      const next = await checkForUpdates();
      if (!mounted.current) return;
      setInstallation(next.installation);
      setObservedInstallation(next.installation);
      if (!next.update_available) void discovery.refresh();
      else if (!next.installation)
        setActionError(
          windowsManual
            ? "下载未能开始，请重试或从官方发布页下载安装包。"
            : "此环境暂时无法自动安装，请从设置中的官方发布页下载新版。",
        );
    } catch (reason) {
      if (mounted.current)
        setActionError(
          reason instanceof Error ? reason.message : "更新未能开始，请重试。",
        );
    } finally {
      pending.current = false;
      if (mounted.current) setStarting(false);
    }
  };
  const observer = (
    <AppUpdateStatus
      hidden
      initial={installation ?? result?.installation}
      onChange={installationChanged}
      deliveryMode={result?.delivery_mode}
    />
  );
  if (!result?.update_available && !active && !ready) return observer;
  const notes =
    typeof result?.release?.notes === "string"
      ? result.release.notes.slice(0, 8000)
      : "";
  return (
    <>
      <Button
        ref={anchor}
        type="button"
        variant="outline"
        className="app-update-badge"
        aria-label={
          active
            ? "查看更新进度"
            : ready
              ? "安装包已下载，查看安装说明"
              : `发现新版本 ${result?.latest_version}，查看更新`
        }
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {active ? (
          <Download size={16} aria-hidden="true" />
        ) : (
          <ArrowUp size={16} aria-hidden="true" />
        )}
        <span>{active ? "更新中" : ready ? "待安装" : "有更新"}</span>
      </Button>
      {!open && observer}
      {open && (
        <AIFloatingMenu
          anchorRef={anchor}
          onClose={close}
          width={360}
          className="app-update-menu"
        >
          <section
            role="dialog"
            aria-labelledby="app-update-title"
            className="app-update-card"
          >
            <header>
              <div>
                <h2 id="app-update-title">
                  更新至{" "}
                  {currentInstallation?.version ?? result?.latest_version}
                </h2>
                <p>当前版本 {result?.current_version}</p>
              </div>
              <Button
                ref={closeButton}
                type="button"
                variant="ghost"
                size="icon"
                aria-label="关闭更新提示"
                onClick={close}
              >
                <X size={16} />
              </Button>
            </header>
            <p className="app-update-notes">
              {notes || "新版已可用，查看版本后可选择更新。"}
            </p>
            {discovery.error && (
              <p className="app-update-error" role="status">
                {discovery.error} 已保留上次发现的版本。
              </p>
            )}
            {actionError && (
              <p className="app-update-error" role="alert">
                {actionError}
              </p>
            )}
            <AppUpdateStatus
              initial={installation ?? result?.installation}
              onChange={installationChanged}
              deliveryMode={result?.delivery_mode}
            />
            <footer>
              <Button
                type="button"
                variant="ghost"
                disabled={discovery.checking || starting || Boolean(active)}
                onClick={() => void discovery.refresh()}
              >
                {discovery.checking ? "检查中…" : "重新检查"}
              </Button>
              {downloadable || result?.automatic_install ? (
                <Button
                  type="button"
                  disabled={starting || Boolean(active)}
                  loading={starting}
                  onClick={() => void update()}
                >
                  {downloadable
                    ? ready
                      ? "重新下载"
                      : "下载到桌面"
                    : "更新并重启"}
                </Button>
              ) : (
                <Button
                  type="button"
                  onClick={() => {
                    void openExternal(
                      "https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest",
                    ).catch(() => {
                      if (mounted.current)
                        setActionError("发布页暂时无法打开，请稍后重试。");
                    });
                  }}
                >
                  查看发布页
                </Button>
              )}
            </footer>
          </section>
        </AIFloatingMenu>
      )}
    </>
  );
}
