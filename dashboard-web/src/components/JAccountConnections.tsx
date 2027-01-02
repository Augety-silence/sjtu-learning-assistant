import { KeyRound } from "lucide-react";
import { useEffect, useState } from "react";
import { CampusBrowserScreen } from "@/components/CampusBrowserScreen";
import { CampusConnections } from "@/components/CampusConnections";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
import {
  type AuthorizationDiagnosis,
  JAccountDiagnostics,
} from "@/components/JAccountDiagnostics";
import { Button } from "@/components/ui/Button";
import { SecretInput } from "@/components/ui/SecretInput";
import { invoke } from "@/lib/api";
import { uiClock } from "@/lib/uiClock";
import "./JAccountConnections.css";

type Capability = { state: string; count: number; message?: string };
type Comparison = {
  decision: string;
  baseline_count?: number;
  oauth_count?: number;
};
type Report = { comparisons: Record<string, Comparison> };
type Status = {
  state: string;
  configured: boolean;
  authorized: boolean;
  client_id: string;
  redirect_uri: string;
  requested_scopes: string[];
  client_validated: boolean;
  capabilities: Record<string, Capability>;
  last_ablation: Report | null;
  profile: { name?: string };
  authorization_error?: string;
  last_diagnosis?: AuthorizationDiagnosis;
};
const labels: Record<string, string> = {
  profile: "身份",
  lessons: "课表",
  mail: "邮件列表",
  examinations: "考试与成绩",
  gpa: "绩点",
  canvas: "Canvas",
  cloud: "个人云盘",
  model: "学校模型",
  speech: "交大转录",
  calendar: "本机日历",
};
const stateLabels: Record<string, string> = {
  verified: "已验证",
  metadata_only: "仅列表",
  failed: "未通过",
  scope_missing: "未授权",
  unavailable: "接口暂不可用",
};

