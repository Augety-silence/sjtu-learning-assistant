import { MotionConfig } from "motion/react";
import { type ReactNode, useLayoutEffect, useState } from "react";
import { ToastProvider } from "@/components/Toast";
import { applyThemeMode } from "@/lib/theme";
import type { ThemeMode, ViewName } from "@/lib/types";
import { MemoryStorage } from "./MemoryStorage";
import { createPreviewBridge, type PreviewScenario } from "./PreviewBridge";

declare global {
  interface Window {
    __SJTU_GALLERY_AUDIT__?: { calls: string[]; unsupported: Set<string> };
  }
}
let activeRestore: (() => void) | undefined;
/** about:srcdoc 无法作为相对 URL 的基址；修改绝对 URL 的 hash 保留 query。 */
export function previewRouteUrl(previousUrl: string, view: ViewName) {
  const route = new URL(previousUrl);
  route.hash = "/" + view;
  return route.href;
}
/** Bridge、Storage 和导航只作用于本故事所在 iframe。卸载后恢复宿主环境。 */
export function installPreviewEnvironment(
  view: ViewName,
  theme: ThemeMode,
  scenario: PreviewScenario,
) {
  activeRestore?.();
  const bridge = createPreviewBridge(theme, scenario);
  const keys = [
    "localStorage",
    "sessionStorage",
    "pywebview",
    "open",
    "__SJTU_GALLERY_AUDIT__",
  ] as const;
  const previous = keys.map((key) =>
    Object.getOwnPropertyDescriptor(window, key),
  );
  const root = document.documentElement;
  const rootState = {
    theme: root.dataset.theme,
    themeMode: root.dataset.themeMode,
    chatFontSize: root.dataset.chatFontSize,
    productPreview: root.dataset.productPreview,
    colorScheme: root.style.colorScheme,
  };
  const previousUrl = window.location.href,
    previousTitle = document.title,
    previousHistoryState = window.history.state;
  const local = new MemoryStorage();
  // 常规素材扮演已选择自主探索的用户；引导通过明确入口展开。
  local.setItem(
    "sjtu.startup-guide.v2",
    JSON.stringify({ status: "later", step: 1 }),
  );
  Object.defineProperties(window, {
    __SJTU_GALLERY_AUDIT__: {
      configurable: true,
      value: { calls: bridge.calls, unsupported: bridge.unsupported },
    },
    localStorage: { configurable: true, value: local },
    sessionStorage: { configurable: true, value: new MemoryStorage() },
    pywebview: {
      configurable: true,
      value: { api: { invoke: bridge.invoke } },
    },
    open: { configurable: true, value: () => null },
  });
  window.history.replaceState(null, "", previewRouteUrl(previousUrl, view));
  document.documentElement.dataset.productPreview = "true";
  const cleanupTheme = applyThemeMode(theme);
  const blockNavigation = (event: MouseEvent) => {
    const target =
      event.target instanceof Element ? event.target.closest("a[href]") : null;
    if (
      target &&
      !target.hasAttribute("data-showcase-link") &&
      !target.getAttribute("href")?.startsWith("#")
    )
      event.preventDefault();
  };
  document.addEventListener("click", blockNavigation, true);
  let restored = false;
  const restore = () => {
    if (restored) return;
    restored = true;
    document.removeEventListener("click", blockNavigation, true);
    keys.forEach((key, i) => {
      const descriptor = previous[i];
      if (descriptor) Object.defineProperty(window, key, descriptor);
      else Reflect.deleteProperty(window, key);
    });
    window.history.replaceState(previousHistoryState, "", previousUrl);
    cleanupTheme();
    for (const key of [
      "theme",
      "themeMode",
      "chatFontSize",
      "productPreview",
    ] as const) {
      if (rootState[key] === undefined) delete root.dataset[key];
      else root.dataset[key] = rootState[key];
    }
    root.style.colorScheme = rootState.colorScheme;
    document.title = previousTitle;
    if (activeRestore === restore) activeRestore = undefined;
  };
  activeRestore = restore;
  return { bridge, restore };
}

export function PreviewEnvironment({
  view = "overview",
  theme = "light",
  scenario = "ready",
  children,
  reducedMotion = "always",
}: {
  view?: ViewName;
  theme?: ThemeMode;
  scenario?: PreviewScenario;
  children: ReactNode;
  reducedMotion?: "always" | "user";
}) {
  const [ready, setReady] = useState(false);
  useLayoutEffect(() => {
    const runtime = installPreviewEnvironment(view, theme, scenario);
    setReady(true);
    return () => {
      // 子页面的清理完成后恢复；下一故事若先安装，install 会提前恢复此环境。
      queueMicrotask(runtime.restore);
    };
  }, [view, theme, scenario]);
  if (!ready) return null;
  return (
    <MotionConfig reducedMotion={reducedMotion}>
      <ToastProvider>{children}</ToastProvider>
    </MotionConfig>
  );
}
