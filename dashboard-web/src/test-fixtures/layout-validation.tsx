import { useLayoutEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import App from "@/App";
import { ToastProvider } from "@/components/Toast";
import { installFocusModalityTracker } from "@/lib/focusModality";
import type { ThemeMode, ViewName } from "@/lib/types";
import { installPreviewEnvironment } from "@/ui/product/PreviewEnvironment";
import { pageTitles } from "@/v2/Shell";
import "@/productionStyles";

installFocusModalityTracker();

type Spec = {
  view: ViewName;
  theme: ThemeMode;
  panel: boolean;
  long: boolean;
  sidebarSide: "left" | "right";
  sidebarWidth: number;
  epoch: number;
};
const errors: string[] = [];
const longText =
  "｜期末课程项目与实验资料归档、不同业务同时执行和长期学习计划的完整中文标题";
const titles = { ...pageTitles };
let select: (spec: Spec) => void = () => {};
let epoch = 0;
let current: Spec | null = null;
window.addEventListener("error", (event) => errors.push(event.message));
window.addEventListener("unhandledrejection", (event) =>
  errors.push(String(event.reason)),
);
const frame = () =>
  new Promise<void>((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
  );
function expand(value: unknown, key = ""): unknown {
  if (
    typeof value === "string" &&
    ["title", "subject", "name", "description", "summary"].includes(key) &&
    value
  )
    return value + longText;
  if (Array.isArray(value)) return value.map((row) => expand(row));
  if (value && typeof value === "object")
    return Object.fromEntries(
      Object.entries(value).map(([name, row]) => [name, expand(row, name)]),
    );
  return value;
}
function visible(element: Element | null): element is HTMLElement {
  return (
    element instanceof HTMLElement &&
    element.getClientRects().length > 0 &&
    getComputedStyle(element).visibility !== "hidden"
  );
}
function box(selector: string) {
  const element = [...document.querySelectorAll<HTMLElement>(selector)].find(
    visible,
  );
  if (!element) return null;
  const rect = element.getBoundingClientRect();
  const style = getComputedStyle(element);
  return {
    x: rect.x,
    right: rect.right,
    width: rect.width,
    client: element.clientWidth,
    scroll: element.scrollWidth,
    paddingLeft: parseFloat(style.paddingLeft),
    paddingRight: parseFloat(style.paddingRight),
    text: element.textContent?.length ?? 0,
  };
}
function activate(selector: string) {
  const element = [...document.querySelectorAll<HTMLElement>(selector)].find(
    visible,
  );
  element?.click();
  return Boolean(element);
}
const roots: Record<string, string> = {
  overview: ".v2-overview, .overview-page",
  calendar: ".v2-schedule",
  messages: ".v2-messages-page",
  assignments: ".v2-assignment-layout",
  materials: ".v2-materials-layout",
  videos: ".v2-video-workbench",
  backup: ".v2-drive-page",
  knowledge: ".knowledge-automatic-workspace",
  settings: ".v2-settings-workspace",
  "campus-web": ".campus-web",
};
export const layoutTest = {
  async show(
    view: ViewName,
    theme: ThemeMode,
    panel = false,
    long = true,
    options?: { sidebarSide?: "left" | "right"; sidebarWidth?: number },
  ) {
    current = {
      view,
      theme,
      panel,
      long,
      sidebarSide: options?.sidebarSide === "right" ? "right" : "left",
      sidebarWidth: options?.sidebarWidth ?? 340,
      epoch: ++epoch,
    };
    errors.length = 0;
    select(current);
    await frame();
    return epoch;
  },
  openWiki: () => {
    const tab = [
      ...document.querySelectorAll<HTMLElement>(
        '.knowledge-automatic-workspace [role="tab"]',
      ),
    ].find(
      (node) =>
        visible(node) &&
        ["课程 Wiki", "LLM Wiki"].includes(node.textContent?.trim() ?? ""),
    );
    if (!tab) return false;
    // Radix Tabs 通过 mousedown 选择，HTMLElement.click 不触发该事件。
    tab.dispatchEvent(
      new MouseEvent("mousedown", { button: 0, bubbles: true }),
    );
    tab.click();
    return true;
  },
  openWikiPreview: () => activate(".wiki-overview-link"),
  openSettingsPreferences: () => {
    const button = [
      ...document.querySelectorAll<HTMLElement>(
        ".v2-settings-workspace > nav button",
      ),
    ].find((node) => node.textContent === "通用");
    button?.click();
    return Boolean(button);
  },
  focusHygieneCheck() {
    const input = [
      ...document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(
        'input[type="search"], input[type="text"], textarea',
      ),
    ].find(visible);
    if (!input) return { checked: false };
    const wrapper = input.closest<HTMLElement>(
      ".shuiyuan-search-input, .extension-search-test > label, .ui2-task-search, .search-control, .v2-search, .drive-search, .v2-settings-search, .ai-browser-address, .wiki-field, .content-search-field, .archive-search, .compiled-knowledge-searchbar, .ai-composer-box",
    );
    const snap = (el: HTMLElement) => {
      const s = getComputedStyle(el);
      return {
        bg: s.backgroundColor,
        border: s.borderColor,
        shadow: s.boxShadow,
        outline: s.outlineStyle,
      };
    };
    const sameVisual = (
      a: ReturnType<typeof snap>,
      b: ReturnType<typeof snap>,
    ) =>
      a.bg === b.bg &&
      a.border === b.border &&
      a.shadow === b.shadow &&
      b.outline === "none";

    const beforeInput = snap(input);
    const beforeWrapper = wrapper ? snap(wrapper) : null;
    input.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
    input.focus();
    const afterPointerInput = snap(input);
    const afterPointerWrapper = wrapper ? snap(wrapper) : null;
    const pointerModality =
      document.documentElement.dataset.inputModality ?? "";
    const pointerOk = {
      outlineStyle: afterPointerInput.outline,
      bgUnchanged: afterPointerInput.bg === beforeInput.bg,
      borderUnchanged: afterPointerInput.border === beforeInput.border,
      shadowUnchanged: afterPointerInput.shadow === beforeInput.shadow,
      wrapperUnchanged:
        !beforeWrapper ||
        !afterPointerWrapper ||
        sameVisual(beforeWrapper, afterPointerWrapper),
    };
    window.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Tab", bubbles: true }),
    );
    const keyboardModality =
      document.documentElement.dataset.inputModality ?? "";
    const afterKeyboardInput = snap(input);
    const afterKeyboardWrapper = wrapper ? snap(wrapper) : null;
    const keyboardInputUnchanged =
      sameVisual(beforeInput, afterKeyboardInput) &&
      (!beforeWrapper ||
        !afterKeyboardWrapper ||
        sameVisual(beforeWrapper, afterKeyboardWrapper));
    window.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));
    input.blur();
    return {
      checked: true,
      modality: pointerModality,
      keyboardModality,
      keyboardInputUnchanged,
      ...pointerOk,
    };
  },
  isSettled() {
    if (document.querySelector('[data-content-reveal="loading"]')) return false;
    if (document.documentElement.dataset.themeTransition === "true")
      return false;
    const active = document
      .getAnimations()
      .filter((anim) => anim.playState === "running")
      .filter((anim) => {
        const effect = anim.effect as KeyframeEffect | null;
        const timing = effect?.getComputedTiming?.();
        return timing?.iterations !== Number.POSITIVE_INFINITY;
      });
    return active.length === 0;
  },
  metrics() {
    const main = box(".v2-content");
    const heading = box(".v2-app-header h1");
    const header = box(".v2-app-header");
    const panel = box(".campus-side-panel");
    const body = box(roots[current?.view ?? ""] ?? ".ai-chat-empty");
    const reader = box(".compiled-knowledge-reader .rich-preview-markdown");
    const dialogHeader = box(".v2-file-preview-header");
    const topicNavigation = box(".wiki-reader-topic-navigation");
    const wikiAside = box(".wiki-reader-aside");
    const sources = box(".knowledge-source-list");
    const aiHeader = box(".ai-conversation-header");
    const aiReading = box(".ai-chat-messages, .ai-chat-empty");
    const warnings: string[] = [];
    if (main && heading && Math.abs(heading.x - main.x - main.paddingLeft) > 1)
      warnings.push("页面标题左边界不齐");
    if (main && body && Math.abs(body.x - main.x - main.paddingLeft) > 1)
      warnings.push("页面根容器左边界不齐");
    if (
      main &&
      body &&
      Math.abs(body.right - (main.x + main.client - main.paddingRight)) > 1
    )
      warnings.push("页面根容器右边界不齐");
    if (
      main &&
      header &&
      Math.abs(
        header.right -
          header.paddingRight -
          (main.x + main.client - main.paddingRight),
      ) > 1
    )
      warnings.push("标题操作栏与正文右边界不齐");
    if (panel && panel.scroll > panel.client + 1)
      warnings.push("业务侧栏横向溢出");
    if (main && main.scroll > main.client + 1) warnings.push("主区域横向溢出");
    if (header && header.scroll > header.client + 1)
      warnings.push("标题操作栏横向溢出");
    if (
      reader &&
      dialogHeader &&
      Math.abs(reader.x - dialogHeader.x - dialogHeader.paddingLeft) > 1
    )
      warnings.push("Wiki标题与正文边界不齐");
    if (
      reader &&
      topicNavigation &&
      !wikiAside &&
      topicNavigation.x < reader.right - 2 &&
      Math.abs(reader.x - topicNavigation.x - topicNavigation.paddingLeft) > 1
    )
      warnings.push("Wiki导航与正文边界不齐");
    if (wikiAside && wikiAside.scroll > wikiAside.client + 1)
      warnings.push("Wiki侧栏横向溢出");
    if (reader && sources && Math.abs(reader.x - sources.x) > 1)
      warnings.push("Wiki来源与正文边界不齐");
    if (reader && sources && Math.abs(reader.right - sources.right) > 1)
      warnings.push("Wiki来源与正文右边界不齐");
    if (
      aiHeader &&
      aiReading &&
      Math.abs(aiHeader.x + aiHeader.paddingLeft - aiReading.x) > 1
    )
      warnings.push("AI标题与阅读边界不齐");
    if (
      aiHeader &&
      aiReading &&
      Math.abs(aiHeader.right - aiHeader.paddingRight - aiReading.right) > 1
    )
      warnings.push("AI标题与阅读右边界不齐");
    const allowedScrollRegions = [
      ...document.querySelectorAll<HTMLElement>(
        ".v2-content *, .campus-side-panel *",
      ),
    ]
      .filter(
        (node) =>
          visible(node) &&
          node.scrollWidth > node.clientWidth + 1 &&
          ["auto", "scroll"].includes(getComputedStyle(node).overflowX),
      )
      .map((node) => ({
        tag: node.tagName,
        class: node.className,
        client: node.clientWidth,
        scroll: node.scrollWidth,
      }))
      .slice(0, 30);
    const computedSurface = (selector: string) => {
      const el = [...document.querySelectorAll<HTMLElement>(selector)].find(
        visible,
      );
      if (!el) return null;
      const st = getComputedStyle(el);
      return {
        bg: st.backgroundColor,
        color: st.color,
        borderColor: st.borderColor,
      };
    };
    return {
      spec: current,
      readyEpoch: Number(
        document
          .querySelector("[data-layout-epoch]")
          ?.getAttribute("data-layout-epoch") ?? 0,
      ),
      width: innerWidth,
      height: innerHeight,
      theme: document.documentElement.dataset.theme ?? "",
      themeMode: document.documentElement.dataset.themeMode ?? "",
      sidebarSide:
        document
          .querySelector(".v2-shell")
          ?.getAttribute("data-sidebar-side") ?? null,
      surfaces: {
        body: {
          bg: getComputedStyle(document.body).backgroundColor,
          color: getComputedStyle(document.body).color,
        },
        sidebar: computedSurface(".v2-sidebar, .ai-sidebar"),
        header: computedSurface(".v2-app-header, .ai-conversation-header"),
        content: computedSurface(".v2-content, .ai-conversation"),
      },
      main,
      heading,
      header,
      body,
      reader,
      dialogHeader,
      topicNavigation,
      sources,
      aiHeader,
      aiReading,
      panel,
      libraryCards: document.querySelectorAll(".campus-facilities-card").length,
      wikiTopics: document.querySelectorAll(".wiki-topic-item").length,
      wikiTab: [
        ...document.querySelectorAll<HTMLElement>(
          '.knowledge-automatic-workspace [role="tab"]',
        ),
      ]
        .filter(visible)
        .map((node) => ({
          text: node.textContent?.trim(),
          selected: node.getAttribute("aria-selected"),
        })),
      sourceLinks: document.querySelectorAll(".knowledge-source-link").length,
      contentText:
        [
          ...document.querySelectorAll<HTMLElement>(
            ".v2-content, .ai-conversation",
          ),
        ].find(visible)?.textContent?.length ?? 0,
      calls: window.__SJTU_GALLERY_AUDIT__?.calls ?? [],
      unsupported: [...(window.__SJTU_GALLERY_AUDIT__?.unsupported ?? [])],
      warnings,
      errors: [...errors],
      allowedScrollRegions,
    };
  },
};
Object.assign(window, { layoutTest });
function Case({ spec }: { spec: Spec }) {
  const [ready, setReady] = useState(false);
  useLayoutEffect(() => {
    // 保留 WKWebView evaluate_js 的原生回传方法；只隔离业务 api.invoke。
    const nativeHost = window.pywebview;
    const runtime = installPreviewEnvironment(spec.view, spec.theme, "ready");
    for (const [view, title] of Object.entries(titles))
      pageTitles[view] = spec.long ? title + longText : title;
    localStorage.setItem("sjtu-main-sidebar-width", String(spec.sidebarWidth));
    localStorage.setItem("sjtu-main-sidebar-side", spec.sidebarSide);
    localStorage.setItem(
      "ai-chat-last-active",
      runtime.bridge.data.aiSession.id,
    );
    localStorage.setItem("sjtu.campus.panel-open", String(spec.panel));
    localStorage.setItem("sjtu.campus.panel-width", "500");
    localStorage.setItem("sjtu.campus.panel-tab", "facilities");
    const original = runtime.bridge.invoke;
    const isolatedHost = Object.create(nativeHost ?? null);
    isolatedHost.api = {
      ...nativeHost?.api,
      invoke: async (action: string, payload: Record<string, unknown> = {}) => {
        const response = await original(action, payload);
        return spec.long ? expand(response) : response;
      },
    };
    Object.defineProperty(window, "pywebview", {
      configurable: true,
      value: isolatedHost,
    });
    setReady(true);
    return () => {
      queueMicrotask(runtime.restore);
    };
  }, [spec]);
  if (!ready) return null;
  return (
    <div data-layout-epoch={spec.epoch}>
      <ToastProvider>
        <App />
      </ToastProvider>
    </div>
  );
}
function Fixture() {
  const [spec, setSpec] = useState<Spec | null>(null);
  select = setSpec;
  return spec ? <Case key={spec.epoch} spec={spec} /> : null;
}
createRoot(document.getElementById("root")!).render(<Fixture />);
