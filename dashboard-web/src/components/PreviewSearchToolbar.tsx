import { ChevronDown, ChevronUp, Eraser, Search } from "lucide-react";
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { useSearchToolbarHost } from "@/components/SearchToolbarHost";
import "@/v2/content-search.css";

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
  const next = (delta: number) =>
    count && onActive((active + delta + count) % count);
  const toolbar = (
    <div
      className={`content-search-bar preview-search-toolbar${host ? " content-search-bar--compact" : ""}`}
    >
      <label className="content-search-field">
        <Search size={15} aria-hidden="true" />
        <input
          ref={input}
          type="search"
          value={query}
          aria-label="搜索文档正文"
          placeholder="搜索正文"
          onChange={(event) => {
            onQuery(event.target.value);
            onActive(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.nativeEvent.isComposing) {
              event.preventDefault();
              next(event.shiftKey ? -1 : 1);
            }
            if (event.key === "Escape" && query) {
              event.preventDefault();
              event.stopPropagation();
              onQuery("");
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
              onQuery("");
              onActive(0);
              input.current?.focus();
            }}
          >
            <Eraser size={14} />
          </button>
        )}
      </label>
      <span className="content-search-count" role="status" aria-live="polite">
        {query
          ? `${count ? active + 1 : 0} / ${count}${scanning ? "…" : ""}`
          : ""}
      </span>
      <button
        type="button"
        aria-label="上一个匹配"
        disabled={!count}
        onClick={() => next(-1)}
      >
        <ChevronUp size={15} />
      </button>
      <button
        type="button"
        aria-label="下一个匹配"
        disabled={!count}
        onClick={() => next(1)}
      >
        <ChevronDown size={15} />
      </button>
    </div>
  );
  return host ? createPortal(toolbar, host) : toolbar;
}
