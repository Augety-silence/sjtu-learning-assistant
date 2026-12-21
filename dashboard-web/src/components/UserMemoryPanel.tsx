import { BrainCircuit, Pencil, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  clearUserMemory,
  deleteUserMemory,
  getUserMemory,
  saveUserMemory,
  setUserMemoryEnabled,
} from "@/lib/api";
import type {
  UserMemoryDomain,
  UserMemoryItem,
  UserMemoryStatus,
} from "@/lib/types";
import { Button } from "@/ui";
import { useSettingsSectionActive } from "@/v2/Settings";
import "./user-memory.css";

const domains: Record<
  UserMemoryDomain,
  { label: string; fields: Record<string, string> }
> = {
  library: {
    label: "座位偏好",
    fields: { area: "常用区域", seat: "常用座位", campus: "校区或图书馆" },
  },
  study: {
    label: "学习习惯",
    fields: { course: "关注课程", goal: "学习目标", review_style: "复习方式" },
  },
  interaction: {
    label: "交流偏好",
    fields: { answer_style: "回答方式", language: "回复语言" },
  },
  productivity: {
    label: "任务习惯",
    fields: { reminder_style: "提醒方式", work_style: "工作方式" },
  },
};

export function UserMemoryPanel() {
  const active = useSettingsSectionActive();
  const [profile, setProfile] = useState("default");
  const [status, setStatus] = useState<UserMemoryStatus | null>(null);
  const [domain, setDomain] = useState<UserMemoryDomain>("library");
  const [key, setKey] = useState("area");
  const [value, setValue] = useState("");
  const [editing, setEditing] = useState<UserMemoryItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const load = useCallback(async () => {
    const current = ++generation.current;
    try {
      const next = await getUserMemory(profile);
      if (current === generation.current) {
        setStatus(next);
        setError("");
      }
    } catch (failure) {
      if (current === generation.current)
        setError(
          failure instanceof Error ? failure.message : "记忆暂未读取，请重试。",
        );
    }
  }, [profile]);
  useEffect(() => {
    if (!active) return;
    setStatus(null);
    setEditing(null);
    setValue("");
    setNotice("");
    void load();
    return () => {
      generation.current += 1;
    };
  }, [active, load]);
  async function change(action: () => Promise<unknown>, message: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      await load();
      setNotice(message);
      return true;
    } catch (failure) {
      setError(
        failure instanceof Error ? failure.message : "记忆修改未完成，请重试。",
      );
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    const current = status?.items.find(
      (item) => item.domain === domain && item.key === key,
    );
    const saved = await change(
      () =>
        saveUserMemory({
          domain,
          key,
          value: value.trim(),
          expected_version: editing?.version ?? current?.version ?? 0,
          profile,
        }),
      "偏好已保存。",
    );
    if (saved) {
      setValue("");
      setEditing(null);
    }
  }
  return (
    <div className="user-memory-panel">
      <header className="user-memory-heading">
        <BrainCircuit aria-hidden="true" />
        <div>
          <h3 id="user-memory-title">个人记忆</h3>
          <p>记住常用位置与习惯，让简短指令也能接上你的偏好。</p>
        </div>
      </header>
      <div className="user-memory-controls">
        <label>
          账户
          <select
            aria-label="记忆账户"
            value={profile}
            disabled={busy}
            onChange={(event) => setProfile(event.target.value)}
          >
            <option value="default">默认账户</option>
            <option value="secondary">备用账户</option>
          </select>
        </label>
        <label className="user-memory-switch">
          <input
            type="checkbox"
            role="switch"
            aria-label="使用个人记忆"
            checked={status?.enabled ?? false}
            disabled={busy || !status}
            onChange={(event) =>
              void change(
                () => setUserMemoryEnabled(event.target.checked, profile),
                event.target.checked
                  ? "个人记忆已启用。"
                  : "个人记忆已暂停，保存的内容仍保留。",
              )
            }
          />
          使用个人记忆
        </label>
        <Button variant="ghost" disabled={busy} onClick={() => void load()}>
          刷新
        </Button>
      </div>
      <p className="user-memory-explanation">
        偏好用于补齐地点和表达方式。座位是否可约、课程事实和每次操作授权仍由当次请求核实。
      </p>
      {error && (
        <p role="alert" className="user-memory-error">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {!status && !error && <p role="status">正在读取个人记忆…</p>}
      {status && (
        <>
          {!status.enabled && (
            <p role="status">记忆已暂停，AI 不会使用或新增这些偏好。</p>
          )}
          {status.items.length === 0 && (
            <p className="user-memory-empty">
              还没有保存偏好。你可以说“以后优先主图 B200
              中区”，也可以在下方添加。
            </p>
          )}
          <ul className="user-memory-list">
            {status.items.map((item) => (
              <li key={`${item.domain}:${item.key}`} data-domain={item.domain}>
                <div>
                  <span className="user-memory-category">
                    {domains[item.domain].label} ·{" "}
                    {domains[item.domain].fields[item.key] ?? item.key}
                  </span>
                  <strong>{item.value}</strong>
                  <small>
                    {item.source === "user_explicit"
                      ? "你明确保存"
                      : "从已核实的使用记录学习"}
                    {item.enabled === false ? " · 已暂停" : ""}
                  </small>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`修改${domains[item.domain].fields[item.key] ?? item.key}`}
                  disabled={busy || !status.enabled}
                  onClick={() => {
                    setEditing(item);
                    setDomain(item.domain);
                    setKey(item.key);
                    setValue(item.value);
                  }}
                >
                  <Pencil aria-hidden="true" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`忘记${domains[item.domain].fields[item.key] ?? item.key}`}
                  disabled={busy}
                  onClick={() =>
                    void change(
                      () =>
                        deleteUserMemory({
                          domain: item.domain,
                          key: item.key,
                          expected_version: item.version,
                          profile,
                        }),
                      "已忘记这条偏好。",
                    )
                  }
                >
                  <Trash2 aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ul>
          <form
            className="user-memory-form"
            onSubmit={(event) => {
              event.preventDefault();
              void save();
            }}
          >
            <label>
              类型
              <select
                aria-label="记忆类型"
                value={domain}
                disabled={busy || Boolean(editing)}
                onChange={(event) => {
                  const next = event.target.value as UserMemoryDomain;
                  setDomain(next);
                  setKey(Object.keys(domains[next].fields)[0]);
                }}
              >
                {Object.entries(domains).map(([id, info]) => (
                  <option key={id} value={id}>
                    {info.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              偏好
              <select
                aria-label="偏好字段"
                value={key}
                disabled={busy || Boolean(editing)}
                onChange={(event) => setKey(event.target.value)}
              >
                {Object.entries(domains[domain].fields).map(([id, label]) => (
                  <option key={id} value={id}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="user-memory-value">
              内容
              <input
                aria-label="记忆内容"
                value={value}
                maxLength={256}
                disabled={busy || !status.enabled}
                onChange={(event) => setValue(event.target.value)}
                placeholder={
                  domain === "library" && key === "area"
                    ? "例如 B200中区"
                    : "填写希望记住的偏好"
                }
              />
            </label>
            <Button
              type="submit"
              className="user-memory-save"
              disabled={busy || !status.enabled || !value.trim()}
            >
              {editing ? "保存修改" : "添加记忆"}
            </Button>
            {editing && (
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label="取消修改记忆"
                onClick={() => {
                  setEditing(null);
                  setValue("");
                }}
              >
                <X aria-hidden="true" />
              </Button>
            )}
          </form>
          <Button
            className="user-memory-clear"
            variant="ghost"
            disabled={busy || status.items.length === 0}
            onClick={() =>
              void change(
                () => clearUserMemory(profile),
                "该账户的个人记忆已清空。",
              )
            }
          >
            清空此账户记忆
          </Button>
        </>
      )}
    </div>
  );
}
