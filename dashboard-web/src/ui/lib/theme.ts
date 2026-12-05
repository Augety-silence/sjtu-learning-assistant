export type UIThemeMode = "light" | "dark" | "system" | "aime";

export type ResolvedTheme = "light" | "dark";

const DARK_THEME_QUERY = "(prefers-color-scheme: dark)";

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
  const apply = () => {
    const resolved = resolveTheme(mode, mediaQuery);
    document.documentElement.dataset.theme = resolved;
    document.documentElement.dataset.themeMode = mode;
    document.documentElement.style.colorScheme = resolved;
  };

  apply();
  if (mode !== "system" || !mediaQuery) return () => undefined;

  mediaQuery.addEventListener("change", apply);
  return () => mediaQuery.removeEventListener("change", apply);
}
