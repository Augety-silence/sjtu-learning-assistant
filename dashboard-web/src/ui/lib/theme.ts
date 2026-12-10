import "./themeTransition.css";

export type UIThemeMode = "light" | "dark" | "system" | "aime";

export type ResolvedTheme = "light" | "dark";

const DARK_THEME_QUERY = "(prefers-color-scheme: dark)";
const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";
const COLOR_TRANSITION_MS = 300;
const transitions = new WeakMap<
  Document,
  { initialized: boolean; owner: symbol; timer?: number }
>();

function resolveTheme(
  mode: UIThemeMode,
  mediaQuery?: MediaQueryList,
): ResolvedTheme {
  if (mode === "aime") return "light";
  if (mode !== "system") return mode;
  return mediaQuery?.matches ? "dark" : "light";
}

export function applyThemeMode(mode: UIThemeMode) {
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
    const changed =
      root.dataset.theme !== resolved ||
      (root.dataset.themeMode === "aime") !== (mode === "aime");
    if (state.initialized && changed && !motionQuery?.matches)
      root.dataset.themeTransition = "true";
    else if (!state.initialized || motionQuery?.matches)
      delete root.dataset.themeTransition;

    root.dataset.theme = resolved;
    root.dataset.themeMode = mode;
    root.style.colorScheme = resolved;
    state.initialized = true;
    if (root.dataset.themeTransition === "true")
      state.timer = window.setTimeout(() => {
        if (state.owner !== owner || disposed) return;
        state.timer = undefined;
        delete root.dataset.themeTransition;
      }, COLOR_TRANSITION_MS);
  };

  apply();
  if (mode === "system") mediaQuery?.addEventListener("change", apply);
  return () => {
    disposed = true;
    if (mode === "system") mediaQuery?.removeEventListener("change", apply);
    // React先清理旧effect再设置新主题；同一微任务内的新owner继续当前颜色过渡。
    // 真正卸载时没有新owner，立即清除临时标记和计时器。
    queueMicrotask(() => {
      if (state.owner !== owner) return;
      window.clearTimeout(state.timer);
      state.timer = undefined;
      delete root.dataset.themeTransition;
    });
  };
}
