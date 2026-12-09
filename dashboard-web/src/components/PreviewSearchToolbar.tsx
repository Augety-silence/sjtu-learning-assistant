import { useSearchToolbarHost } from "@/components/SearchToolbarHost";
import "@/v2/content-search.css";
import { ChevronDown, ChevronUp, Eraser, Search } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export function PreviewSearchToolbar({
  query,
  onQuery,
  count,
  active,
  onActive,
  scanning = false,
}: {
  query: string;
  onQuery: (text: string) => void;
  count: number;
  active: number;
  onActive: (index: number) => void;
  scanning?: boolean;
}) {
  const host = useSearchToolbarHost();
  const input = useRef<HTMLInputElement>(null);
  const cursor = useRef({ query, index: active });
  const pendingQuery = useRef<string | null>(null);
  const [waitingQuery, setWaitingQuery] = useState<string | null>(null);
  useLayoutEffect(() => {
    cursor.current = {
      query,
      index: Math.min(Math.max(0, active), Math.max(0, count - 1)),
    };
    if (pendingQuery.current === query) {
      pendingQuery.current = null;
      setWaitingQuery(null);
    }
  }, [query, active, count, scanning]);
  const queryPending = waitingQuery !== null && waitingQuery !== query;
  const disabled = scanning || queryPending || !query.trim() || !count;
  const changeQuery = (value: string) => {
    pendingQuery.current = value;
    cursor.current = { query: value, index: 0 };
    setWaitingQuery(value === query ? null : value);
    onQuery(value);
    onActive(0);
  };
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "f") {
        event.preventDefault();
        input.current?.focus();
        input.current?.select();
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const next = (delta: number) => {
    if (
      disabled ||
      cursor.current.query !== query ||
      (pendingQuery.current !== null && pendingQuery.current !== query)
    )
      return;
    const index = (cursor.current.index + delta + count) % count;
    cursor.current = { query, index };
    // onActive 是数值回调；不依赖父组件完成下一次渲染才能继续定位。
    onActive(index);
  };
  const toolbar = (
    <div
      className={`content-search-bar preview-search-toolbar${host ? " content-search-bar--compact" : ""}`}
      aria-busy={scanning || queryPending}
    >
      <label className="content-search-field">
        <Search size={15} aria-hidden="true" />
        <input
          ref={input}
          type="search"
          value={query}
          aria-label="搜索文档正文"
          placeholder="搜索正文"
          onChange={(event) => changeQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.nativeEvent.isComposing) {
              event.preventDefault();
              next(event.shiftKey ? -1 : 1);
            }
            if (event.key === "Escape" && query) {
              event.preventDefault();
              event.stopPropagation();
              changeQuery("");
            }
          }}
        />
        {query && (
          <button
            type="button"
            className="content-search-clear"
            aria-label="清除搜索"
            title="清除搜索"
            onClick={() => {
              changeQuery("");
              input.current?.focus();
            }}
          >
            <Eraser size={14} />
          </button>
        )}
      </label>
      <span className="content-search-count" role="status" aria-live="polite">
        {scanning
          ? "正在扫描正文…"
          : queryPending
            ? "正在搜索…"
            : query
              ? `${count ? active + 1 : 0} / ${count}`
              : ""}
      </span>
      <button
        type="button"
        aria-label="上一个匹配"
        disabled={disabled}
        onClick={() => next(-1)}
      >
        <ChevronUp size={15} />
      </button>
      <button
        type="button"
        aria-label="下一个匹配"
        disabled={disabled}
        onClick={() => next(1)}
      >
        <ChevronDown size={15} />
      </button>
    </div>
  );
  return host ? createPortal(toolbar, host) : toolbar;
}
