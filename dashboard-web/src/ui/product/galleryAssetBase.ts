/** 仅 Gallery 将 PDF 运行时依赖定位到构建根，普通 Preview/native 保持原路径。 */
function hostedByGallery() {
  let cursor: Window = window;
  for (let i = 0; i < 4; i++) {
    try {
      if (cursor.__SJTU_GALLERY__ || cursor.__SJTU_GALLERY_SCENE__) return true;
      if (cursor.parent === cursor) return false;
      cursor = cursor.parent;
    } catch {
      return false;
    }
  }
  return false;
}
const dedicatedPage = location.pathname.endsWith("/product-page.html");
if (
  (dedicatedPage ||
    hostedByGallery() ||
    new URLSearchParams(location.search).has("gallery")) &&
  (location.protocol === "http:" || location.protocol === "https:")
) {
  const existing = document.querySelector("base");
  const previousHref = existing?.getAttribute("href");
  const base = existing || document.createElement("base");
  base.href = new URL("/", location.href).href;
  if (!base.parentNode) document.head.prepend(base);
  window.addEventListener(
    "unload",
    () => {
      if (!existing) base.remove();
      else if (previousHref === null || previousHref === undefined)
        base.removeAttribute("href");
      else base.setAttribute("href", previousHref);
    },
    { once: true },
  );
}
