import { useState } from "react";
import { createRoot } from "react-dom/client";
import { CourseWikiBrowser } from "@/components/CourseWikiBrowser";
import { ToastProvider } from "@/components/Toast";
import { UserMemoryPanel } from "@/components/UserMemoryPanel";
import "@/productionStyles";

type Mode = "wiki" | "memory";
const errors: string[] = [];
window.addEventListener("error", (event) => errors.push(event.message));
window.addEventListener("unhandledrejection", (event) =>
  errors.push(
    String(event.reason instanceof Error ? event.reason.message : event.reason),
  ),
);
let selectMode: (mode: Mode) => void = () => {};
const nextFrame = () =>
  new Promise<void>((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
  );
function clickUI(selector: string) {
  const element = document.querySelector<HTMLButtonElement | HTMLAnchorElement>(
    selector,
  );
  if (!element) return false;
  element.click();
  return true;
}

export const knowledgeTest = {
  async show(mode: Mode) {
    if (!["wiki", "memory"].includes(mode)) throw new Error("验收界面无效");
    selectMode(mode);
    await nextFrame();
  },
  async theme(theme: "light" | "dark") {
    document.documentElement.dataset.theme = theme;
    await nextFrame();
  },
  openOverview: () => clickUI(".wiki-overview-link"),
  openCitation: () => clickUI(".knowledge-source-citation"),
  closeDocument: () => clickUI('[aria-label="关闭文件预览"]'),
  returnWiki: () => {
    const button = [
      ...document.querySelectorAll<HTMLButtonElement>("button"),
    ].find((item) => item.textContent === "返回 Wiki");
    button?.click();
    return Boolean(button);
  },
  metrics() {
    const root = document.documentElement;
    const main = document.querySelector<HTMLElement>("main");
    const reader = document.querySelector<HTMLElement>(
      '[aria-label="Markdown 正文预览"]',
    );
    const dialog = document.querySelector<HTMLElement>('[role="dialog"]');
    const rect = dialog?.getBoundingClientRect();
    const colors = [
      ...document.querySelectorAll<HTMLElement>(".wiki-topic-button"),
    ]
      .slice(0, 40)
      .map((button) => {
        const style = getComputedStyle(button);
        return {
          color: style.color,
          background: style.backgroundColor,
          kind: [...button.classList].find((name) =>
            /^wiki-topic-(concept|method|theory|practice)$/.test(name),
          ),
        };
      });
    return {
      mode: main?.dataset.mode,
      epoch: Number(main?.dataset.epoch ?? 0),
      theme: root.dataset.theme,
      width: innerWidth,
      bodyWidth: root.scrollWidth,
      noHorizontalOverflow: root.scrollWidth <= innerWidth + 1,
      errors: [...errors],
      directoryReady:
        document
          .querySelector('[aria-label="课程 Wiki 目录"]')
          ?.getAttribute("aria-busy") === "false",
      concepts: document.querySelectorAll(".wiki-topic-list .wiki-topic-item")
        .length,
      navigationConcepts: document.querySelectorAll(
        ".wiki-reader-topic-navigation button",
      ).length,
      topicButtonsBorderless: [
        ...document.querySelectorAll<HTMLElement>(".wiki-topic-button"),
      ].every((button) => {
        const style = getComputedStyle(button);
        return (
          [
            style.borderTopWidth,
            style.borderRightWidth,
            style.borderBottomWidth,
            style.borderLeftWidth,
          ].every((width) => parseFloat(width) === 0) &&
          style.boxShadow === "none"
        );
      }),
      courseOverviews: document.querySelectorAll(".wiki-overview-link").length,
      manualBatchButtons: [...document.querySelectorAll("button")].filter(
        (item) => /下一组|返回首组/.test(item.textContent ?? ""),
      ).length,
      sourceLinks: document.querySelectorAll(".knowledge-source-citation")
        .length,
      sourceHashExposed: /\[source:[a-zA-Z0-9_-]{8,64}\]/.test(
        reader?.innerText ?? "",
      ),
      readerTextLength: reader?.innerText.length ?? 0,
      readerOverflow: Boolean(
        reader && reader.scrollWidth > reader.clientWidth + 1,
      ),
      dialogInside: !rect || (rect.left >= -1 && rect.right <= innerWidth + 1),
      memoryItems: document.querySelectorAll(".user-memory-list > li").length,
      memoryManagementButtons: document.querySelectorAll(
        '.user-memory-list button[aria-label^="修改"], .user-memory-list button[aria-label^="忘记"]',
      ).length,
      memoryLibraryDisplayed:
        document
          .querySelector(".user-memory-list")
          ?.textContent?.includes("B200中区") ?? false,
      memoryReady: Boolean(document.querySelector(".user-memory-list")),
      colors,
    };
  },
};
Object.assign(window, { knowledgeTest });

function Fixture() {
  const [scene, setScene] = useState<{ mode: Mode | null; epoch: number }>({
    mode: null,
    epoch: 0,
  });
  selectMode = (mode) =>
    setScene((current) => ({ mode, epoch: current.epoch + 1 }));
  return (
    <ToastProvider>
      <main
        data-mode={scene.mode ?? "idle"}
        data-epoch={scene.epoch}
        style={{
          padding: "24px",
          maxWidth: "1240px",
          margin: "0 auto",
          minWidth: 0,
        }}
      >
        {scene.mode === "wiki" ? (
          <CourseWikiBrowser key={scene.epoch} />
        ) : scene.mode === "memory" ? (
          <UserMemoryPanel key={scene.epoch} />
        ) : null}
      </main>
    </ToastProvider>
  );
}
createRoot(document.getElementById("root")!).render(<Fixture />);
