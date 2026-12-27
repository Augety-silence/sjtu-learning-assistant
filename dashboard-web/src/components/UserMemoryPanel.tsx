import { useCallback, useEffect, useRef, useState } from "react";
import {
  clearUserMemory,
  deleteUserMemory,
  getUserMemory,
  previewUserMemory,
  saveUserMemory,
  setUserMemoryEnabled,
} from "@/lib/api";
import type {
  UserMemoryDomain,
  UserMemoryItem,
  UserMemoryStatus,
} from "@/lib/types";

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
    fields: {
      answer_style: "回答方式",
      language: "回复语言",
      nickname: "称呼",
    },
  },
  productivity: {
    label: "任务习惯",
    fields: { reminder_style: "提醒方式", work_style: "工作方式" },
  },
};

const domainIds = Object.keys(domains) as UserMemoryDomain[];
const fieldName = (item: UserMemoryItem) =>
  domains[item.domain].fields[item.key] ?? "自由记忆";
function suggestDomain(value: string): UserMemoryDomain {
  if (/座位|图书馆|主图|常坐/.test(value)) return "library";
  if (/学习|复习|课程|例题|考试/.test(value)) return "study";
  if (/语气|叫我|称呼|回答|回复|说话|沟通/.test(value)) return "interaction";
  if (/安排|日程|提醒|工作|任务/.test(value)) return "productivity";
  return "study";
}

const day = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString("zh-CN");

export function UserMemoryPanel() {
  const active = useSettingsSectionActive();
  const [profile, setProfile] = useState("default");
  return active ? (
    <MemoryAccount key={profile} profile={profile} changeProfile={setProfile} />
  ) : null;
}

