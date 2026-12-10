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
import { GalleryResults } from "./GalleryResults";
import { GallerySearch } from "./GallerySearch";
import { galleryTargetBox, watchGalleryClicks } from "./galleryClickEffects";
import {
  moveGalleryPointer,
  watchGalleryVisibility,
} from "./galleryPointerMotion";
import { filterGalleryScenes } from "./gallerySearchModel";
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
    __SJTU_GALLERY_SCENE__?: { id?: string; view?: string; scenario?: string };
    __SJTU_GALLERY__?: {
      scenes: GalleryScene[];
      select: (id: string, options?: { reveal?: boolean }) => void;
      run: (
        id?: string,
        speed?: number,
        options?: { stepIndices?: number[] },
      ) => Promise<StepEvidence[]>;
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
  const pointer = useRef<HTMLSpanElement>(null);
  const pulseTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [width, setWidth] = useState(1280);
  const [scale, setScale] = useState(1);
  const [replay, setReplay] = useState(0);
  const [results, setResults] = useState<StepEvidence[]>([]);
  const [playing, setPlaying] = useState(false);
  const [pauseReason, setPauseReason] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [navigationDocument, setNavigationDocument] = useState<Document | null>(
    null,
  );
  const [failure, setFailure] = useState<string | null>(null);
  const frame = useRef<HTMLIFrameElement>(null),
    stage = useRef<HTMLDivElement>(null);
  const controller = useRef<AbortController | null>(null),
    current = useRef(selected),
    loaded = useRef(false);
  const evidence = useRef<StepEvidence[]>([]);
  const workspace = useRef<HTMLElement>(null);
  const revealWorkspace = useRef<{ id: string } | null>(null);
  const allowAutomaticReveal = useRef(true);
  current.current = selected;
  const pause = useCallback(() => {
    controller.current?.abort();
    controller.current = null;
    setPlaying(false);
    if (pointer.current) pointer.current.style.opacity = "0";
    setPulse(null);
    if (pulseTimer.current) clearTimeout(pulseTimer.current);
  }, []);
  const select = useCallback(
    (id: string, options?: { reveal?: boolean }) => {
      const scene = galleryScenes.find((s) => s.id === id);
      if (!scene) return;
      allowAutomaticReveal.current = options?.reveal !== false;
      revealWorkspace.current = allowAutomaticReveal.current
        ? { id: scene.id }
        : null;
      pause();
      setPauseReason(null);
      if (pointer.current)
        pointer.current.style.transform = "translate3d(28px,30px,0)";
      loaded.current = false;
      setReady(false);
      setNavigationDocument(null);
      setFailure(null);
      setResults([]);
      evidence.current = [];
      setSelected(scene);
      setReplay((n) => n + 1);
    },
    [pause],
  );
  // 高频切换先让预览就位，内容仍沿用渐显；不移动目录焦点或内部阅读位置。
  useEffect(() => {
    const request = revealWorkspace.current;
    if (!request) return;
    let currentDocument: Document | null | undefined;
    try {
      currentDocument = frame.current?.contentDocument;
    } catch {
      /* 错误由当前启动检测显示。 */
    }
    if (
      !request ||
      (!failure &&
        (!ready || !currentDocument || navigationDocument !== currentDocument))
    )
      return;
    let settled = 0;
    const pending = requestAnimationFrame(() => {
      settled = requestAnimationFrame(() => {
        if (
          revealWorkspace.current !== request ||
          current.current.id !== request.id
        )
          return;
        try {
          if (!failure && frame.current?.contentDocument !== currentDocument)
            return;
        } catch {
          return;
        }
        workspace.current?.scrollIntoView?.({
          block: "start",
          behavior: "instant",
        });
        if (revealWorkspace.current === request) revealWorkspace.current = null;
      });
    });
    return () => {
      cancelAnimationFrame(pending);
      cancelAnimationFrame(settled);
    };
  }, [ready, failure, navigationDocument, selected.id, replay]);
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
    async (id?: string, speed = 1, options?: { stepIndices?: number[] }) => {
      pause();
      setPauseReason(null);
      if (document.visibilityState === "hidden") {
        setPauseReason("窗口在后台，演示已暂停；回到窗口后可重置演示");
        return [];
      }
      const cancel = new AbortController();
      controller.current = cancel;
      const scene = id
        ? galleryScenes.find((s) => s.id === id)
        : current.current;
      if (!scene) {
        controller.current = null;
        return [];
      }
      const indices = options?.stepIndices;
      if (
        indices !== undefined &&
        (!Array.isArray(indices) ||
          indices.some(
            (index, position) =>
              !Number.isInteger(index) ||
              index < 0 ||
              index >= scene.steps.length ||
              (position > 0 && index <= indices[position - 1]),
          ))
      ) {
        const failed: StepEvidence[] = [
          {
            label: "选择演示流程",
            status: "failed",
            detail: "演示步骤计划无效，请重新打开当前流程",
          },
        ];
        controller.current = null;
        setPlaying(false);
        setResults(failed);
        evidence.current = failed;
        return failed;
      }
      const chosenSteps =
        indices === undefined
          ? scene.steps
          : indices.map((index) => scene.steps[index]);
      if (scene.id !== current.current.id) {
        revealWorkspace.current = { id: scene.id };
        flushSync(() => {
          loaded.current = false;
          setReady(false);
          setNavigationDocument(null);
          setFailure(null);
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
        for (const step of chosenSteps) {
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
            async (target) => {
              if (!target) return;
              const host = frame.current;
              if (!host || !pointer.current) return;
              await moveGalleryPointer(
                pointer.current,
                galleryTargetBox(target, host),
                cancel.signal,
                Math.max(0.05, speed),
                window.matchMedia("(prefers-reduced-motion: reduce)").matches,
              );
            },
            Math.max(0.05, speed),
            8000,
            {
              typeCharacters: true,
              containScroll: !allowAutomaticReveal.current,
              reducedMotion: window.matchMedia(
                "(prefers-reduced-motion: reduce)",
              ).matches,
            },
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
          if (pointer.current) pointer.current.style.opacity = "0";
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
  useEffect(
    () =>
      watchGalleryVisibility(document, () => {
        if (!controller.current) return;
        pause();
        setPauseReason("窗口在后台，演示已暂停；回到窗口后可重置演示");
      }),
    [pause],
  );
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
    const host = frame.current;
    let live = true;
    let align = 0;
    const cleanup = watchGalleryClicks(
      host,
      (box, label) => {
        if (pulseTimer.current) clearTimeout(pulseTimer.current);
        setPulse({
          x: box.x + box.w / 2,
          y: box.y + box.h / 2,
          label,
          key: Date.now(),
        });
        pulseTimer.current = setTimeout(() => setPulse(null), 850);
      },
      () => {
        cancelAnimationFrame(align);
        align = requestAnimationFrame(() => {
          if (!live || frame.current !== host || !allowAutomaticReveal.current)
            return;
          const box = host.getBoundingClientRect();
          if (box.top < 0 || box.bottom > window.innerHeight)
            host.scrollIntoView?.({ block: "start", behavior: "instant" });
        });
      },
    );
    return () => {
      live = false;
      cancelAnimationFrame(align);
      cleanup();
      if (pulseTimer.current) clearTimeout(pulseTimer.current);
    };
  }, [ready, selected, replay]);
  const filtered = filterGalleryScenes(galleryScenes, query);
  return (
    <main className="gallery">
      <GalleryHeader
        offline={Boolean(window.__SJTU_GALLERY_DOCUMENTS__)}
        onSelect={select}
      />
      <div className="gallery-layout">
        <aside className="gallery-directory" aria-label="演示目录">
          <GallerySearch
            scenes={galleryScenes}
            query={query}
            onQueryChange={setQuery}
            selectedId={selected.id}
            onSelect={select}
          />
          {Array.from(
            new Set(galleryScenes.map((scene) => scene.category)),
          ).map((category) => (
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
        <section
          className="gallery-workspace"
          ref={workspace}
          style={{ scrollMarginTop: 16 }}
        >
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
                    data-ready={ready}
                    onLoad={(event) => {
                      if (event.currentTarget !== frame.current) return;
                      try {
                        const document = event.currentTarget.contentDocument;
                        if (document?.readyState === "complete")
                          setNavigationDocument(document);
                      } catch {
                        setFailure("当前页面来源无法访问，请重新打开页面");
                      }
                    }}
                    style={{ width, height: 900, border: 0, display: "block" }}
                    title={selected.name + " · 实际交互"}
                    src={inline ? undefined : src}
                    srcDoc={inline ? src : undefined}
                    sandbox="allow-scripts allow-same-origin allow-forms allow-downloads"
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
                <span
                  ref={pointer}
                  className="gallery-moving-pointer"
                  aria-hidden="true"
                >
                  <MousePointer2 size={25} fill="currentColor" />
                </span>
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
                : pauseReason
                  ? pauseReason
                  : failure
                    ? "页面打开失败"
                    : ready
                      ? "可直接点击窗口体验"
                      : "正在打开页面…"}
            </span>
          </div>
          <GalleryResults scene={selected} results={results} />
        </section>
      </div>
    </main>
  );
}
const root = document.getElementById("root");
if (root) createRoot(root).render(<ProductGallery />);
