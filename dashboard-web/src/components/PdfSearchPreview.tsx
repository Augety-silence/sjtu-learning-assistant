import { findTextMatches } from "@/lib/contentSearch";
import { markPreviewText, selectPreviewHit } from "@/lib/previewDomSearch";
import "@/v2/document-preview.css";
import type { PDFDocumentProxy, PDFPageProxy } from "pdfjs-dist";
import { useEffect, useMemo, useRef, useState } from "react";
import { PreviewSearchToolbar } from "./PreviewSearchToolbar";

type PdfProps = {
  sourceUrl: string;
  title: string;
  pages?: { page: number; text: string }[];
  note?: string;
  onReady?: () => void;
};
type PageIndex = { page: number; text: string; width: number; height: number };
let engine:
  | Promise<typeof import("pdfjs-dist/legacy/build/pdf.mjs")>
  | undefined;
function pdfEngine() {
  // 原生 file:// WebView 不支持模块 Worker；公开 fake-worker 接口同样在本机解析。
  engine ??= Promise.all([
    import("pdfjs-dist/legacy/build/pdf.mjs"),
    import("pdfjs-dist/legacy/build/pdf.worker.mjs"),
  ]).then(([pdf, worker]) => {
    (globalThis as typeof globalThis & { pdfjsWorker: unknown }).pdfjsWorker =
      worker;
    return pdf;
  });
  return engine;
}
const assetBase = new URL("pdf-assets/", document.baseURI).href;