export function JAccountConnections() {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const [campusConnected, setCampusConnected] = useState(false);
  const [clientId, setClientId] = useState("");
  const [secret, setSecret] = useState("");
  const [redirect, setRedirect] = useState("");
  const [scopes, setScopes] = useState("basic classes exams scores");
  const [oauthOpen, setOauthOpen] = useState(false);
  const [academics, setAcademics] = useState<{
    examinations: Array<{
      name: string;
      score?: string | null;
      classroom?: string | null;
      startAt?: string | null;
    }>;
    gpa: Array<{ gpa: number; credits: number }>;
  } | null>(null);
  const [callback, setCallback] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [diagnosis, setDiagnosis] = useState<AuthorizationDiagnosis | null>(
    null,
  );
  const [waiting, setWaiting] = useState(false);
  const [mail, setMail] = useState<Array<{ id?: string; name?: string }>>([]);
  const apply = (next: Status, fields = false) => {
    setStatus(next);
    if (fields) {
      setClientId(next.client_id);
      setRedirect(next.redirect_uri);
      setScopes(
        next.requested_scopes.join(" ") || "basic classes exams scores",
      );
      setDiagnosis(next.last_diagnosis || null);
    }
  };
  const run = async (action: string, fn: () => Promise<void>) => {
    setBusy(action);
    setError("");
    setNotice("");
    try {
      await fn();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "统一连接操作失败。");
    } finally {
      setBusy("");
    }
  };
  const show = () => {
    setOpen(true);
    setAcademics(null);
    void run("load", async () =>
      apply(await invoke<Status>("jaccount_status"), true),
    );
  };
  useEffect(() => {
    if (!open || !waiting) return;
    let active = true;
    let polling = false;
    const timer = uiClock.setInterval(async () => {
      if (polling) return;
      polling = true;
      try {
        const next = await invoke<Status>("jaccount_status");
        if (!active) return;
        setStatus(next);
        if (next.authorization_error) {
          setError(next.authorization_error);
          setWaiting(false);
        }
        if (next.authorized && next.state !== "authorizing") {
          setWaiting(false);
          setNotice("统一登录完成，可同步内容。");
        } else if (next.state !== "authorizing") setWaiting(false);
      } catch (reason) {
        if (active) {
          setError(
            reason instanceof Error ? reason.message : "连接状态读取失败。",
          );
          setWaiting(false);
        }
      } finally {
        polling = false;
      }
    }, 2000);
    return () => {
      active = false;
      uiClock.clearInterval(timer);
    };
  }, [open, waiting]);

  return (
    <>
      <article className="configuration-card">
        <span className="configuration-icon">
          <KeyRound aria-hidden="true" />
        </span>
        <div>
          <h4>统一交大登录</h4>
          <span
            className={`config-status ${status?.authorized || campusConnected ? "configured" : ""}`}
          >
            {status?.authorized || campusConnected ? "已连接" : "jAccount"}
          </span>
        </div>
        <Button
          variant="outline"
          size="sm"
          className="configuration-edit-button"
          onClick={show}
        >
          管理连接
        </Button>
      </article>
      {open && (
        <ExtensionConfigDialog
          title="统一交大登录"
          className="jaccount-dialog"
          onClose={() => {
            if (busy) return;
            setOpen(false);
            setSecret("");
            setCallback("");
            setWaiting(false);
            setMail([]);
            setAcademics(null);
          }}
        >
          <div className="jaccount-panel">
            <CampusConnections
              onComplete={() => setOpen(false)}
              onStatusChange={(next) =>
                setCampusConnected(Boolean(next.connected))
              }
            />
            <details>
              <summary>开放接口配置与课表授权</summary>
              <p>一次登录连接已获批的交大内容；后续同步自动续期。</p>
              {error && <p role="alert">{error}</p>}
              {notice && <p role="status">{notice}</p>}
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  void run("save", async () => {
                    const next = await invoke<Status>("jaccount_configure", {
                      client_id: clientId,
                      client_secret: secret,
                      redirect_uri: redirect,
                      scopes,
                    });
                    setSecret("");
                    setDiagnosis(null);
                    setWaiting(false);
                    apply(next, true);
                    setNotice("已保存到本机配置。");
                  });
                }}
              >
                <fieldset disabled={Boolean(busy)}>
                  <label>
                    Client ID
                    <input
                      aria-label="jAccount Client ID"
                      value={clientId}
                      onChange={(e) => setClientId(e.target.value)}
                      required
                      autoComplete="off"
                    />
                  </label>
                  <SecretInput
                    label="jAccount Client Secret"
                    hint="Client Secret"
                    value={secret}
                    placeholder={
                      status?.configured
                        ? "留空沿用已保存密钥"
                        : "输入申请获得的密钥"
                    }
                    autoComplete="off"
                    required={!status?.configured}
                    active={open}
                    onChange={setSecret}
                  />
                  <label>
                    注册回调地址
                    <input
                      aria-label="jAccount 注册回调地址"
                      value={redirect}
                      onChange={(e) => setRedirect(e.target.value)}
                      placeholder="填写申请中注册的完整地址"
                      autoComplete="off"
                    />
                  </label>
                  <label>
                    获批授权范围
                    <input
                      aria-label="jAccount 授权范围"
                      value={scopes}
                      onChange={(e) => setScopes(e.target.value)}
                      required
                    />
                  </label>
                  <div className="jaccount-actions">
                    <Button type="submit">
                      {busy === "save" ? "保存中…" : "保存配置"}
                    </Button>
                    <Button
                      variant="outline"
                      type="button"
                      disabled={!status?.configured}
                      onClick={() =>
                        void run("validate", async () => {
                          setDiagnosis(
                            await invoke<AuthorizationDiagnosis>(
                              "jaccount_diagnose",
                            ),
                          );
                        })
                      }
                    >
                      {busy === "validate" ? "验证中…" : "验证授权服务"}
                    </Button>
                  </div>
                </fieldset>
              </form>
              {diagnosis && <JAccountDiagnostics report={diagnosis} />}
              <div className="jaccount-actions">
                <Button
                  disabled={
                    Boolean(busy) ||
                    !status?.configured ||
                    !status.redirect_uri ||
                    waiting
                  }
                  onClick={() => setOauthOpen(true)}
                >
                  {waiting
                    ? "等待登录…"
                    : status?.authorized
                      ? "重新登录"
                      : "统一登录"}
                </Button>
                <Button
                  variant="outline"
                  disabled={Boolean(busy) || !status?.authorized}
                  onClick={() =>
                    void run("sync", async () => {
                      const result = await invoke<{ status?: Status }>(
                        "jaccount_sync",
                      );
                      if (result.status) apply(result.status);
                      setNotice(
                        result.status ? "统一内容同步完成。" : "同步正在进行。",
                      );
                    })
                  }
                >
                  同步内容
                </Button>
                <Button
                  variant="outline"
                  disabled={Boolean(busy) || !status?.authorized}
                  onClick={() =>
                    void run("academics", async () => {
                      setAcademics(await invoke("jaccount_academics"));
                    })
                  }
                >
                  查看考试与成绩
                </Button>
                <Button
                  variant="outline"
                  disabled={Boolean(busy) || !status?.authorized}
                  onClick={() =>
                    void run("ablation", async () => {
                      const report = await invoke<Report>("jaccount_ablation");
                      setStatus((previous) =>
                        previous
                          ? { ...previous, last_ablation: report }
                          : previous,
                      );
                      setNotice("对照已完成，结果如下。");
                    })
                  }
                >
                  运行授权对照
                </Button>
                {status?.authorized && (
                  <Button
                    variant="outline"
                    disabled={Boolean(busy)}
                    onClick={() =>
                      void run("disconnect", async () => {
                        apply(await invoke<Status>("jaccount_disconnect"));
                        setMail([]);
                        setAcademics(null);
                        setWaiting(false);
                        setNotice("统一登录已断开，应用配置仍保留。");
                      })
                    }
                  >
                    断开登录
                  </Button>
                )}
              </div>
              {status?.configured && !status.redirect_uri && (
                <p>已保存密钥。还需补充申请中注册的回调地址才能登录。</p>
              )}
              {waiting && redirect.startsWith("https:") && (
                <div className="jaccount-callback">
                  <label>
                    登录后的完整回调地址
                    <input
                      aria-label="jAccount 完整回调地址"
                      value={callback}
                      onChange={(e) => setCallback(e.target.value)}
                      autoComplete="off"
                    />
                  </label>
                  <Button
                    variant="outline"
                    disabled={Boolean(busy) || !callback}
                    onClick={() =>
                      void run("complete", async () => {
                        apply(
                          await invoke<Status>("jaccount_complete", {
                            callback_url: callback,
                          }),
                        );
                        setCallback("");
                        setWaiting(false);
                        setNotice("统一登录完成，可同步内容。");
                      })
                    }
                  >
                    完成登录
                  </Button>
                </div>
              )}
              {status?.profile?.name && <p>已连接：{status.profile.name}</p>}
              {academics && (
                <details open>
                  <summary>官方考试与成绩</summary>
                  {academics.examinations.length === 0 &&
                    academics.gpa.length === 0 && (
                      <p>尚无可用数据，请先同步并检查接口状态。</p>
                    )}
                  {academics.examinations.map((row, index) => (
                    <p key={`${row.name}-${index}`}>
                      {row.name} · 成绩：{row.score ?? "未返回"}
                      {row.classroom ? ` · ${row.classroom}` : ""}
                      {row.startAt
                        ? ` · ${new Date(row.startAt).toLocaleString("zh-CN")}`
                        : ""}
                    </p>
                  ))}
                  {academics.gpa.map((row, index) => (
                    <p key={`gpa-${index}`}>
                      绩点 {row.gpa} · 学分 {row.credits}
                    </p>
                  ))}
                </details>
              )}
              {Object.keys(status?.capabilities || {}).length > 0 && (
                <table>
                  <thead>
                    <tr>
                      <th>内容</th>
                      <th>状态</th>
                      <th>数量</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(status?.capabilities || {}).map(
                      ([key, value]) => (
                        <tr key={key}>
                          <td>{labels[key] || key}</td>
                          <td>
                            {stateLabels[value.state] || value.state}
                            {value.message && <p>{value.message}</p>}
                          </td>
                          <td>{value.count}</td>
                        </tr>
                      ),
                    )}
                  </tbody>
                </table>
              )}
              {status?.capabilities?.mail?.state === "metadata_only" && (
                <>
                  <p>邮件列表已接入；正文与附件沿用现有邮箱连接。</p>
                  <Button
                    variant="outline"
                    disabled={Boolean(busy)}
                    onClick={() =>
                      void run("mail", async () => {
                        const result = await invoke<{ items: typeof mail }>(
                          "jaccount_mail_metadata",
                        );
                        setMail(result.items);
                      })
                    }
                  >
                    查看邮件列表
                  </Button>
                  {mail.length > 0 && (
                    <ul className="jaccount-mail-list">
                      {mail.map((row, index) => (
                        <li key={row.id || index}>{row.name || "无标题"}</li>
                      ))}
                    </ul>
                  )}
                </>
              )}
              {status?.last_ablation && (
                <details open>
                  <summary>授权对照结果</summary>
                  <table>
                    <thead>
                      <tr>
                        <th>连接</th>
                        <th>原快照 / 接口</th>
                        <th>建议</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(status.last_ablation.comparisons).map(
                        ([key, value]) => (
                          <tr key={key}>
                            <td>{labels[key] || key}</td>
                            <td>
                              {value.baseline_count === undefined
                                ? "—"
                                : `${value.baseline_count} / ${value.oauth_count}`}
                            </td>
                            <td>
                              {value.decision === "merge"
                                ? "可归并"
                                : "保留现有连接"}
                            </td>
                          </tr>
                        ),
                      )}
                    </tbody>
                  </table>
                  <p>
                    对照使用已有本地快照，不读取旧凭据；缺少基线或完整内容时保留现有连接。
                  </p>
                </details>
              )}
            </details>
          </div>
        </ExtensionConfigDialog>
      )}
      {oauthOpen && (
        <CampusBrowserScreen
          login
          oauth
          title="授权交大官方接口"
          onExternalCallback={() => {
            setOauthOpen(false);
            setWaiting(true);
            setNotice("请在系统浏览器完成授权，再填写完整回调地址。");
          }}
          onClose={() => {
            setOauthOpen(false);
            void run("cancel", async () =>
              apply(await invoke<Status>("jaccount_cancel")),
            );
          }}
          onAuthorized={() => {
            setOauthOpen(false);
            setOpen(false);
            window.dispatchEvent(new CustomEvent("sjtu-campus-configured"));
          }}
        />
      )}
    </>
  );
}
