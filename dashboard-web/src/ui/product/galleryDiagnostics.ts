declare global {
  interface Window {
    __SJTU_GALLERY_ERRORS__?: string[];
  }
}
const errors = (window.__SJTU_GALLERY_ERRORS__ ??= []);
window.addEventListener(
  "error",
  (event) => {
    const target = event.target;
    errors.push(
      event instanceof ErrorEvent
        ? event.message
        : "资源加载失败：" +
            (target instanceof Element ? target.tagName : "未知"),
    );
  },
  true,
);
window.addEventListener("unhandledrejection", (event) =>
  errors.push(String(event.reason)),
);

export {};