function MemoryAccount({
  profile,
  changeProfile,
}: {
  profile: string;
  changeProfile: (value: string) => void;
}) {
  const [status, setStatus] = useState<UserMemoryStatus | null>(null);
  const [selectedDomain, setDomain] = useState<UserMemoryDomain | "">("");
  const [key, setKey] = useState("note");
  const [editing, setEditing] = useState<UserMemoryItem | null>(null);
  const [value, setValue] = useState("");
  const domain = selectedDomain || suggestDomain(value);
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [preview, setPreview] = useState<Awaited<
    ReturnType<typeof previewUserMemory>
  > | null>(null);
  const [confirm, setConfirm] = useState<UserMemoryItem | "clear" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const editor = useRef<HTMLTextAreaElement>(null);
  const generation = useRef(0);
  const load = useCallback(async () => {
    const id = ++generation.current;
    setPreview(null);
    setConfirm(null);
    setError("");
    setNotice("");
    try {
      const result = await getUserMemory(profile);
      if (id !== generation.current) return false;
      setStatus(result);
      return true;
    } catch (e) {
      if (id === generation.current)
        setError(e instanceof Error ? e.message : "读取失败，请刷新重试。");
      return false;
    }
  }, [profile]);
  useEffect(() => {
    void load();
    return () => {
      generation.current++;
    };
  }, [load]);
  const reset = () => {
    setEditing(null);
    setValue("");
    setDomain("");
    setKey("note");
    setConfirm(null);
  };
  async function change(action: () => Promise<unknown>, message: string) {
    if (busy) return false;
    setBusy(true);
    setError("");
    setNotice("");
    setPreview(null);
    setConfirm(null);
    try {
      await action();
      if (!(await load())) return false;
      setNotice(message);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "记忆修改未完成，请重试。");
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    const targetKey =
      key === "note" &&
      domain === "interaction" &&
      /^(?:以后|今后)?(?:请)?(?:叫我|称呼我)[^，。！？?,!]{1,32}$/.test(
        value.trim(),
      )
        ? "nickname"
        : key;
    const existing = status?.items.find(
      (item) => item.domain === domain && item.key === targetKey,
    );
    if (existing && !editing) {
      setEditing(existing);
      setKey(existing.key);
      setDomain(existing.domain);
      setNotice("这条偏好已存在，请核对原文后再保存。");
      return;
    }
    if (
      await change(
        () =>
          saveUserMemory({
            domain,
            key,
            value: value.trim(),
            expected_version: editing?.version ?? 0,
            profile,
          }),
        "偏好已保存。",
      )
    )
      reset();
  }
  async function forget(item: UserMemoryItem | "clear") {
    const ok =
      item === "clear"
        ? await change(
            () => clearUserMemory(profile),
            "该账户的个人记忆已清空。",
          )
        : await change(
            () =>
              deleteUserMemory({
                domain: item.domain,
                key: item.key,
                expected_version: item.version,
                profile,
              }),
            "已忘记这条偏好。",
          );
    if (
      ok &&
      (item === "clear" ||
        (editing?.key === item.key && editing?.domain === item.domain))
    )
      reset();
  }
  async function simulate() {
    setBusy(true);
    setPreview(null);
    setNotice("");
    setError("");
    try {
      setPreview(await previewUserMemory(query.trim(), profile));
    } catch (e) {
      setError(e instanceof Error ? e.message : "暂时无法预览。");
    } finally {
      setBusy(false);
    }
  }
  const rows = (status?.items ?? [])
    .filter(
      (item) =>
        (!filter || item.domain === filter) &&
        [
          item.value,
          domains[item.domain].label,
          fieldName(item),
          item.source === "user_explicit" ? "你告诉我的" : "已核实的使用记录",
        ]
          .join(" ")
          .toLowerCase()
          .includes(search.trim().toLowerCase()),
    )
    .sort((a, b) => b.updated_at - a.updated_at);
  const paused = !status?.enabled || status.domain_enabled[domain] === false;
  const confirmation = (target: UserMemoryItem | "clear") => (
    <div className="memory-confirm" role="group" aria-label="确认删除">
      <p>
        {target === "clear"
          ? "将删除此账户的全部个人记忆和偏好学习记录，无法撤销。不会删除课程和聊天记录。"
          : "忘记后，新对话不会再调用这条记忆。原聊天记录仍保留。"}
      </p>
      <button type="button" onClick={() => void forget(target)} disabled={busy}>
        {target === "clear" ? "确认清空" : "确认忘记"}
      </button>
      <button type="button" onClick={() => setConfirm(null)}>
        取消
      </button>
    </div>
  );
  return (
    <div className="user-memory-panel">
      <header className="user-memory-heading">
        <h3 id="user-memory-title">个人记忆</h3>
        <label>
          账户{" "}
          <select
            aria-label="记忆账户"
            value={profile}
            disabled={busy}
            onChange={(e) => changeProfile(e.target.value)}
          >
            <option value="default">默认账户</option>
            <option value="secondary">备用账户</option>
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            role="switch"
            checked={status?.enabled ?? false}
            aria-label="使用个人记忆"
            disabled={busy || !status}
            onChange={(e) => {
              const enabled = e.target.checked;
              void change(
                () => setUserMemoryEnabled(enabled, profile),
                enabled
                  ? "个人记忆已启用。"
                  : "个人记忆已暂停，保存的内容仍保留。",
              );
            }}
          />{" "}
          使用个人记忆
        </label>
        <button type="button" disabled={busy} onClick={() => void load()}>
          刷新
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!status && !error && <p role="status">正在读取个人记忆…</p>}
      {status && (
        <>
          {!status.enabled && (
            <p role="status">记忆已暂停，AI 不会使用或新增这些偏好。</p>
          )}
          <section className="memory-entry">
            {" "}
            <h4>{editing ? "修改记忆" : "有什么想让我记住的？"}</h4>
            <form
              className="user-memory-form"
              onSubmit={(e) => {
                e.preventDefault();
                void save();
              }}
            >
              <label>
                <textarea
                  rows={2}
                  ref={editor}
                  value={value}
                  maxLength={256}
                  aria-label="记忆内容"
                  disabled={busy || !status.enabled}
                  placeholder={
                    key === "note"
                      ? "比如，我学数据库时希望先看例题，再讲原理。"
                      : key === "area"
                        ? "例如 B200中区"
                        : key === "language"
                          ? "中文、英文或跟随提问"
                          : "填写希望记住的偏好"
                  }
                  onChange={(e) => setValue(e.target.value)}
                />
              </label>
              {editing && <p>原来的内容是「{editing.value}」</p>}
              <div className="memory-line">
                {!editing && (
                  <details>
                    <summary>
                      分类与类型 · {domains[domain].label}
                      {key !== "note" && " / " + domains[domain].fields[key]}
                    </summary>
                    <div className="memory-fields">
                      <label>
                        类别
                        <select
                          aria-label="记忆类型"
                          value={selectedDomain}
                          disabled={busy || !!editing}
                          onChange={(e) => {
                            const next = e.target.value as UserMemoryDomain;
                            setDomain(next);
                            setKey("note");
                          }}
                        >
                          <option value="">自动分类</option>
                          {domainIds.map((id) => (
                            <option key={id} value={id}>
                              {domains[id].label}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label>
                        偏好类型
                        <select
                          aria-label="偏好字段"
                          value={key}
                          disabled={busy || !!editing}
                          onChange={(e) => {
                            if (e.target.value !== "note") setDomain(domain);
                            setKey(e.target.value);
                          }}
                        >
                          <option value="note">自由记忆</option>
                          {Object.entries(domains[domain].fields).map(
                            ([id, label]) => (
                              <option key={id} value={id}>
                                {label}
                              </option>
                            ),
                          )}
                        </select>
                      </label>
                    </div>
                  </details>
                )}
                <button
                  type="submit"
                  className="user-memory-save"
                  disabled={busy || paused || !value.trim()}
                >
                  {editing ? "保存修改" : "添加记忆"}
                </button>
                {editing && (
                  <button
                    type="button"
                    aria-label="取消修改记忆"
                    onClick={reset}
                  >
                    取消
                  </button>
                )}
              </div>
            </form>
            {paused ? (
              <p>此类记忆已暂停，可在记忆设置中恢复。</p>
            ) : (
              <p>
                聊天时也可以直接说「记住，我喜欢先看例题」。
                {domain === "interaction" && key === "note"
                  ? "称呼和通用回复偏好会用于之后的对话。"
                  : "相关问题出现时，我会参考你的偏好。"}
              </p>
            )}
          </section>
          <div className="memory-columns">
            <section className="memory-index">
              <h4>
                记住的事 <span>{status.items.length}</span>
              </h4>
              <div className="memory-filters">
                <input
                  type="search"
                  value={search}
                  aria-label="搜索已保存记忆"
                  placeholder="搜索内容、类型或来源"
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setConfirm(null);
                  }}
                />
                <select
                  aria-label="筛选记忆类别"
                  value={filter}
                  onChange={(e) => {
                    setFilter(e.target.value);
                    setConfirm(null);
                  }}
                >
                  <option value="">全部类别</option>
                  {domainIds.map((id) => (
                    <option key={id} value={id}>
                      {domains[id].label}
                    </option>
                  ))}
                </select>
              </div>
              {!rows.length && (
                <p className="memory-muted">
                  {status.items.length
                    ? "没有匹配的记忆。"
                    : "还没有保存记忆。可以在对话里说「记住：我学数据库时喜欢先看例题」。"}
                </p>
              )}
              <ul className="user-memory-list">
                {rows.map((item) => (
                  <li key={item.domain + item.key}>
                    <div className="memory-line">
                      <span>
                        {domains[item.domain].label}
                        {!item.key.startsWith("note_") &&
                          " · " + fieldName(item)}
                      </span>
                      <button
                        type="button"
                        aria-label={"修改" + fieldName(item)}
                        disabled={
                          busy || !status.enabled || item.enabled === false
                        }
                        onClick={() => {
                          setEditing(item);
                          setDomain(item.domain);
                          setKey(item.key);
                          setValue(item.value);
                          setConfirm(null);
                          setNotice("");
                          requestAnimationFrame(() => editor.current?.focus());
                        }}
                      >
                        修改
                      </button>
                      <button
                        type="button"
                        aria-label={"忘记" + fieldName(item)}
                        disabled={busy}
                        onClick={() => setConfirm(item)}
                      >
                        忘记
                      </button>
                    </div>
                    <strong>{item.value}</strong>
                    <small>
                      {item.source === "user_explicit"
                        ? "你告诉我的"
                        : "来自多次已确认的预约"}{" "}
                      · {day(item.updated_at)} 更新{" "}
                      <span> · {day(item.expires_at)} 到期</span>
                      {item.enabled === false ? " · 已暂停" : ""}
                    </small>
                    {confirm === item && confirmation(item)}
                  </li>
                ))}
              </ul>
              {!!status.items.length && (
                <button
                  type="button"
                  className="user-memory-clear"
                  disabled={busy}
                  onClick={() => setConfirm("clear")}
                >
                  清空此账户记忆
                </button>
              )}
              {confirm === "clear" && confirmation("clear")}
            </section>
            <aside className="memory-compose">
              <h4>这次会用到什么？</h4>
              <p>试着问一句，看看会参考哪些记忆。仅在本机预览，不保存提问。</p>
              <form
                className="memory-try"
                onSubmit={(e) => {
                  e.preventDefault();
                  void simulate();
                }}
              >
                <input
                  type="text"
                  maxLength={512}
                  aria-label="预览提问"
                  placeholder="如何复习数据库？"
                  value={query}
                  disabled={busy || !status.enabled}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    setPreview(null);
                  }}
                />
                <button
                  type="submit"
                  disabled={busy || !status.enabled || !query.trim()}
                >
                  预览
                </button>
              </form>
              {preview && (
                <div role="status">
                  {preview.items.length
                    ? preview.items.map((item) => (
                        <p key={item.domain + item.key}>{item.value}</p>
                      ))
                    : "这次没有匹配的记忆。"}
                  {preview.truncated && <p>仅列出本次预算内的记忆。</p>}
                </div>
              )}
              <h4>记忆设置</h4>
              <div className="memory-switches">
                {domainIds.map((id) => (
                  <label key={id}>
                    <input
                      type="checkbox"
                      checked={
                        status.domain_enabled[id] !== false && status.enabled
                      }
                      disabled={busy || !status.enabled}
                      onChange={(e) => {
                        const next = e.target.checked;
                        void change(
                          () => setUserMemoryEnabled(next, profile, id),
                          domains[id].label +
                            (next ? "已恢复。" : "已暂停，原记录保留。"),
                        );
                      }}
                    />
                    {domains[id].label}
                  </label>
                ))}
              </div>
              <p>
                取消勾选可暂停使用和学习这类偏好，已有内容会保留。你告诉我的事保留一年，自动学到的座位偏好保留
                90 天。
              </p>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
