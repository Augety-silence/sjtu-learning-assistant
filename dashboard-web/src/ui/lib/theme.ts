import "./themeTransition.css";

export type UIThemeMode = "light" | "dark" | "system";

export type ResolvedTheme = "light" | "dark";

const DARK_THEME_QUERY = "(prefers-color-scheme: dark)";
const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";
const COLOR_TRANSITION_MS = 300;
const THEME_TRANSITION_PROPS = new Set([
  "background-color",
  "color",
  "border-color",
  "border-top-color",
  "border-right-color",
  "border-bottom-color",
  "border-left-color",
]);
const transitions = new WeakMap<
  Document,
  { initialized: boolean; owner: symbol; timer?: number }
>();

function clearThemeTransition(root: HTMLElement) {
  const doc = root.ownerDocument;
  delete root.dataset.themeTransition;
  // WebKit/WKWebView 在窗口被遮挡或尚未绘制首帧时，移除 :root 上的过渡标记
  // 可能不会立刻终止挂起中的颜色 CSSTransition，导致 body/侧栏/主画布停留在旧主题色。
  void root.offsetWidth;
  if (typeof doc.getAnimations === "function") {
    for (const animation of doc.getAnimations()) {
      const property = (animation as { transitionProperty?: string })
        .transitionProperty;
      if (property && THEME_TRANSITION_PROPS.has(property)) {
        animation.cancel();
      }
    }
  }
  void doc.body?.offsetWidth;
}

function normalizeMode(mode: string): UIThemeMode {
  return mode === "dark" || mode === "system" ? mode : "light";
}

function resolveTheme(
  mode: UIThemeMode,
  mediaQuery?: MediaQueryList,
): ResolvedTheme {
  if (mode !== "system") return mode;
  return mediaQuery?.matches ? "dark" : "light";
}

export function applyThemeMode(rawMode: UIThemeMode) {
  const mode = normalizeMode(rawMode);
  const mediaQuery = window.matchMedia?.(DARK_THEME_QUERY);
  const motionQuery = window.matchMedia?.(REDUCED_MOTION_QUERY);
  const root = document.documentElement;
  const owner = Symbol("theme");
  const state = transitions.get(document) || { initialized: false, owner };
  transitions.set(document, state);
  state.owner = owner;
  let disposed = false;

  const apply = () => {
    if (disposed || state.owner !== owner) return;
    window.clearTimeout(state.timer);
    state.timer = undefined;
    const resolved = resolveTheme(mode, mediaQuery);
    const changed = root.dataset.theme !== resolved;
    const skipTransition =
      !state.initialized || Boolean(motionQuery?.matches) || document.hidden;
    if (!skipTransition && changed) root.dataset.themeTransition = "true";
    else if (skipTransition) delete root.dataset.themeTransition;

    root.dataset.theme = resolved;
    root.dataset.themeMode = mode;
    root.style.colorScheme = resolved;
    state.initialized = true;
    if (skipTransition) {
      clearThemeTransition(root);
    } else if (root.dataset.themeTransition === "true") {
      state.timer = window.setTimeout(() => {
        if (state.owner !== owner || disposed) return;
        state.timer = undefined;
        clearThemeTransition(root);
      }, COLOR_TRANSITION_MS);
    }
  };

  const onVisibilityChange = () => {
    if (
      disposed ||
      state.owner !== owner ||
      !document.hidden ||
      root.dataset.themeTransition !== "true"
    )
      return;
    window.clearTimeout(state.timer);
    state.timer = undefined;
    clearThemeTransition(root);
  };

  apply();
  if (mode === "system") mediaQuery?.addEventListener("change", apply);
  document.addEventListener("visibilitychange", onVisibilityChange);
  return () => {
    disposed = true;
    if (mode === "system") mediaQuery?.removeEventListener("change", apply);
    document.removeEventListener("visibilitychange", onVisibilityChange);
    // React先清理旧effect再设置新主题；同一微任务内的新owner继续当前颜色过渡。
    // 真正卸载时没有新owner，立即清除临时标记和计时器。
    queueMicrotask(() => {
      if (state.owner !== owner) return;
      window.clearTimeout(state.timer);
      state.timer = undefined;
      clearThemeTransition(root);
    });
  };
}
