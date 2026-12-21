import { ChevronLeft, ChevronRight, File, Folder } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorState, LoadingState } from "@/components/States";
import { Button } from "@/components/ui/Button";
import { getPanFiles } from "@/lib/api";
import { formatSize } from "@/lib/format";
import type { PanItem, PanPage } from "@/lib/types";

export function PanFilePicker({
  onSelect,
  disabled = false,
}: {
  onSelect: (item: PanItem) => void;
  disabled?: boolean;
}) {
  const [path, setPath] = useState("");
  const [pageNumber, setPageNumber] = useState(1);
  const [page, setPage] = useState<PanPage | null>(null);
  const [error, setError] = useState("");

  const requestRef = useRef(0);
  const load = useCallback(async () => {
    const requestId = ++requestRef.current;
    setPage(null);
    setError("");
    try {
      const nextPage = await getPanFiles(path, pageNumber);
      if (requestId === requestRef.current) setPage(nextPage);
    } catch (reason) {
      if (requestId !== requestRef.current) return;
      setError(reason instanceof Error ? reason.message : "云盘目录读取失败");
    }
  }, [pageNumber, path]);

  useEffect(() => void load(), [load]);

  // Navigation replaces the list with a loading state, unmounting the focused
  // button; move focus to the refreshed list so keyboard users are not dropped
  // to <body> (WCAG 2.4.3).
  const listRef = useRef<HTMLDivElement>(null);
  const restoreFocusRef = useRef(false);
  useEffect(() => {
    if (page && restoreFocusRef.current) {
      restoreFocusRef.current = false;
      listRef.current?.focus();
    }
  }, [page]);

  const openDirectory = (item: PanItem) => {
    restoreFocusRef.current = true;
    setPath(item.remote_path);
    setPageNumber(1);
  };
  const goUp = () => {
    restoreFocusRef.current = true;
    setPath(path.split("/").slice(0, -1).join("/"));
    setPageNumber(1);
  };
  const changePage = (delta: number) => {
    restoreFocusRef.current = true;
    setPageNumber((value) => value + delta);
  };

  return (
    <section className="pan-picker" aria-label="交大云盘文件选择器">
      <div className="pan-toolbar">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!path || disabled}
          onClick={goUp}
        >
          <ChevronLeft aria-hidden="true" />
          上一级
        </Button>
        <span title={path || "根目录"}>{path || "根目录"}</span>
      </div>
      {error ? (
        <ErrorState message={error} retry={() => void load()} />
      ) : page === null ? (
        <LoadingState />
      ) : (
        <>
          <div
            ref={listRef}
            className="pan-list"
            role="list"
            aria-label="云盘文件"
            tabIndex={-1}
          >
            {page.items.length === 0 && (
              <p className="finder-empty">此目录为空</p>
            )}
            {page.items.map((item) => (
              <div role="listitem" key={item.remote_path}>
                <button
                  type="button"
                  className="pan-row"
                  disabled={disabled}
                  onClick={() =>
                    item.is_directory ? openDirectory(item) : onSelect(item)
                  }
                >
                  {item.is_directory ? (
                    <Folder aria-hidden="true" />
                  ) : (
                    <File aria-hidden="true" />
                  )}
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
                      {item.modified_at && <small>{item.modified_at}</small>}
                    </span>
                  </span>
                </button>
              </div>
            ))}
          </div>
          <div className="pan-pagination" aria-label="分页">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={pageNumber === 1 || disabled}
              onClick={() => changePage(-1)}
            >
              上一页
            </Button>
            <span>
              第 {pageNumber} 页 · 共 {page.total} 项
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={!page.has_more || disabled}
              onClick={() => changePage(1)}
            >
              下一页
              <ChevronRight aria-hidden="true" />
            </Button>
          </div>
        </>
      )}
    </section>
  );
}
