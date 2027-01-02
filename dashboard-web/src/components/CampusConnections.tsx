import { useEffect, useState } from "react";
import {
  CampusBrowserScreen,
  type CampusStatus,
} from "@/components/CampusBrowserScreen";
import { Button } from "@/components/ui/Button";
import { invoke } from "@/lib/api";

export function CampusConnections({
  onComplete,
  onStatusChange,
}: {
  onComplete?: () => void;
  onStatusChange?: (status: CampusStatus) => void;
}) {
  const [status, setStatus] = useState<CampusStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [waiting, setWaiting] = useState(false);
  const applyStatus = (next: CampusStatus) => {
    setStatus(next);
    onStatusChange?.(next);
  };
  const refresh = async () => {
    const next = await invoke<CampusStatus>("campus_sso_status");
    applyStatus(next);
    return next;
  };
  useEffect(() => {
    let active = true;
    void invoke<CampusStatus>("campus_sso_status")
      .then((next) => {
        if (active) applyStatus(next);
      })
      .catch(() => {
        if (active) setNotice("校园连接暂不可用。");
      });
    return () => {
      active = false;
    };
  }, []);
  const run = async (action: string) => {
    setBusy(true);
    setNotice("");
    try {
      if (action === "campus_sso_login") {
        setWaiting(true);
      } else if (action === "campus_sso_connect") {
        const result = await invoke<{
          mail_count: number;
          status: CampusStatus;
          sync?: { status: string };
        }>(action);
        applyStatus(result.status);
        setNotice(
          result.sync
            ? "云盘与邮箱已连接，后台同步已启动。"
            : `云盘与邮箱已连接，本轮归档 ${result.mail_count} 封邮件。`,
        );
      } else {
        await invoke(action);
        await refresh();
        setWaiting(false);
        setNotice("校园连接已断开。");
        window.dispatchEvent(new Event("sjtu-campus-configured"));
      }
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "校园连接未完成。");
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="campus-connections" aria-label="校园云盘与邮箱">
      <strong>校园云盘与邮箱</strong>
      <p>
        {status?.connected
          ? status.mail_account || "已保存校园登录"
          : "登录一次，后续自动复用校园会话。"}
      </p>
      <div className="jaccount-actions">
        <Button disabled={busy} onClick={() => void run("campus_sso_login")}>
          {status?.connected ? "重新登录" : "登录校园账户"}
        </Button>
        <Button
          variant="outline"
          disabled={busy || !status?.connected}
          onClick={() => void run("campus_sso_connect")}
        >
          {busy ? "连接中…" : "连接并同步"}
        </Button>
        {status?.connected && (
          <Button
            variant="outline"
            disabled={busy}
            onClick={() => void run("campus_sso_disconnect")}
          >
            断开
          </Button>
        )}
      </div>
      {status?.connected && (
        <p>
          云盘：{status.cloud_connected ? "已连接" : "待连接"} · 邮箱：
          {status.mail_connected ? "已连接" : "待连接"}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {waiting && (
        <CampusBrowserScreen
          login
          title="校园账户登录"
          onClose={() => setWaiting(false)}
          onComplete={(next) => {
            applyStatus(next);
            setWaiting(false);
            onComplete?.();
            window.dispatchEvent(new Event("sjtu-campus-configured"));
          }}
        />
      )}
    </section>
  );
}
