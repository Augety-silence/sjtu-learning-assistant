import { useEffect, useState } from "react";
import { waitForGalleryReady } from "./productGalleryPlayback";
import type { GalleryScene } from "./productGalleryScenes";

function sourceDocument(scene: GalleryScene) {
  const doc = window.__SJTU_GALLERY_DOCUMENTS__?.[scene.path];
  if (!doc) return undefined;
  const setup =
    "<script>window.__SJTU_GALLERY_SCENE__=" +
    JSON.stringify({
      id: scene.id,
      view: scene.view,
      scenario: scene.scenario,
    }) +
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
