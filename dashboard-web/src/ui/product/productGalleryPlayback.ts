import type { GalleryStep } from "./productGalleryScenes";
export type StepEvidence = {
  label: string;
  status: "running" | "passed" | "failed";
  detail: string;
  changed?: boolean;
  target?: string;
};
function visible(element: Element) {
  const style = element.ownerDocument.defaultView!.getComputedStyle(element);
  return (
    style.display !== "none" &&
    style.visibility !== "hidden" &&
    !element.closest("[hidden],[inert]") &&
    element.getBoundingClientRect().width > 0
  );
}
function documents(doc: Document): Document[] {
  const frame = doc.querySelector("iframe");
  try {
    return frame?.contentDocument ? [frame.contentDocument, doc] : [doc];
  } catch {
    return [doc];
  }
}
function find(doc: Document, step: GalleryStep): Element | undefined {
  for (const current of documents(doc)) {
    const scope = step.scope ? current.querySelector(step.scope) : current;
    if (!scope) continue;
    const options = Array.from(
      scope.querySelectorAll(
        step.selector ||
          (step.kind === "click"
            ? "button,[role='button']"
            : "button,[role='button'],input,textarea,select"),
      ),
    );
    const target = options.find((e) => {
      const label = (
        (step.kind === "observe"
          ? e.textContent
          : e.getAttribute("aria-label") || e.textContent) || ""
      ).trim();
      return (
        visible(e) &&
        !("disabled" in e && e.disabled) &&
        (!step.text ||
          (step.exact ? label === step.text : label.includes(step.text)))
      );
    });
    if (target) return target;
  }
}
function painted(canvas: HTMLCanvasElement) {
  try {
    if (!canvas.width || !canvas.height) return false;
    const context = canvas.getContext("2d");
    if (!context) return false;
    const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
    for (let offset = 0; offset < pixels.length; offset += 4) {
      if (
        pixels[offset + 3] > 0 &&
        (pixels[offset] < 240 ||
          pixels[offset + 1] < 240 ||
          pixels[offset + 2] < 240)
      )
        return true;
    }
  } catch {}
  return false;
}
function ready(doc: Document, step: GalleryStep) {
  if (!step.readiness) return true;
  return documents(doc).some((current) => {
    if (step.readiness === "pdf-painted") {
      return (
        !/PDF 页面加载失败|第 \d+ 页渲染失败/.test(
          current.body?.innerText || "",
        ) &&
        Array.from(
          current.querySelectorAll<HTMLCanvasElement>(
            ".pdf-rendered-page canvas",
          ),
        ).some(painted)
      );
    }
    const video = current.querySelector("video");
    return Boolean(
      video &&
        !video.error &&
        video.readyState >= 2 &&
        Number.isFinite(video.duration) &&
        video.duration > 0 &&
        (step.readiness !== "video-playing" ||
          (!video.paused && video.currentTime > 0)),
    );
  });
}
export function pageEvidence(doc: Document) {
  const content = documents(doc)[0];
  return {
    text: (content.body?.innerText || "").slice(0, 6000),
    dialogs: content.querySelectorAll("[role='dialog']").length,
    alerts: content.querySelectorAll("[role='alert']").length,
    width: content.documentElement.scrollWidth,
    viewport: content.defaultView?.innerWidth || 0,
    media: {
      videos: Array.from(content.querySelectorAll("video")).map((video) => ({
        readyState: video.readyState,
        currentTime: video.currentTime,
        duration: Number.isFinite(video.duration) ? video.duration : null,
        paused: video.paused,
        error: video.error?.code || null,
      })),
      pdf: {
        canvases: Array.from(content.querySelectorAll("canvas")).filter(
          (canvas) => canvas.width > 0 && canvas.height > 0,
        ).length,
        loadError:
          /PDF页面加载失败|PDF 页面加载失败|文档加载失败|第 \d+ 页渲染失败/.test(
            content.body?.innerText || "",
          ),
      },
    },
    errors: documents(doc).flatMap(
      (d) => d.defaultView?.__SJTU_GALLERY_ERRORS__ || [],
    ),
  };
}
export async function playGalleryStep(
  doc: Document,
  step: GalleryStep,
  signal: AbortSignal,
  highlight: (element: Element | null) => void,
  speed = 1,
  maxWaitMs = 8000,
): Promise<StepEvidence> {
  const before = pageEvidence(doc);
  const delay = (ms: number) =>
    new Promise<void>((resolve, reject) => {
      const finish = () => {
        signal.removeEventListener("abort", cancel);
        resolve();
      };
      const timer = setTimeout(finish, ms * speed);
      const cancel = () => {
        clearTimeout(timer);
        signal.removeEventListener("abort", cancel);
        reject(new DOMException("播放已停止", "AbortError"));
      };
      signal.addEventListener("abort", cancel, { once: true });
      if (signal.aborted) cancel();
    });
  if (step.kind === "observe") {
    for (
      let i = 0;
      i < Math.max(1, Math.ceil(maxWaitMs / (160 * speed)));
      i++
    ) {
      if (signal.aborted) throw new DOMException("播放已停止", "AbortError");
      const evidence = pageEvidence(doc);
      const matched = step.selector ? find(doc, step) : undefined;
      const matches = step.absent
        ? !matched
        : step.selector
          ? Boolean(
              matched &&
                (!step.value ||
                  (matched as HTMLInputElement).value === step.value),
            )
          : Boolean(evidence.text.trim());
      if (
        matches &&
        ready(doc, step) &&
        (!step.text ||
          documents(doc).some((d) =>
            (d.body?.innerText || "").includes(step.text!),
          ))
      )
        return {
          label: step.label,
          status: "passed",
          detail: step.text
            ? "实际内容包含：" + step.text
            : "已呈现 " +
              evidence.text.trim().length +
              " 字符，" +
              evidence.dialogs +
              " 个窗口",
          changed: evidence.text !== before.text,
        };
      await delay(160);
    }
    return {
      label: step.label,
      status: "failed",
      detail: step.readiness
        ? "媒体尚未达到实际加载/绘制要求：" + step.readiness
        : step.text
          ? "未在页面中找到：" + step.text
          : "当前页面未呈现可见文字",
    };
  }
  let current = step;
  if (step.kind === "explore" || step.kind === "explore-input") {
    const input = find(doc, {
      ...step,
      selector:
        "input:not([type='checkbox']):not([type='hidden']):not([type='password']),textarea",
      text: undefined,
    });
    current =
      step.kind === "explore-input" && input
        ? {
            ...step,
            kind: "input",
            selector:
              "input:not([type='checkbox']):not([type='hidden']):not([type='password']),textarea",
            value: "复习",
          }
        : {
            ...step,
            kind: "click",
            selector:
              "main button:not([disabled]),[role='dialog'] button:not([disabled]),button:not([disabled])",
          };
  }
  let target: Element | undefined;
  for (let i = 0; i < Math.max(1, Math.ceil(maxWaitMs / (160 * speed))); i++) {
    target = find(doc, current);
    if (target) break;
    await delay(160);
  }
  if (!target)
    return {
      label: step.label,
      status: "failed",
      detail:
        "当前页面没有该可操作控件：" + (current.text || current.selector || ""),
    };
  target.scrollIntoView({ block: "nearest", behavior: "instant" });
  highlight(target);
  await delay(300);
  if (current.kind === "input") {
    const input = target as HTMLInputElement;
    const realm = input.ownerDocument.defaultView!;
    const setter = Object.getOwnPropertyDescriptor(
      input.tagName === "TEXTAREA"
        ? realm.HTMLTextAreaElement.prototype
        : realm.HTMLInputElement.prototype,
      "value",
    )?.set;
    const previousValue = input.value;
    setter?.call(input, current.value || "复习");
    const tracker = (
      input as HTMLInputElement & {
        _valueTracker?: { setValue: (value: string) => void };
      }
    )._valueTracker;
    tracker?.setValue(previousValue);
    input.dispatchEvent(
      new realm.InputEvent("input", {
        bubbles: true,
        inputType: "insertText",
        data: current.value || "复习",
      }),
    );
    input.dispatchEvent(new realm.Event("change", { bubbles: true }));
  } else (target as HTMLElement).click();
  await delay(500);
  highlight(null);
  const after = pageEvidence(doc);
  return {
    label: step.label,
    status: "passed",
    detail:
      "已操作 " +
      (
        target.getAttribute("aria-label") ||
        target.textContent?.trim() ||
        target.tagName
      ).slice(0, 90),
    target: target.tagName,
    changed: before.text !== after.text || before.dialogs !== after.dialogs,
  };
}

export function waitForGalleryReady(
  isReady: () => boolean,
  signal: AbortSignal,
  timeoutMs = 10000,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const started = Date.now();
    let timer: ReturnType<typeof setTimeout>;
    const cleanup = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", abort);
    };
    const abort = () => {
      cleanup();
      reject(new DOMException("播放已停止", "AbortError"));
    };
    const poll = () => {
      if (signal.aborted) {
        abort();
        return;
      }
      if (isReady()) {
        cleanup();
        resolve();
        return;
      }
      if (Date.now() - started >= timeoutMs) {
        cleanup();
        reject(new Error("页面加载超时"));
        return;
      }
      timer = setTimeout(poll, 80);
    };
    signal.addEventListener("abort", abort, { once: true });
    poll();
  });
}