export function PdfSearchPreview(props: PdfProps) {
  return <PdfBody key={props.sourceUrl} {...props} />;
}
function PdfBody({ sourceUrl, title, onReady }: PdfProps) {
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [index, setIndex] = useState<PageIndex[]>([]);
  const [error, setError] = useState("");
  const [scanning, setScanning] = useState(true);
  const [limited, setLimited] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [width, setWidth] = useState(600);
  const [zoom, setZoom] = useState(1);
  const root = useRef<HTMLDivElement>(null);
  const ready = useRef(onReady);
  ready.current = onReady;
  useEffect(() => {
    const element = root.current;
    if (!element) return;
    const observe = () => setWidth(Math.max(180, element.clientWidth - 32));
    observe();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(observe);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    let task: ReturnType<typeof import("pdfjs-dist").getDocument> | null = null;
    void (async () => {
      try {
        const lib = await pdfEngine();
        const response = await fetch(sourceUrl, { signal: abort.signal });
        const data = new Uint8Array(await response.arrayBuffer());
        if (abort.signal.aborted) return;
        task = lib.getDocument({
          data,
          useSystemFonts: true,
          cMapUrl: `${assetBase}cmaps/`,
          cMapPacked: true,
          standardFontDataUrl: `${assetBase}standard_fonts/`,
          wasmUrl: `${assetBase}wasm/`,
        });
        const doc = await task.promise;
        if (abort.signal.aborted) return;
        setPdf(doc);
        const entries: PageIndex[] = [];
        let chars = 0;
        for (let number = 1; number <= Math.min(doc.numPages, 500); number++) {
          if (abort.signal.aborted) return;
          const page = await doc.getPage(number);
          const viewport = page.getViewport({ scale: 1 });
          const content = await page.getTextContent();
          const text = content.items
            .map((item) => ("str" in item ? item.str : ""))
            .join("");
          const remaining = Math.max(0, 400_000 - chars);
          entries.push({
            page: number,
            text: text.slice(0, remaining),
            width: viewport.width,
            height: viewport.height,
          });
          chars += text.length;
          if (number === 1 || number % 8 === 0) setIndex([...entries]);
          if (chars >= 400_000) {
            setLimited(true);
            break;
          }
        }
        setIndex(entries);
        setLimited((value) => value || doc.numPages > 500);
        setScanning(false);
      } catch {
        if (!abort.signal.aborted) {
          setError("PDF 页面加载失败，请重新打开预览或下载原文件。");
          setScanning(false);
          ready.current?.();
        }
      }
    })();
    return () => {
      abort.abort();
      void task?.destroy();
    };
  }, [sourceUrl]);
  const matches = useMemo(
    () =>
      index
        .flatMap((entry) =>
          findTextMatches(entry.text, query).map((_, hit) => ({
            page: entry.page,
            hit,
          })),
        )
        .slice(0, 10_000),
    [index, query],
  );
  const selected = matches[Math.min(active, Math.max(0, matches.length - 1))];
  useEffect(() => {
    if (active >= matches.length) setActive(0);
  }, [active, matches.length]);
  useEffect(() => {
    if (selected)
      root.current
        ?.querySelector(`[data-pdf-page="${selected.page}"]`)
        ?.scrollIntoView({ block: "start", inline: "nearest" });
  }, [selected?.page]);
  const dimensions = index[0] ?? { width: 612, height: 792 };
  return (
    <section
      className="document-preview pdf-search-preview"
      aria-label={`${title} PDF 预览`}
    >
      <PreviewSearchToolbar
        query={query}
        onQuery={setQuery}
        count={matches.length}
        active={active}
        onActive={setActive}
        scanning={scanning}
      />
      <div className="preview-page-tools">
        <span>{pdf ? `${pdf.numPages} 页` : "正在加载 PDF…"}</span>
        <button
          type="button"
          aria-label="缩小页面"
          disabled={zoom <= 0.5}
          onClick={() => setZoom((value) => Math.max(0.5, value - 0.25))}
        >
          −
        </button>
        <button type="button" onClick={() => setZoom(1)}>
          适合宽度
        </button>
        <button
          type="button"
          aria-label="放大页面"
          disabled={zoom >= 2}
          onClick={() => setZoom((value) => Math.min(2, value + 0.25))}
        >
          ＋
        </button>
        {limited && <span>搜索限前 {index.length} 页／40 万字</span>}
        {matches.length === 10_000 && <span>显示前 10,000 处匹配</span>}
        {query && !matches.length && !scanning && (
          <span>没有匹配的可读文字</span>
        )}
      </div>
      <div className="pdf-page-scroll" ref={root}>
        {error && (
          <p role="alert" className="preview-error">
            {error}
          </p>
        )}
        {pdf &&
          Array.from({ length: pdf.numPages }, (_, offset) => {
            const number = offset + 1;
            const size = index[offset] ?? dimensions;
            return (
              <PdfPage
                key={number}
                pdf={pdf}
                number={number}
                width={Math.min(width * zoom, 2400)}
                size={size}
                root={root.current}
                query={query}
                selected={selected?.page === number ? selected.hit : null}
                onReady={number === 1 ? () => ready.current?.() : undefined}
              />
            );
          })}
      </div>
    </section>
  );
}
function PdfPage({
  pdf,
  number,
  width,
  size,
  root,
  query,
  selected,
  onReady,
}: {
  pdf: PDFDocumentProxy;
  number: number;
  width: number;
  size: { width: number; height: number };
  root: HTMLDivElement | null;
  query: string;
  selected: number | null;
  onReady?: () => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const layer = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(number === 1);
  const [rendered, setRendered] = useState(0);
  const [error, setError] = useState(false);
  const paint = useRef<ReturnType<PDFPageProxy["render"]> | null>(null);
  const shouldRender = visible || selected !== null;
  const ready = useRef(onReady);
  ready.current = onReady;
  useEffect(() => {
    if (!container.current) return;
    const observer = new IntersectionObserver(
      ([entry]) => setVisible(entry.isIntersecting),
      { root, rootMargin: "600px" },
    );
    observer.observe(container.current);
    return () => observer.disconnect();
  }, [root]);
  useEffect(() => {
    if (!shouldRender) return;
    let stopped = false;
    let render: ReturnType<PDFPageProxy["render"]> | undefined;
    let textLayer:
      | InstanceType<typeof import("pdfjs-dist").TextLayer>
      | undefined;
    void (async () => {
      try {
        const lib = await pdfEngine();
        const page = await pdf.getPage(number);
        const content = await page.getTextContent();
        // 搜索定位与滚动可同时发生；先等上一轮取消，避免同一 canvas 并发绘制。
        await paint.current?.promise.catch(() => {});
        if (stopped || !canvas.current || !layer.current) return;
        setError(false);
        const targetCanvas = canvas.current;
        const targetLayer = layer.current;
        const viewport = page.getViewport({
          scale: width / page.getViewport({ scale: 1 }).width,
        });
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        targetCanvas.width = Math.ceil(viewport.width * ratio);
        targetCanvas.height = Math.ceil(viewport.height * ratio);
        targetCanvas.style.width = `${viewport.width}px`;
        targetCanvas.style.height = `${viewport.height}px`;
        targetLayer.replaceChildren();
        targetLayer.style.setProperty(
          "--total-scale-factor",
          String(viewport.scale),
        );
        render = page.render({
          canvas: targetCanvas,
          viewport,
          transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0],
        });
        paint.current = render;
        textLayer = new lib.TextLayer({
          textContentSource: content,
          container: targetLayer,
          viewport,
        });
        await Promise.all([render.promise, textLayer.render()]);
        if (!stopped) {
          setRendered((value) => value + 1);
          ready.current?.();
        }
      } catch {
        if (!stopped) {
          setError(true);
          ready.current?.();
        }
      }
    })();
    return () => {
      stopped = true;
      render?.cancel();
      textLayer?.cancel();
    };
  }, [pdf, number, width, shouldRender]);
  useEffect(() => {
    if (!layer.current || !rendered) return;
    markPreviewText(layer.current, query);
    selectPreviewHit(layer.current, String(selected), selected !== null);
  }, [query, selected, rendered]);
  const height = (width * size.height) / size.width;
  return (
    <div
      ref={container}
      className="pdf-rendered-page"
      data-pdf-page={number}
      style={{ width, height }}
      aria-label={`第 ${number} 页`}
    >
      {shouldRender && (
        <>
          <canvas ref={canvas} aria-label={`第 ${number} 页画面`} />
          <div ref={layer} className="pdf-text-layer" />
        </>
      )}
      {error && <p role="alert">第 {number} 页渲染失败</p>}
    </div>
  );
}
