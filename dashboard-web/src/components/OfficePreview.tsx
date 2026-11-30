import { markPreviewText, selectPreviewHit } from "@/lib/previewDomSearch";
import "@/v2/document-preview.css";
import { useEffect, useRef, useState } from "react";
import { PreviewSearchToolbar } from "./PreviewSearchToolbar";

const frameDocument = `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: blob:; font-src data: blob:; style-src 'unsafe-inline'; connect-src 'none'; object-src 'none'; frame-src 'none'"><style>
html,body{margin:0;padding:0;background:#ececec;font-family:Arial,'PingFang SC',sans-serif;color:#111}body{overflow-x:hidden}#stage{position:absolute;top:0;left:16px;transform-origin:top left}#sizing{width:1px} .docx-wrapper{background:transparent!important;padding:0!important} .docx-wrapper>section.docx{margin-bottom:16px!important} mark.content-search-hit{background:#9cc7f5!important;color:inherit;padding:0}mark.content-search-hit[data-search-current=true]{background:#fff24b!important;outline:1px solid #bba400}a{color:inherit;text-decoration:none}
*{scrollbar-color:#d2d2d2 transparent}::-webkit-scrollbar{width:8px;height:8px}::-webkit-scrollbar-thumb{background:#d2d2d2;border-radius:10px;border:2px solid transparent;background-clip:content-box}::-webkit-scrollbar-thumb:hover{background-color:#bdbdbd}::-webkit-scrollbar-track{background:transparent}
</style></head><body><div id="renderer-styles" hidden></div><div id="stage"></div><div id="sizing"></div></body></html>`;

export function OfficePreview({
  dataUrl,
  format,
  title,
  note,
  onReady,
}: {
  dataUrl: string;
  format: "docx" | "pptx";
  title: string;
  note?: string;
  onReady?: () => void;
}) {
  const iframe = useRef<HTMLIFrameElement>(null);
  const [loaded, setLoaded] = useState(0);
  const [rendered, setRendered] = useState(0);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [count, setCount] = useState(0);
  const [error, setError] = useState("");
  const [pages, setPages] = useState(0);
  const latestQuery = useRef(query);
  latestQuery.current = query;
  const ready = useRef(onReady);
  ready.current = onReady;
  useEffect(() => {
    if (!loaded) return;
    const frame = iframe.current;
    const doc = frame?.contentDocument;
    const stage = doc?.getElementById("stage");
    const sizing = doc?.getElementById("sizing");
    const rendererStyles = doc?.getElementById("renderer-styles");
    if (!frame || !doc || !stage || !sizing || !rendererStyles) return;
    const controller = new AbortController();
    let dispose: (() => void) | undefined;
    const base = format === "docx" ? 816 : 960;
    const scale = () => {
      const factor = Math.min(
        1.5,
        Math.max(0.2, (frame.clientWidth - 32) / base),
      );
      stage.style.width = `${base}px`;
      stage.style.transform = `scale(${factor})`;
      sizing.style.height = `${Math.ceil(stage.scrollHeight * factor + 32)}px`;
    };
    const observer = new ResizeObserver(scale);
    observer.observe(frame);
    observer.observe(stage);
    const blockLinks = (event: MouseEvent) => {
      if ((event.target as HTMLElement).closest("a")) event.preventDefault();
    };
    const key = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f") {
        event.preventDefault();
        frame.parentElement
          ?.querySelector<HTMLInputElement>("input[type=search]")
          ?.focus();
      }
      if (event.key === "Escape" && latestQuery.current) {
        event.preventDefault();
        setQuery("");
      }
    };
    doc.addEventListener("click", blockLinks);
    doc.addEventListener("keydown", key);
    void (async () => {
      try {
        const response = await fetch(dataUrl, { signal: controller.signal });
        const data = await response.arrayBuffer();
        if (controller.signal.aborted) return;
        stage.replaceChildren();
        if (format === "docx") {
          const { renderAsync } = await import("docx-preview");
          if (controller.signal.aborted) return;
          // 渲染库会清空样式容器；不能传 head，否则会删除 CSP 和应用样式。
          await renderAsync(data, stage, rendererStyles, {
            className: "docx",
            inWrapper: true,
            breakPages: true,
            ignoreWidth: false,
            ignoreHeight: false,
            renderAltChunks: false,
            useBase64URL: true,
          });
          setPages(stage.querySelectorAll("section.docx").length);
        } else {
          const { init } = await import("pptx-preview");
          if (controller.signal.aborted) return;
          const renderer = init(stage, { width: base, mode: "list" });
          dispose = () => renderer.destroy();
          await renderer.preview(data);
          if (!renderer.slideCount) throw new Error("no slides");
          setPages(renderer.slideCount);
        }
        if (!controller.signal.aborted) {
          scale();
          setRendered((value) => value + 1);
          ready.current?.();
        }
      } catch {
        if (!controller.signal.aborted) {
          setError(
            `${format === "docx" ? "Word" : "PPT"} 页面渲染失败，请下载原文件查看。`,
          );
          ready.current?.();
        }
      }
    })();
    return () => {
      controller.abort();
      observer.disconnect();
      doc.removeEventListener("click", blockLinks);
      doc.removeEventListener("keydown", key);
      dispose?.();
    };
  }, [loaded, dataUrl, format]);
  useEffect(() => {
    const stage = iframe.current?.contentDocument?.getElementById("stage");
    if (!stage || !rendered) return;
    const matches = markPreviewText(stage, query);
    setCount(matches);
    setActive(0);
  }, [query, rendered]);
  useEffect(() => {
    const stage = iframe.current?.contentDocument?.getElementById("stage");
    if (stage) selectPreviewHit(stage, String(active), Boolean(query && count));
  }, [active, count, query]);
  return (
    <section
      className="document-preview office-preview"
      aria-label={`${title} ${format === "docx" ? "Word" : "PPT"} 预览`}
    >
      <PreviewSearchToolbar
        query={query}
        onQuery={setQuery}
        count={count}
        active={active}
        onActive={setActive}
      />
      <div className="preview-page-tools">
        <span>{pages ? `${pages} 页` : "正在渲染页面…"}</span>
        {note && <span>{note}</span>}
        {count === 10_000 && <span>显示前 10,000 处匹配</span>}
        {query && !count && rendered > 0 && <span>没有匹配的正文</span>}
      </div>
      {error ? (
        <p className="preview-error" role="alert">
          {error}
        </p>
      ) : (
        <iframe
          ref={iframe}
          className="office-render-frame"
          srcDoc={frameDocument}
          title={`${title} 文档页面`}
          sandbox="allow-same-origin"
          onLoad={() => setLoaded((value) => value + 1)}
        />
      )}
    </section>
  );
}
