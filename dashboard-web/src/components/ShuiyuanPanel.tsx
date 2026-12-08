import { ArrowLeft, ArrowUpRight, RefreshCw, Search, X } from "lucide-react";
import { useLayoutEffect, useRef } from "react";
import { useShuiyuanReader } from "@/hooks/useShuiyuanReader";
import { Button } from "@/ui";
import "./shuiyuan.css";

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
const localDate = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});
function SourceTime({ value }: { value?: string }) {
  const date = value ? new Date(value) : null;
  return date && Number.isFinite(date.getTime()) ? (
    <time dateTime={value} title={value}>
      {localDate.format(date)}
    </time>
  ) : (
    <span>时间未提供</span>
  );
}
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
    /* Invalid upstream URLs remain inert. */
  }
  return undefined;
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
  const reader = useShuiyuanReader(profile, active);
  const { connection, listing, reading, query, busy, error, authorized } =
    reader;
  const viewport = useRef<HTMLDivElement | null>(null);
  const positions = useRef(new Map<string, number>());
  const positionOwner = useRef(profile);
  const viewKey = reading
    ? `topic:${reading.topic.topic_id}`
    : `list:${reader.appliedQuery}`;
  useLayoutEffect(() => {
    if (positionOwner.current !== profile) {
      positions.current.clear();
      positionOwner.current = profile;
    }
    if (active && viewport.current)
      viewport.current.scrollTop = positions.current.get(viewKey) ?? 0;
  }, [active, profile, viewKey]);
  const source = (url: string, label: string) => {
    const allowed = sourceUrl(url);
    return allowed ? (
      <button
        type="button"
        className="shuiyuan-source"
        onClick={() => onOpenOfficial(allowed)}
        title={allowed}
      >
        <ArrowUpRight size={12} aria-hidden="true" />
        {label}
      </button>
    ) : (
      <span className="shuiyuan-source-unavailable">{label}不可用</span>
    );
  };
  const statusLabel = connection
    ? connection.status === "connected" && !authorized
      ? "水源身份待确认"
      : (connectionLabels[connection.status] ?? "水源身份待确认")
    : busy
      ? "正在验证水源授权…"
      : "水源身份待确认";
  const queriedAt =
    reading?.queried_at || listing?.queried_at || connection?.checked_at;
  return (
    <section
      className="shuiyuan-panel"
      aria-label="水源社区阅读"
      hidden={!active}
    >
      <div className="shuiyuan-connection" data-authorized={authorized}>
        <span className="shuiyuan-connection-dot" aria-hidden="true" />
        <span className="shuiyuan-connection-label" role="status">
          {statusLabel}
        </span>
        <Button
          className="shuiyuan-action shuiyuan-refresh"
          variant="ghost"
          size="sm"
          aria-label="检查水源连接"
          title="刷新连接与当前内容"
          disabled={busy}
          onClick={reader.checkConnection}
        >
          <RefreshCw size={14} aria-hidden="true" />
          <span>刷新</span>
        </Button>
      </div>
      {connection && !authorized && (
        <div className="shuiyuan-recovery">
          <Button
            className="shuiyuan-action"
            variant="outline"
            size="sm"
            aria-label="打开水源登录页"
            onClick={() => onOpenOfficial()}
          >
            {["not_open", "needs_login", "session_expired"].includes(
              connection.status,
            )
              ? "前往官网登录"
              : "在官网检查访问"}
            <ArrowUpRight size={13} aria-hidden="true" />
          </Button>
        </div>
      )}
      {error && (
        <p className="shuiyuan-error" role="alert">
          {error}
        </p>
      )}
      {!reading && (
        <form
          className="shuiyuan-search"
          aria-label="水源社区搜索"
          onSubmit={(event) => {
            event.preventDefault();
            reader.search();
          }}
        >
          <div className="shuiyuan-search-input">
            <Search size={14} aria-hidden="true" />
            <input
              aria-label="搜索水源话题"
              value={query}
              maxLength={200}
              placeholder="搜索话题、课程或关键词"
              onChange={(event) => reader.setQuery(event.target.value)}
            />
          </div>
          <Button
            className="shuiyuan-action"
            size="sm"
            type="submit"
            disabled={busy || !authorized || !query.trim()}
          >
            搜索
          </Button>
          <Button
            className="shuiyuan-action"
            size="sm"
            variant="outline"
            disabled={busy || !authorized}
            onClick={reader.showLatest}
          >
            最新话题
          </Button>
        </form>
      )}
      {busy && (
        <div className="shuiyuan-progress">
          <span>{connection ? "正在读取水源…" : "正在检查连接…"}</span>
          <Button
            className="shuiyuan-action"
            variant="ghost"
            size="sm"
            onClick={reader.cancel}
          >
            <X size={12} aria-hidden="true" />
            取消读取
          </Button>
        </div>
      )}
      <div
        className="shuiyuan-content"
        ref={viewport}
        aria-busy={busy}
        onScroll={(event) => {
          if (active)
            positions.current.set(viewKey, event.currentTarget.scrollTop);
        }}
      >
        {reading ? (
          <div className="shuiyuan-reading">
            <Button
              className="shuiyuan-action shuiyuan-back"
              size="sm"
              variant="ghost"
              onClick={reader.backToListing}
            >
              <ArrowLeft size={14} aria-hidden="true" />
              返回话题列表
            </Button>
            <h3>{reading.topic.title}</h3>
            <div className="shuiyuan-meta shuiyuan-topic-meta">
              <span>{reading.topic.author || "作者未提供"}</span>
              <SourceTime value={reading.topic.created_at} />
              {source(reading.topic.url, "原始主题")}
            </div>
            {reading.posts.map((post) => (
              <article className="shuiyuan-post" key={post.post_id}>
                <div className="shuiyuan-meta shuiyuan-post-meta">
                  <span className="shuiyuan-author">
                    {post.author || "作者未提供"}
                  </span>
                  <span>#{post.post_number}</span>
                  <SourceTime value={post.created_at} />
                  {source(post.url, "原始回复")}
                </div>
                <p className="shuiyuan-text">
                  {post.text || "这条回复没有可读取的文字，请查看原始回复。"}
                </p>
              </article>
            ))}
            {!reading.posts.length && (
              <p className="shuiyuan-empty">本次读取没有返回可见回复。</p>
            )}
            {(reading.has_more || reading.truncated) && (
              <p className="shuiyuan-range">
                当前只显示已读取部分，尚未读取全部回复。
              </p>
            )}
            {reading.next_offset != null && (
              <Button
                className="shuiyuan-action shuiyuan-more"
                size="sm"
                variant="outline"
                disabled={busy || !authorized}
                onClick={reader.loadMoreReplies}
              >
                读取更多回复
              </Button>
            )}
          </div>
        ) : listing ? (
          <div className="shuiyuan-topics">
            <div className="shuiyuan-list-heading">
              <span>
                {reader.appliedQuery
                  ? `“${reader.appliedQuery}”的搜索结果`
                  : "最新话题"}
              </span>
              <span>{listing.topics.length} 条已读取</span>
            </div>
            {!listing.topics.length && (
              <p className="shuiyuan-empty">本次查询未命中可见话题。</p>
            )}
            {listing.topics.map((topic) => (
              <article className="shuiyuan-topic" key={topic.topic_id}>
                <button
                  type="button"
                  className="shuiyuan-title"
                  disabled={busy || !authorized}
                  onClick={() => reader.loadTopic(topic)}
                >
                  {topic.title}
                </button>
                <div className="shuiyuan-meta">
                  <span className="shuiyuan-author">
                    {topic.excerpt_author || topic.author || "作者未提供"}
                  </span>
                  <SourceTime
                    value={topic.excerpt_created_at || topic.created_at}
                  />
                  <span>{topic.posts_count ?? "—"} 条帖子</span>
                  {source(topic.excerpt_url || topic.url, "原始链接")}
                </div>
                {topic.excerpt_created_at && (
                  <p className="shuiyuan-meta shuiyuan-match-time">
                    匹配回复时间：
                    <SourceTime value={topic.excerpt_created_at} /> ·
                    主题创建时间：
                    <SourceTime value={topic.created_at} />
                  </p>
                )}
                {topic.excerpt && (
                  <p className="shuiyuan-excerpt">{topic.excerpt}</p>
                )}
              </article>
            ))}
            {(listing.has_more || listing.truncated) && (
              <p className="shuiyuan-range">
                当前为部分查询结果，可按需要继续读取。
              </p>
            )}
            {listing.next_page != null && (
              <Button
                className="shuiyuan-action shuiyuan-more"
                size="sm"
                variant="outline"
                disabled={busy || !authorized}
                onClick={reader.loadMoreTopics}
              >
                读取更多话题
              </Button>
            )}
          </div>
        ) : busy ? (
          <div
            className="shuiyuan-loading"
            aria-label="内容加载中"
            aria-hidden="true"
          >
            <span />
            <span />
            <span />
          </div>
        ) : !error && authorized ? (
          <p className="shuiyuan-empty">搜索关键词，或查看最新话题。</p>
        ) : null}
        {queriedAt && (
          <p className="shuiyuan-query-time">
            查询时间：
            <SourceTime value={queriedAt} />
          </p>
        )}
      </div>
      <p className="shuiyuan-notice">社区观点仅供参考，请核对原始来源。</p>
    </section>
  );
}
