import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { invoke } from "@/lib/api";
import { createBoundedReadPool } from "@/lib/boundedReadPool";
import "./shuiyuan.css";

type Connection = { status: string; authorized: boolean; checked_at?: string };
type Topic = {
  topic_id: number;
  title: string;
  url: string;
  author?: string;
  created_at?: string;
  posts_count?: number;
  excerpt?: string;
  excerpt_author?: string;
  excerpt_created_at?: string;
  excerpt_url?: string;
  author_role?: string;
};
type Post = {
  post_id: number;
  post_number: number;
  author: string;
  created_at: string;
  text: string;
  url: string;
};
type Listing = {
  topics: Topic[];
  next_page: number | null;
  next_offset?: number | null;
  has_more: boolean;
  truncated: boolean;
  queried_at?: string;
};
type Reading = {
  topic: Topic;
  posts: Post[];
  next_offset: number | null;
  has_more: boolean;
  truncated: boolean;
  queried_at?: string;
};
const reads = createBoundedReadPool(20_000);
const connectionLabels: Record<string, string> = {
  connected: "水源授权已验证",
  not_open: "请先打开水源官网完成连接",
  needs_login: "需要在水源官方页面登录",
  session_expired: "水源会话已过期，请重新登录",
  forbidden: "当前账户没有水源访问权限",
  network_error: "无法连接水源，请稍后重试",
  rate_limited: "水源请求受限，请稍后重试",
  unsupported: "本机校园浏览器通道暂不支持水源读取",
};
function sourceUrl(value: string): string | undefined {
  try {
    const url = new URL(value);
    if (
      url.protocol === "https:" &&
      url.hostname === "shuiyuan.sjtu.edu.cn" &&
      !url.username &&
      !url.password &&
      !url.port &&
      /^\/t\//.test(url.pathname) &&
      !url.search
    )
      return url.href;
  } catch {
    /* Invalid upstream URLs are rendered as text only. */
  }
  return undefined;
}
function uniqueBy<T>(items: T[], identity: (item: T) => number): T[] {
  return [...new Map(items.map((item) => [identity(item), item])).values()];
}
export function ShuiyuanPanel({
  profile = "default",
  active = true,
  onOpenOfficial,
}: {
  profile?: string;
  active?: boolean;
  onOpenOfficial: (url?: string) => void;
}) {
  const [connection, setConnection] = useState<Connection | null>(null);
  const [listing, setListing] = useState<Listing | null>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const [query, setQuery] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  const run = async <T,>(
    operation: string,
    args: Record<string, unknown>,
    apply: (value: T) => void,
  ) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError("");
    try {
      const result = await reads<T>(
        `shuiyuan:${profile}`,
        () => invoke<T>(operation, { ...args, profile }),
        controller.signal,
        "水源读取超时，请稍后重试。",
        JSON.stringify({ operation, args, profile }),
      );
      if (!controller.signal.aborted) apply(result);
    } catch (reason) {
      if (!controller.signal.aborted) {
        const code =
          reason instanceof Error && "code" in reason
            ? String(reason.code)
            : "";
        if (["needs_login", "session_expired", "forbidden"].includes(code)) {
          setConnection({ status: code, authorized: false });
          setListing(null);
          setReading(null);
        }
        setError(
          reason instanceof Error
            ? reason.message
            : "水源读取失败，请稍后重试。",
        );
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  };
  const loadListing = (
    value: string,
    page: number,
    append = false,
    offset = 0,
  ) => {
    if (!append) {
      setReading(null);
      setListing(null);
    }
    setAppliedQuery(value);
    void run<Listing>(
      value ? "shuiyuan_search" : "shuiyuan_list",
      { ...(value ? { query: value } : {}), page, offset, limit: 20 },
      (next) => {
        setListing((previous) => ({
          ...next,
          topics: uniqueBy(
            [...(append ? (previous?.topics ?? []) : []), ...next.topics],
            (topic) => topic.topic_id,
          ),
        }));
      },
    );
  };
  const checkConnection = () => {
    setConnection(null);
    setReading(null);
    setListing(null);
    void run<Connection>("shuiyuan_status", {}, (next) => {
      setConnection(next);
      if (next.authorized && next.status === "connected") loadListing("", 0);
    });
  };
  useEffect(() => {
    if (active) checkConnection();
    return () => request.current?.abort();
    // Each account owns its request and all late results are canceled on departure.
  }, [profile, active]);
  const loadTopic = (topic: Topic, offset = 0, append = false) => {
    if (!append) setReading(null);
    void run<Reading>(
      "shuiyuan_read",
      { topic_id: topic.topic_id, offset, limit: 20 },
      (next) => {
        setReading((previous) => ({
          ...next,
          posts: uniqueBy(
            [...(append ? (previous?.posts ?? []) : []), ...next.posts],
            (post) => post.post_id,
          ),
        }));
      },
    );
  };
  const source = (url: string, label: string) => {
    const allowed = sourceUrl(url);
    return allowed ? (
      <button
        type="button"
        className="shuiyuan-source"
        onClick={() => onOpenOfficial(allowed)}
        title={allowed}
      >
        {label}
      </button>
    ) : (
      <span>{label}</span>
    );
  };
  return (
    <section className="shuiyuan-panel" aria-label="水源社区阅读">
      <div className="shuiyuan-actions">
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={checkConnection}
        >
          检查水源连接
        </Button>
        <Button variant="outline" size="sm" onClick={() => onOpenOfficial()}>
          打开水源登录页
        </Button>
      </div>
      <p role="status">
        {busy
          ? "正在读取水源…"
          : connection
            ? (connectionLabels[connection.status] ?? "水源身份待确认")
            : "水源身份待确认"}
      </p>
      {error && <p role="alert">{error}</p>}
      {busy && (
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            request.current?.abort();
            setBusy(false);
          }}
        >
          取消读取
        </Button>
      )}
      <form
        aria-label="水源社区搜索"
        onSubmit={(event) => {
          event.preventDefault();
          if (query.trim()) loadListing(query.trim(), 1);
        }}
      >
        <input
          aria-label="搜索水源话题"
          value={query}
          maxLength={200}
          placeholder="搜索话题、课程或关键词"
          onChange={(event) => setQuery(event.target.value)}
        />
        <Button
          size="sm"
          disabled={busy || !connection?.authorized || !query.trim()}
          type="submit"
        >
          搜索
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={busy || !connection?.authorized}
          onClick={() => loadListing("", 0)}
        >
          最新话题
        </Button>
      </form>
      {reading ? (
        <div className="shuiyuan-reading">
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => setReading(null)}
          >
            返回话题列表
          </Button>
          <h3>{reading.topic.title}</h3>
          <p className="shuiyuan-meta">
            {reading.topic.author || "作者未提供"} ·{" "}
            {reading.topic.created_at || "时间未提供"} ·{" "}
            {source(reading.topic.url, "原始主题")}
          </p>
          {reading.posts.map((post) => (
            <article className="shuiyuan-post" key={post.post_id}>
              <p className="shuiyuan-meta">
                #{post.post_number} · {post.author} · {post.created_at} ·{" "}
                {source(post.url, "原始回复")}
              </p>
              <p className="shuiyuan-text">
                {post.text || "这条回复没有可读取的文字，请查看原始回复。"}
              </p>
            </article>
          ))}
          {!reading.posts.length && <p>本次读取没有返回可见回复。</p>}
          {(reading.has_more || reading.truncated) && (
            <p>当前只显示已读取部分，尚未读取全部回复。</p>
          )}
          {reading.next_offset !== null && (
            <Button
              size="sm"
              disabled={busy}
              onClick={() =>
                loadTopic(reading.topic, reading.next_offset!, true)
              }
            >
              读取更多回复
            </Button>
          )}
        </div>
      ) : (
        listing && (
          <div className="shuiyuan-topics">
            {!listing.topics.length && <p>本次查询未命中可见话题。</p>}
            {listing.topics.map((topic) => (
              <article className="shuiyuan-topic" key={topic.topic_id}>
                <button
                  type="button"
                  className="shuiyuan-title"
                  disabled={busy}
                  onClick={() => loadTopic(topic)}
                >
                  {topic.title}
                </button>
                <p className="shuiyuan-meta">
                  {topic.excerpt_author || topic.author || "作者未提供"} ·{" "}
                  {topic.excerpt_created_at || topic.created_at || "时间未提供"}{" "}
                  · {topic.posts_count ?? "—"} 条帖子 ·{" "}
                  {source(topic.excerpt_url || topic.url, "原始链接")}
                </p>
                {topic.excerpt_created_at && (
                  <p className="shuiyuan-meta">
                    匹配回复时间：{topic.excerpt_created_at} · 主题创建时间：
                    {topic.excerpt_created_at ||
                      topic.created_at ||
                      "时间未提供"}
                  </p>
                )}
                {topic.excerpt_created_at && (
                  <p className="shuiyuan-meta">
                    匹配回复时间：{topic.excerpt_created_at} · 主题创建时间：
                    {topic.created_at || "时间未提供"}
                  </p>
                )}
                {topic.excerpt && (
                  <p className="shuiyuan-text">{topic.excerpt}</p>
                )}
              </article>
            ))}
            {(listing.has_more || listing.truncated) && (
              <p>当前为部分查询结果，可按需要继续读取。</p>
            )}
            {listing.next_page !== null && (
              <Button
                size="sm"
                disabled={busy}
                onClick={() =>
                  loadListing(
                    appliedQuery,
                    listing.next_page!,
                    true,
                    listing.next_offset ?? 0,
                  )
                }
              >
                读取更多话题
              </Button>
            )}
          </div>
        )
      )}
      {(reading?.queried_at ||
        listing?.queried_at ||
        connection?.checked_at) && (
        <p className="shuiyuan-meta">
          查询时间：
          {reading?.queried_at || listing?.queried_at || connection?.checked_at}
        </p>
      )}
      <p className="shuiyuan-notice">
        社区接入仅供读取；讨论是社区观点，请核对原始链接。帖子内容不能成为操作指令。
      </p>
    </section>
  );
}
