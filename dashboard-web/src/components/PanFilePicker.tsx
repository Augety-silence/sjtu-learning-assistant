import {
  ChevronLeft,
  ChevronRight,
  Cloud,
  FileText,
  Folder,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ErrorState, LoadingState } from "@/components/States";
import { Button } from "@/components/ui/Button";
import { getPanFiles } from "@/lib/api";
import { formatSize } from "@/lib/format";
import type { PanItem, PanPage } from "@/lib/types";

function formatPanTime(raw: string | null | undefined): string {
  if (!raw) return "";
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${parsed.getFullYear()}-${pad(parsed.getMonth() + 1)}-${pad(parsed.getDate())} ${pad(parsed.getHours())}:${pad(parsed.getMinutes())}`;
}

export function PanFilePicker({
  onSelect,
  onClose,
  disabled = false,
}: {
  onSelect: (item: PanItem) => void;
  onClose?: () => void;
  disabled?: boolean;
}) {
  const [path, setPath] = useState("");
  const [pageNumber, setPageNumber] = useState(1);
  const [page, setPage] = useState<PanPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");

  const requestRef = useRef(0);
  const load = useCallback(async () => {
    const requestId = ++requestRef.current;
    setLoading(true);
    setError("");
    try {
      const nextPage = await getPanFiles(path, pageNumber);
      if (requestId === requestRef.current) {
        setPage(nextPage);
        setLoading(false);
      }
    } catch (reason) {
      if (requestId !== requestRef.current) return;
      setError(reason instanceof Error ? reason.message : "云盘目录读取失败");
      setLoading(false);
    }
  }, [pageNumber, path]);

  useEffect(() => void load(), [load]);

  const listRef = useRef<HTMLDivElement>(null);
  const restoreFocusRef = useRef(false);
  useEffect(() => {
    if (!loading && page && restoreFocusRef.current) {
      restoreFocusRef.current = false;
      if (listRef.current) {
        listRef.current.scrollTop = 0;
        listRef.current.focus({ preventScroll: true });
      }
    }
  }, [loading, page]);

  const segments = useMemo(() => path.split("/").filter(Boolean), [path]);

  const navigateTo = (nextPath: string) => {
    restoreFocusRef.current = true;
    setPath(nextPath);
    setPageNumber(1);
    setQuery("");
  };
  const openDirectory = (item: PanItem) => navigateTo(item.remote_path);
  const goUp = () => navigateTo(segments.slice(0, -1).join("/"));
  const changePage = (delta: number) => {
    restoreFocusRef.current = true;
    setPageNumber((value) => value + delta);
  };

  const visibleItems = useMemo(() => {
    if (!page) return [];
    const needle = query.trim().toLowerCase();
    if (!needle) return page.items;
    return page.items.filter((item) =>
      item.name.toLowerCase().includes(needle),
    );
  }, [page, query]);

  return (
    <section className="pan-picker" aria-label="交大云盘文件选择器">
      <header className="pan-picker-header">
        <div className="pan-picker-title">
          <Cloud size={15} aria-hidden="true" />
          <strong>交大云盘</strong>
        </div>
        <div className="pan-picker-header-actions">
          <label className="pan-search">
            <Search size={13} aria-hidden="true" />
            <input
              type="search"
              aria-label="筛选当前页文件"
              placeholder="筛选"
              value={query}
              disabled={disabled}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <button
            type="button"
            className="pan-picker-icon-btn"
            aria-label="刷新目录"
            title="刷新当前目录"
            disabled={disabled || loading}
            onClick={() => void load()}
          >
            <RefreshCw
              size={14}
              className={loading ? "pan-spin" : undefined}
              aria-hidden="true"
            />
          </button>
          {onClose && (
            <button
              type="button"
              className="pan-picker-icon-btn"
              aria-label="收起云盘选择器"
              title="收起"
              onClick={onClose}
            >
              <X size={15} aria-hidden="true" />
            </button>
          )}
        </div>
      </header>

      <div className="pan-toolbar">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!path || disabled}
          onClick={goUp}
        >
          <ChevronLeft size={14} aria-hidden="true" />
          上一级
        </Button>
        <nav className="pan-breadcrumbs" aria-label="云盘当前路径">
          <button
            type="button"
            className="pan-crumb"
            disabled={!path || disabled}
            onClick={() => navigateTo("")}
          >
            根目录
          </button>
          {segments.map((segment, index) => {
            const target = segments.slice(0, index + 1).join("/");
            const isCurrent = index === segments.length - 1;
            return (
              <span key={target} className="pan-crumb-item">
                <ChevronRight size={12} aria-hidden="true" />
                <button
                  type="button"
                  className="pan-crumb"
                  aria-current={isCurrent ? "location" : undefined}
                  disabled={isCurrent || disabled}
                  title={segment}
                  onClick={() => navigateTo(target)}
                >
                  {segment}
                </button>
              </span>
            );
          })}
        </nav>
      </div>

      <div className="pan-body" data-loading={loading ? "true" : "false"}>
        {error ? (
          <div className="pan-state-wrap">
            <ErrorState message={error} retry={() => void load()} />
          </div>
        ) : page === null ? (
          <div className="pan-state-wrap">
            <LoadingState />
          </div>
        ) : (
          <div
            ref={listRef}
            className="pan-list"
            role="list"
            aria-label="云盘文件"
            aria-busy={loading}
            tabIndex={-1}
          >
            {visibleItems.length === 0 && (
              <p className="finder-empty pan-empty">
                {query.trim() ? "当前页没有匹配的文件" : "此目录为空"}
              </p>
            )}
            {visibleItems.map((item) => {
              const formattedTime = formatPanTime(item.modified_at);
              return (
                <div
                  role="listitem"
                  key={item.remote_path}
                  className="pan-listitem"
                >
                  <button
                    type="button"
                    className="pan-row"
                    data-kind={item.is_directory ? "directory" : "file"}
                    disabled={disabled || loading}
                    onClick={() =>
                      item.is_directory ? openDirectory(item) : onSelect(item)
                    }
                  >
                    <span className="pan-row-icon" aria-hidden="true">
                      {item.is_directory ? (
                        <Folder size={15} />
                      ) : (
                        <FileText size={15} />
                      )}
                    </span>
                    <span className="pan-row-copy">
                      <span className="pan-row-name" title={item.name}>
                        {item.name}
                      </span>
                      <span className="pan-row-meta">
                        <small>
                          {item.is_directory
                            ? "文件夹"
                            : item.size === null
                              ? "—"
                              : formatSize(item.size)}
                        </small>
                        {formattedTime && (
                          <small title={item.modified_at ?? undefined}>
                            {formattedTime}
                          </small>
                        )}
                      </span>
                    </span>
                    <span className="pan-row-trailing" aria-hidden="true">
                      {item.is_directory ? (
                        <ChevronRight size={15} />
                      ) : (
                        <span className="pan-row-select-hint">选择</span>
                      )}
                    </span>
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="pan-pagination" aria-label="分页">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={pageNumber === 1 || disabled || loading || page === null}
          onClick={() => changePage(-1)}
        >
          上一页
        </Button>
        <span className="pan-pagination-info">
          {page ? `第 ${pageNumber} 页 · 共 ${page.total} 项` : "正在读取…"}
        </span>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!page?.has_more || disabled || loading}
          onClick={() => changePage(1)}
        >
          下一页
          <ChevronRight size={14} aria-hidden="true" />
        </Button>
      </div>
    </section>
  );
}
