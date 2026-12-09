import {
  galleryFrameEvidence,
  galleryHostEvidence,
  useGalleryFrameSource,
} from "./galleryFrameSource";

export {
  galleryFrameEvidence,
  galleryHostEvidence,
  useGalleryFrameSource,
} from "./galleryFrameSource";

import { MousePointer2, Pause, Play, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { GalleryHeader } from "./GalleryHeader";
import { galleryTargetBox, watchGalleryClicks } from "./galleryClickEffects";
import {
  pageEvidence,
  playGalleryStep,
  type StepEvidence,
  waitForGalleryReady,
} from "./productGalleryPlayback";
import { type GalleryScene, galleryScenes } from "./productGalleryScenes";
import "./galleryDiagnostics";
import "./ProductGallery.css";

// document.write 的解析器可丢失 <html> 属性；入口必须启用当前 UI 的样式作用域。
document.documentElement.dataset.uiRelease = "2";

declare global {
  interface Window {
    __SJTU_GALLERY_DOCUMENTS__?: Record<string, string>;
    __SJTU_GALLERY_SCENE__?: { view?: string; scenario?: string };
    __SJTU_GALLERY__?: {
      scenes: GalleryScene[];
      select: (id: string) => void;
      run: (id?: string, speed?: number) => Promise<StepEvidence[]>;
      pause: () => void;
      snapshot: () => unknown;
    };
  }
}
export function ProductGallery() {
  const [selected, setSelected] = useState(galleryScenes[0]);
  const [query, setQuery] = useState("");
  const [pulse, setPulse] = useState<{
    x: number;
    y: number;
    label: string;
    key: number;
  } | null>(null);
  const pulseTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [width, setWidth] = useState(1280);
  const [scale, setScale] = useState(1);
  const [replay, setReplay] = useState(0);
  const [results, setResults] = useState<StepEvidence[]>([]);
  const [playing, setPlaying] = useState(false);
  const [ready, setReady] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [highlight, setHighlight] = useState<{
    x: number;
    y: number;
    w: number;
    h: number;
  } | null>(null);
  const frame = useRef<HTMLIFrameElement>(null),
    stage = useRef<HTMLDivElement>(null);
  const controller = useRef<AbortController | null>(null),
    current = useRef(selected),
    loaded = useRef(false);
  const evidence = useRef<StepEvidence[]>([]);
  current.current = selected;
  const pause = useCallback(() => {
    controller.current?.abort();
    controller.current = null;
    setPlaying(false);
    setHighlight(null);
    setPulse(null);
    if (pulseTimer.current) clearTimeout(pulseTimer.current);
  }, []);
  const select = useCallback(
    (id: string) => {
      const scene = galleryScenes.find((s) => s.id === id);
      if (!scene) return;
      pause();
      loaded.current = false;
      setReady(false);
      setResults([]);
      evidence.current = [];
      setSelected(scene);
      setReplay((n) => n + 1);
    },
    [pause],
  );
  useEffect(() => {
    const host = stage.current;
    if (!host) return;
    const resize = () => setScale(Math.min(1, (host.clientWidth - 2) / width));
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    return () => observer.disconnect();
  }, [width]);
  const run = useCallback(
    async (id?: string, speed = 1) => {
      pause();
      const cancel = new AbortController();
      controller.current = cancel;
      const scene = id
        ? galleryScenes.find((s) => s.id === id)
        : current.current;
      if (!scene) return [];
      if (scene.id !== current.current.id) {
        flushSync(() => {
          loaded.current = false;
          setReady(false);
          setResults([]);
          evidence.current = [];
          current.current = scene;
          setSelected(scene);
          setReplay((n) => n + 1);
        });
      }
      const records: StepEvidence[] = [];
      try {
        await waitForGalleryReady(
          () => loaded.current && current.current.id === scene.id,
          cancel.signal,
        );
      } catch (error) {
        if (!(error instanceof DOMException && error.name === "AbortError")) {
          records.push({
            label: "打开页面",
            status: "failed",
            detail: String(error),
          });
          setResults([...records]);
          evidence.current = [...records];
        }
        if (controller.current === cancel) {
          controller.current = null;
          setPlaying(false);
        }
        return records;
      }
      const doc = frame.current?.contentDocument;
      if (
        !doc ||
        cancel.signal.aborted ||
        current.current.id !== scene.id ||
        controller.current !== cancel
      )
        return records;
      setPlaying(true);
      setResults([]);
      evidence.current = records;
      try {
        for (const step of scene.steps) {
          if (
            cancel.signal.aborted ||
            current.current.id !== scene.id ||
            controller.current !== cancel
          )
            break;
          setResults([
            ...records,
            {
              label: step.label,
              status: "running",
              detail: "正在实际页面执行",
            },
          ]);
          const result = await playGalleryStep(
            doc,
            step,
            cancel.signal,
            (target) => {
              if (!target) {
                setHighlight(null);
                return;
              }
              if (frame.current)
                setHighlight(galleryTargetBox(target, frame.current));
            },
            Math.max(0.05, speed),
          );
          if (
            cancel.signal.aborted ||
            current.current.id !== scene.id ||
            controller.current !== cancel
          )
            break;
          records.push(result);
          setResults([...records]);
          evidence.current = [...records];
          if (result.status === "failed") break;
        }
      } catch (error) {
        if (!(error instanceof DOMException && error.name === "AbortError")) {
          records.push({
            label: "播放",
            status: "failed",
            detail: String(error),
          });
          setResults([...records]);
        }
      } finally {
        if (controller.current === cancel) {
          controller.current = null;
          setPlaying(false);
          setHighlight(null);
        }
      }
      return records;
    },
    [pause, select],
  );
  useEffect(() => {
    window.__SJTU_GALLERY__ = {
      scenes: galleryScenes,
      select,
      run,
      pause,
      snapshot: () => ({
        id: current.current.id,
        ready: loaded.current,
        host: galleryHostEvidence(document),
        steps: evidence.current,
        page: (() => {
          try {
            const doc = frame.current?.contentDocument;
            return doc ? pageEvidence(doc) : null;
          } catch {
            return { errors: ["无法访问当前页面来源，请重新打开"] };
          }
        })(),
      }),
    };
    return () => {
      pause();
      delete window.__SJTU_GALLERY__;
    };
  }, [run, pause, select]);
  const src = useGalleryFrameSource(selected, replay);
  const inline =
    Boolean(window.__SJTU_GALLERY_DOCUMENTS__) &&
    window.location.protocol === "file:";
  useEffect(() => {
    const cancel = new AbortController();
    loaded.current = false;
    setReady(false);
    setFailure(null);
    if (!src) {
      if (
        window.__SJTU_GALLERY_DOCUMENTS__ &&
        !window.__SJTU_GALLERY_DOCUMENTS__[selected.path]
      )
        setFailure("离线页面缺失，请重新导出或重播");
      return () => cancel.abort();
    }
    let state: { ready: boolean; error?: string } = { ready: false };
    void waitForGalleryReady(() => {
      try {
        state = galleryFrameEvidence(frame.current?.contentDocument || null);
      } catch {
        state = { ready: false, error: "当前页面来源无法访问，请重新打开页面" };
      }
      return state.ready || Boolean(state.error);
    }, cancel.signal)
      .then(() => {
        if (cancel.signal.aborted) return;
        if (state.error) setFailure(state.error);
        else {
          loaded.current = true;
          setReady(true);
        }
      })
      .catch((error: unknown) => {
        if (!cancel.signal.aborted)
          setFailure(error instanceof Error ? error.message : String(error));
      });
    return () => cancel.abort();
  }, [src, selected, replay]);
  useEffect(() => {
    if (!ready || !frame.current) return;
    const cleanup = watchGalleryClicks(frame.current, (box, label) => {
      if (pulseTimer.current) clearTimeout(pulseTimer.current);
      setPulse({
        x: box.x + box.w / 2,
        y: box.y + box.h / 2,
        label,
        key: Date.now(),
      });
      pulseTimer.current = setTimeout(() => setPulse(null), 850);
    });
    return () => {
      cleanup();
      if (pulseTimer.current) clearTimeout(pulseTimer.current);
    };
  }, [ready, selected, replay]);
  const filtered = galleryScenes.filter((s) =>
    (s.name + " " + s.description + " " + s.path).includes(query),
  );
  return (
    <main className="gallery">
      <GalleryHeader
        offline={Boolean(window.__SJTU_GALLERY_DOCUMENTS__)}
        onSelect={select}
      />
      <div className="gallery-layout">
        <aside className="gallery-directory">
          <label htmlFor="gallery-search">查找页面</label>
          <input
            id="gallery-search"
            type="search"
            placeholder="消息、社区、字幕、MCP…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {!filtered.length && (
            <p className="gallery-search-empty" role="status">
              没有匹配页面，清空关键词后重试。
            </p>
          )}
          {["完整产品", "反馈状态", "专项仿真"].map((category) => (
            <section key={category}>
              <h2>{category}</h2>
              {filtered
                .filter((s) => s.category === category)
                .map((scene) => (
                  <button
                    key={scene.id}
                    aria-current={selected.id === scene.id ? "page" : undefined}
                    onClick={() => select(scene.id)}
                  >
                    <span>{scene.name}</span>
                    <small>
                      {String(galleryScenes.indexOf(scene) + 1).padStart(
                        2,
                        "0",
                      )}
                    </small>
                  </button>
                ))}
            </section>
          ))}
        </aside>
        <section className="gallery-workspace">
          <div className="gallery-toolbar">
            <div>
              <h2>{selected.name}</h2>
              <p>{selected.description}</p>
            </div>
            <label>
              视口
              <select
                value={width}
                onChange={(e) => setWidth(Number(e.target.value))}
              >
                <option value={1440}>1440 px</option>
                <option value={1280}>1280 px</option>
                <option value={1024}>1024 px</option>
                <option value={768}>768 px</option>
                <option value={390}>390 px</option>
              </select>
            </label>
          </div>
          <div
            className="gallery-stage"
            ref={stage}
            style={{ height: Math.min(760, Math.round(900 * scale)) }}
          >
            {!ready && (
              <div className="gallery-stage-feedback">
                {failure ? (
                  <div className="gallery-failure" role="alert">
                    <strong>当前页面未能显示</strong>
                    <span>{failure}</span>
                    <code>{selected.path}</code>
                    <button onClick={() => select(selected.id)}>
                      重新打开当前页面
                    </button>
                  </div>
                ) : (
                  <div className="gallery-loading" role="status">
                    <strong>正在打开页面…</strong>
                    <span>{selected.name}</span>
                  </div>
                )}
              </div>
            )}
            <div
              className="gallery-extent"
              style={{
                width: Math.round(width * scale),
                height: Math.round(900 * scale),
              }}
            >
              <div
                className="gallery-viewport"
                style={{
                  width,
                  height: 900,
                  transform: "scale(" + scale + ")",
                }}
              >
                {src && (
                  <iframe
                    key={selected.id + replay}
                    ref={frame}
                    className="gallery-frame"
                    style={{ width, height: 900, border: 0, display: "block" }}
                    title={selected.name + " · 实际交互"}
                    src={inline ? undefined : src}
                    srcDoc={inline ? src : undefined}
                    sandbox="allow-scripts allow-same-origin allow-forms"
                  />
                )}
                {pulse && (
                  <div
                    key={pulse.key}
                    className="gallery-click-pulse"
                    style={{ left: pulse.x, top: pulse.y }}
                  >
                    <i />
                    <span>{pulse.label}</span>
                  </div>
                )}
                {highlight && (
                  <div
                    className="gallery-pointer"
                    style={{
                      left: highlight.x,
                      top: highlight.y,
                      width: highlight.w,
                      height: highlight.h,
                    }}
                  >
                    <MousePointer2
                      className="gallery-cursor"
                      size={25}
                      fill="currentColor"
                    />
                  </div>
                )}
              </div>
            </div>
          </div>
          <div className="gallery-playback">
            <button
              className="gallery-primary"
              disabled={!ready || playing}
              onClick={() => void run()}
            >
              <Play size={15} fill="currentColor" /> 自动演示
            </button>
            <button disabled={!playing} onClick={pause}>
              <Pause size={15} /> 暂停
            </button>
            <button onClick={() => select(selected.id)}>
              <RotateCcw size={15} /> 重置
            </button>
            <span>
              {playing
                ? "实际点击与输入中"
                : failure
                  ? "页面打开失败"
                  : ready
                    ? "可直接点击窗口体验"
                    : "正在打开页面…"}
            </span>
          </div>
          <ol className="gallery-steps">
            {selected.steps.map((step, index) => (
              <li
                key={step.label}
                data-status={results[index]?.status || "pending"}
              >
                <span className="gallery-step-index">
                  {results[index]?.status === "passed"
                    ? "✓"
                    : results[index]?.status === "failed"
                      ? "!"
                      : index + 1}
                </span>
                <div>
                  <strong>{step.label}</strong>
                  <p>
                    {results[index]?.detail ||
                      "点击自动演示，或在页面中直接操作"}
                  </p>
                  {results[index]?.before && (
                    <div className="gallery-step-change">
                      <span>操作前</span>
                      <p>{results[index].before}</p>
                    </div>
                  )}
                  {results[index]?.after && (
                    <div className="gallery-step-change gallery-step-after">
                      <span>操作后</span>
                      <p>{results[index].after}</p>
                    </div>
                  )}
                </div>
              </li>
            ))}
          </ol>
          <footer className="gallery-source">
            当前页面：<code>{selected.path}</code>
            {selected.view && (
              <span>
                {" "}
                · {selected.view} / {selected.scenario}
              </span>
            )}
            <p>
              本机课程与资料标题来自只读缓存节选；AI输出、媒体正文和操作结果为明确标注的仿真。演示操作在隔离环境内执行，支持系统“减少动态效果”。
            </p>
          </footer>
        </section>
      </div>
    </main>
  );
}
const root = document.getElementById("root");
if (root) createRoot(root).render(<ProductGallery />);
