import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { invoke } from "@/lib/api";
import type { AppInstallationStatus } from "@/lib/types";
import { uiClock } from "@/lib/uiClock";

const active = new Set([
  "downloading",
  "verifying",
  "preparing",
  "waiting",
  "installing",
]);
export function AppUpdateStatus({
  initial,
  onChange,
  hidden = false,
  deliveryMode,
}: {
  initial?: AppInstallationStatus;
  onChange?: (state: AppInstallationStatus) => void;
  hidden?: boolean;
  deliveryMode?: AppInstallationStatus["delivery_mode"];
}) {
  const [state, setState] = useState(initial);
  const [error, setError] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [revealing, setRevealing] = useState(false);
  const revealPending = useRef(false);
  const [pollRevision, setPollRevision] = useState(0);
  const pollGeneration = useRef(0);
  const cancellation = useRef<AppInstallationStatus | null>(null);
  const cancellationPending = useRef(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    cancellation.current = null;
    if (initial) setState(initial);
  }, [initial]);
  useEffect(() => {
    if (state) onChange?.(state);
  }, [state, onChange]);
  useEffect(() => {
    const epoch = ++pollGeneration.current;
    if (cancellation.current && !active.has(cancellation.current.phase)) return;
    let disposed = false;
    let observedPhase = cancellation.current?.phase ?? initial?.phase;
    let timer: ReturnType<typeof uiClock.setTimeout>;
    const poll = async () => {
      try {
        const next = await invoke<AppInstallationStatus>("update_status", {});
        if (disposed || epoch !== pollGeneration.current) return;
        observedPhase = next.phase;
        setState(next);
        if (active.has(next.phase))
          timer = uiClock.setTimeout(() => void poll(), 1000);
      } catch {
        if (
          !disposed &&
          epoch === pollGeneration.current &&
          active.has(observedPhase ?? "")
        )
          timer = uiClock.setTimeout(() => void poll(), 1000);
      }
    };
    void poll();
    return () => {
      disposed = true;
      if (epoch === pollGeneration.current) pollGeneration.current += 1;
      uiClock.clearTimeout(timer);
    };
  }, [initial, pollRevision]);
  const cancel = async () => {
    if (cancellationPending.current) return;
    cancellationPending.current = true;
    const epoch = pollGeneration.current;
    setCancelling(true);
    setError("");
    try {
      const next = await invoke<AppInstallationStatus>("update_cancel", {});
      if (epoch !== pollGeneration.current) return;
      // 取消回执生效后废弃之前的轮询，仍在取消中的任务从新状态继续观察。
      pollGeneration.current += 1;
      cancellation.current = next;
      setState(next);
      setPollRevision((value) => value + 1);
    } catch (reason) {
      if (epoch === pollGeneration.current)
        setError(reason instanceof Error ? reason.message : "取消更新失败");
    } finally {
      cancellationPending.current = false;
      if (mounted.current) setCancelling(false);
    }
  };
  const reveal = async () => {
    if (revealPending.current) return;
    revealPending.current = true;
    setRevealing(true);
    setError("");
    try {
      await invoke("update_reveal", {});
    } catch (reason) {
      if (mounted.current)
        setError(
          reason instanceof Error ? reason.message : "安装包所在文件夹打开失败",
        );
    } finally {
      revealPending.current = false;
      if (mounted.current) setRevealing(false);
    }
  };
  if (hidden || !state || state.phase === "idle") return null;
  const downloading = state.phase === "downloading";
  const windowsManual =
    (state.delivery_mode ?? deliveryMode) === "windows_manual";
  return (
    <div className="app-update-status" role="status" aria-live="polite">
      <p>{error || state.message}</p>
      {downloading && (
        <>
          <progress
            aria-label="更新下载进度"
            max={state.total || 1}
            value={state.received || 0}
          />
          <span>
            {Math.min(
              100,
              Math.round(((state.received || 0) / (state.total || 1)) * 100),
            )}
            % ·{" "}
            {windowsManual
              ? "下载完成后请双击桌面安装包安装新版"
              : "下载完成后将自动安装并重启"}
          </span>
        </>
      )}
      {state.phase === "ready_to_install" && (
        <div>
          {state.file_name && <p>安装包：{state.file_name}</p>}
          {state.package_path && <p>保存位置：{state.package_path}</p>}
          <p>
            安装包已保存到桌面。双击安装包，按提示替换旧版本。安装后如需授权或连接，请按应用提示重新完成。
          </p>
          <Button
            variant="outline"
            disabled={revealing}
            onClick={() => void reveal()}
          >
            {revealing ? "正在打开…" : "打开所在文件夹"}
          </Button>
        </div>
      )}
      {["downloading", "verifying", "preparing"].includes(state.phase) && (
        <div>
          <Button
            variant="outline"
            disabled={cancelling}
            onClick={() => void cancel()}
          >
            {cancelling ? "正在取消…" : "取消更新"}
          </Button>
        </div>
      )}
    </div>
  );
}
