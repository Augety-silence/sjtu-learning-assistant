import { Button } from "@/components/ui/Button";
import type { CourseVideoItem, VideoSlidePage } from "@/components/VideosView";
import "@/v2/video-courseware.css";
import { ChevronLeft, ChevronRight, LoaderCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";

export function VideoCourseware({
  video,
  time,
  onLoad,
  onLoadImage,
  onSeek,
  onOpenPdf,
}: {
  video: CourseVideoItem;
  time: number;
  onLoad?: (
    video: CourseVideoItem,
  ) => Promise<{ status: string; message: string; pages: VideoSlidePage[] }>;
  onLoadImage?: (video: CourseVideoItem, index: number) => Promise<string>;
  onSeek: (seconds: number) => void;
  onOpenPdf?: () => void | Promise<void>;
}) {
  const [pages, setPages] = useState<VideoSlidePage[]>([]);
  const [status, setStatus] = useState("loading");
  const [message, setMessage] = useState("");
  const [pageIndex, setPageIndex] = useState(0);
  const [image, setImage] = useState("");
  const [imageError, setImageError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const cache = useRef(new Map<number, string>());
  const load = useRef(onLoad);
  load.current = onLoad;
  const loadImage = useRef(onLoadImage);
  loadImage.current = onLoadImage;
  useEffect(() => {
    let live = true;
    let retry: number | undefined;
    const timeout = window.setTimeout(() => {
      if (live) {
        live = false;
        setStatus("error");
        setMessage("课件读取超时，可重新读取。");
      }
    }, 20000);
    setStatus("loading");
    setImage("");
    cache.current.clear();
    if (!load.current) {
      setStatus("empty");
      setMessage("该录像没有可读取的课件。");
      window.clearTimeout(timeout);
    } else
      void load
        .current(video)
        .then((result) => {
          if (!live) return;
          window.clearTimeout(timeout);
          setPages(result.pages);
          setStatus(result.status);
          setMessage(result.message);
          if (result.status === "processing")
            retry = window.setTimeout(
              () => setAttempt((value) => value + 1),
              5000,
            );
        })
        .catch((reason) => {
          if (live) {
            window.clearTimeout(timeout);
            setStatus("error");
            setMessage(
              reason instanceof Error ? reason.message : "课件读取失败。",
            );
          }
        });
    return () => {
      live = false;
      window.clearTimeout(timeout);
      window.clearTimeout(retry);
    };
  }, [video, attempt]);
  const timed = pages
    .filter((page) => page.timeMs !== null)
    .sort((a, b) => (a.timeMs ?? 0) - (b.timeMs ?? 0));
  const active =
    timed.filter((page) => (page.timeMs ?? 0) <= time * 1000).at(-1) ??
    timed[0];
  const activeIndex = active
    ? pages.findIndex((page) => page.index === active.index)
    : 0;
  useEffect(() => {
    setPageIndex(Math.max(0, activeIndex));
  }, [activeIndex]);
  const page = pages[pageIndex];
  useEffect(() => {
    let live = true;
    setImageError("");
    setImage("");
    if (!page || !loadImage.current) return;
    const cached = cache.current.get(page.index);
    if (cached) {
      setImage(cached);
      return;
    }
    const timeout = window.setTimeout(() => {
      if (live) {
        live = false;
        setImageError("课件画面读取超时，请重新读取。");
      }
    }, 20000);
    void loadImage
      .current(video, page.index)
      .then((url) => {
        if (live) {
          window.clearTimeout(timeout);
          cache.current.set(page.index, url);
          setImage(url);
        }
      })
      .catch((reason) => {
        if (live) {
          window.clearTimeout(timeout);
          setImageError(
            reason instanceof Error ? reason.message : "无法读取课件画面。",
          );
        }
      });
    return () => {
      live = false;
      window.clearTimeout(timeout);
    };
  }, [video, page]);
  const select = (value: number) => {
    setPageIndex(value);
    const next = pages[value];
    if (next?.timeMs !== null && next?.timeMs !== undefined)
      onSeek(next.timeMs / 1000);
  };
  return (
    <section className="video-courseware" aria-label="录像课件">
      <div className="video-courseware-controls">
        <Button
          variant="ghost"
          size="sm"
          aria-label="上一页课件"
          disabled={pageIndex <= 0 || !pages.length}
          onClick={() => select(pageIndex - 1)}
        >
          <ChevronLeft size={16} />
        </Button>
        <label>
          页码
          <select
            aria-label="课件页码"
            value={pageIndex}
            disabled={!pages.length}
            onChange={(event) => select(Number(event.target.value))}
          >
            {pages.map((item, index) => (
              <option value={index} key={item.index}>
                第 {item.index + 1} 页 / {pages.length}
              </option>
            ))}
          </select>
        </label>
        <Button
          variant="ghost"
          size="sm"
          aria-label="下一页课件"
          disabled={pageIndex >= pages.length - 1}
          onClick={() => select(pageIndex + 1)}
        >
          <ChevronRight size={16} />
        </Button>
        {onOpenPdf && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              void Promise.resolve()
                .then(onOpenPdf)
                .catch((reason) =>
                  setImageError(
                    reason instanceof Error ? reason.message : "无法打开 PDF。",
                  ),
                );
            }}
          >
            打开课件 PDF
          </Button>
        )}
      </div>
      {status === "loading" || status === "processing" ? (
        <p role="status">
          <LoaderCircle className="video-courseware-spinner" size={16} />
          正在读取课件…
        </p>
      ) : status !== "ready" || !pages.length ? (
        <p role="status">{message || "该录像暂无课件。"}</p>
      ) : image ? (
        <img src={image} alt={`录像课件第 ${(page?.index ?? 0) + 1} 页`} />
      ) : imageError ? (
        <p role="alert">{imageError}</p>
      ) : (
        <p role="status">
          <LoaderCircle className="video-courseware-spinner" size={16} />
          正在读取课件画面…
        </p>
      )}
      {(status === "error" || imageError) && (
        <Button
          variant="ghost"
          size="sm"
          onClick={() => setAttempt((value) => value + 1)}
        >
          重新读取
        </Button>
      )}
    </section>
  );
}
