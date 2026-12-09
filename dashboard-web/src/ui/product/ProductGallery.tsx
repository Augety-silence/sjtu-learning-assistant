import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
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
function sourceDocument(scene: GalleryScene) {
  const doc = window.__SJTU_GALLERY_DOCUMENTS__?.[scene.path];
  if (!doc) return undefined;
  const setup =
    "<script>window.__SJTU_GALLERY_SCENE__=" +
    JSON.stringify({ view: scene.view, scenario: scene.scenario }) +
    ";<" +
    "/script>";
  return doc.replace("<head>", "<head>" + setup);
}
/** file 文档使用继承宿主来源的 srcdoc；HTTP 离线实例独占并释放 Blob URL。 */
export function useGalleryFrameSource(scene: GalleryScene, replay: number) {
  const offline = Boolean(window.__SJTU_GALLERY_DOCUMENTS__);
  const inline = offline && window.location.protocol === "file:";
  const key = scene.id + ":" + replay;
  const [loadedSource, setLoadedSource] = useState<{
    key: string;
    url: string;
  } | null>(null);
  useEffect(() => {
    if (!offline || inline) return;
    const html = sourceDocument(scene);
    if (!html) {
      setLoadedSource(null);
      return;
    }
    const url = URL.createObjectURL(
      new Blob([html], { type: "text/html;charset=utf-8" }),
    );
    setLoadedSource({ key, url });
    let released = false;
    const release = () => {
      if (!released) URL.revokeObjectURL(url);
      released = true;
    };
    window.addEventListener("unload", release, { once: true });
    return () => {
      window.removeEventListener("unload", release);
      release();
    };
  }, [scene, replay, offline, inline, key]);
  if (inline) return sourceDocument(scene) || null;
  if (offline) return loadedSource?.key === key ? loadedSource.url : null;
  return (
    "../../" +
    scene.path +
    (scene.view ? "?view=" + scene.view + "&scenario=" + scene.scenario : "")
  );
}
export function galleryHostEvidence(doc: Document) {
  const gallery = doc.querySelector(".gallery");
  const layout = doc.querySelector(".gallery-layout");
  return {
    release: doc.documentElement.dataset.uiRelease,
    layoutDisplay: layout
      ? doc.defaultView?.getComputedStyle(layout).display
      : "",
    padding: gallery ? doc.defaultView?.getComputedStyle(gallery).padding : "",
    width: gallery?.getBoundingClientRect().width || 0,
    errors: [...(doc.defaultView?.__SJTU_GALLERY_ERRORS__ || [])],
  };
}
/** 启动验收检查实际可见内容和样式，空白 onLoad 或未启动的嵌套页不会通过。 */
export function galleryFrameEvidence(
  doc: Document | null,
  depth = 0,
): { ready: boolean; error?: string } {
  if (!doc?.defaultView || !doc.documentElement || !doc.body || depth > 3)
    return { ready: false };
  const errors = doc.defaultView.__SJTU_GALLERY_ERRORS__ || [];
  if (errors.length)
    return { ready: false, error: errors.join("；").slice(0, 500) };
  if (doc.documentElement.dataset.uiRelease !== "2" || !doc.styleSheets.length)
    return { ready: false };
  const visible = (element: Element) => {
    for (let node: Element | null = element; node; node = node.parentElement) {
      const style = doc.defaultView!.getComputedStyle(node);
      if (
        style.display === "none" ||
        style.visibility === "hidden" ||
        node.hasAttribute("hidden") ||
        node.hasAttribute("inert")
      )
        return false;
    }
    const box = element.getBoundingClientRect();
    return box.width > 0 && box.height > 0;
  };
  const content = Array.from(doc.querySelectorAll("body *")).some(
    (element) =>
      !element.matches("script,style,link,meta,template") &&
      (Array.from(element.childNodes).some(
        (node) => node.nodeType === 3 && node.textContent?.trim(),
      ) ||
        element.matches("video,canvas,img")) &&
      visible(element),
  );
  if (!content) return { ready: false };
  for (const frame of doc.querySelectorAll<HTMLIFrameElement>(
    "iframe[data-gallery-document],iframe[src]:not([srcdoc])",
  )) {
    if (!visible(frame)) continue;
    try {
      const child = galleryFrameEvidence(frame.contentDocument, depth + 1);
      if (!child.ready) return child;
    } catch {
      return { ready: false, error: "无法读取仿真子页面，请重播当前页面" };
    }
  }
  return { ready: true };
}
export function ProductGallery() {
  const [selected, setSelected] = useState(galleryScenes[0]);
  const [query, setQuery] = useState("");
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
              const box = target.getBoundingClientRect();
              setHighlight({ x: box.x, y: box.y, w: box.width, h: box.height });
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
      if (window.__SJTU_GALLERY_DOCUMENTS__ && !sourceDocument(selected))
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
  const filtered = galleryScenes.filter((s) =>
    (s.name + " " + s.description + " " + s.path).includes(query),
  );
  return (
    <main className="gallery">
      <header className="gallery-header">
        <div>
          <span className="gallery-eyebrow">
            SJTU LEARNING ASSISTANT · 本地仿真
          </span>
          <h1>逐页体验，看到每一步结果。</h1>
          <p>38 个现有页面与状态 · 真实组件、合成内容 · 全部操作留在演示环境</p>
        </div>
        <span className="gallery-offline">
          {window.__SJTU_GALLERY_DOCUMENTS__
            ? "单 HTML · 离线可用"
            : "本机源码预览"}
        </span>
      </header>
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
              className="gallery-viewport"
              style={{ width, height: 900, transform: "scale(" + scale + ")" }}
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
              {highlight && (
                <div
                  className="gallery-pointer"
                  style={{
                    left: highlight.x,
                    top: highlight.y,
                    width: highlight.w,
                    height: highlight.h,
                  }}
                />
              )}
            </div>
          </div>
          <div className="gallery-playback">
            <button
              className="gallery-primary"
              disabled={!ready || playing}
              onClick={() => void run()}
            >
              ▶ 自动演示
            </button>
            <button disabled={!playing} onClick={pause}>
              Ⅱ 暂停
            </button>
            <button onClick={() => select(selected.id)}>↻ 重置并重播</button>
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
              AI输出和校园内容均为本项目自编仿真数据；演示不会调用真实模型、社区写入或读取本机凭据。支持系统“减少动态效果”。
            </p>
          </footer>
        </section>
      </div>
    </main>
  );
}
const root = document.getElementById("root");
if (root) createRoot(root).render(<ProductGallery />);
