import type { GalleryStep } from "./productGalleryScenes";
export type StepEvidence = {
  label: string;
  status: "running" | "passed" | "failed";
  detail: string;
  changed?: boolean;
  target?: string;
  before?: string;
  after?: string;
};
function boundedText(text: string, focus?: string) {
  const index = focus ? text.indexOf(focus) : -1;
  return text
    .slice(Math.max(0, index - 36))
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 160);
}
function targetEvidence(target: Element) {
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))
    return boundedText(
      target.tagName.toLowerCase() +
        "：" +
        ((target as HTMLInputElement).value || "（空）"),
    );
  const state = ["aria-expanded", "aria-pressed", "aria-selected"].flatMap(
    (name) => {
      const value = target.getAttribute(name);
      return value === null ? [] : [name + "=" + value];
    },
  );
  return boundedText(
    [
      target.tagName.toLowerCase(),
      ...state,
      target.getAttribute("aria-label") || target.textContent || "",
    ].join(" · "),
  );
}
function changedPageText(before: string, after: string) {
  let index = 0;
  while (
    index < before.length &&
    index < after.length &&
    before[index] === after[index]
  )
    index++;
  return {
    before:
      boundedText(before.slice(Math.max(0, index - 36))) || "（无页面文字）",
    after:
      boundedText(after.slice(Math.max(0, index - 36))) || "（无页面文字）",
  };
}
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
        (step.kind === "observe" || !("disabled" in e && e.disabled)) &&
        (!step.text ||
          (step.exact ? label === step.text : label.includes(step.text))) &&
        visible(e)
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
/** 播放只比较文字和对话框，完整控件与媒体审计仍由 pageEvidence 提供。 */
function stepEvidence(doc: Document) {
  const content = documents(doc)[0];
  return {
    text: (content.body?.innerText || "").slice(0, 6000),
    dialogs: content.querySelectorAll("[role='dialog'],[role='alertdialog']")
      .length,
  };
}
export function pageEvidence(doc: Document) {
  const content = documents(doc)[0];
  return {
    appFrameErrors: [...(doc.defaultView?.__SJTU_GALLERY_ERRORS__ || [])],
    text: (content.body?.innerText || "").slice(0, 6000),
    actions: [...(content.defaultView?.__SJTU_GALLERY_AUDIT__?.calls || [])],
    unsupported: [
      ...(content.defaultView?.__SJTU_GALLERY_AUDIT__?.unsupported || []),
    ],
    controls: Array.from(
      content.querySelectorAll<HTMLButtonElement>("button,[role='button']"),
    )
      .filter(visible)
      .map((button) => ({
        label: (button.getAttribute("aria-label") || button.textContent || "")
          .trim()
          .slice(0, 100),
        disabled:
          button.disabled || button.getAttribute("aria-disabled") === "true",
      }))
      .slice(0, 160),
    dialogs: content.querySelectorAll("[role='dialog'],[role='alertdialog']")
      .length,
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
export type GalleryPlaybackOptions = {
  typeCharacters?: boolean;
  reducedMotion?: boolean;
  /** 纵向展示只滚动内部容器，保持宿主页面位置。 */
  containScroll?: boolean;
};
export async function playGalleryStep(
  doc: Document,
  step: GalleryStep,
  signal: AbortSignal,
  highlight: (element: Element | null) => void | Promise<void>,
  speed = 1,
  maxWaitMs = 8000,
  options: GalleryPlaybackOptions = {},
): Promise<StepEvidence> {
  if (signal.aborted) throw new DOMException("播放已停止", "AbortError");
  if (step.skipIfVisible) {
    const achieved = documents(doc)
      .flatMap((current) =>
        Array.from(current.querySelectorAll(step.skipIfVisible!)),
      )
      .find((element) => {
        const rect = element.getBoundingClientRect();
        const view = element.ownerDocument.defaultView!;
        return (
          visible(element) &&
          rect.height > 0 &&
          rect.right > 0 &&
          rect.bottom > 0 &&
          rect.left < view.innerWidth &&
          rect.top < view.innerHeight
        );
      });
    if (achieved)
      return {
        label: step.label,
        status: "passed",
        detail: "目标区域已经可见，可继续操作",
        changed: false,
        after: targetEvidence(achieved),
      };
  }
  const before = stepEvidence(doc);
  const reducedMotion =
    options.reducedMotion ??
    Boolean(
      doc.defaultView?.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
    );
  const assertActive = () => {
    if (signal.aborted) throw new DOMException("播放已停止", "AbortError");
  };
  const awaitPosition = (positioning: Promise<void>) =>
    new Promise<void>((resolve, reject) => {
      let settled = false;
      const finish = (error?: unknown) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        signal.removeEventListener("abort", cancel);
        if (error === undefined) resolve();
        else reject(error);
      };
      const cancel = () => finish(new DOMException("播放已停止", "AbortError"));
      const timer = setTimeout(
        () => finish(new Error("鼠标定位超时，请重置演示")),
        maxWaitMs,
      );
      signal.addEventListener("abort", cancel, { once: true });
      positioning.then(
        () => finish(),
        (error) => finish(error),
      );
      if (signal.aborted) cancel();
    });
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
      const evidence = stepEvidence(doc);
      const matched = step.selector ? find(doc, step) : undefined;
      const matches = step.absent
        ? !matched
        : step.selector
          ? Boolean(
              matched &&
                (step.value === undefined ||
                  (matched as HTMLInputElement).value === step.value),
            )
          : Boolean(evidence.text.trim());
      if (
        matches &&
        ready(doc, step) &&
        (step.absent ||
          !step.text ||
          documents(doc).some((d) =>
            (d.body?.innerText || "").includes(step.text!),
          ))
      )
        return {
          label: step.label,
          status: "passed",
          detail: step.absent
            ? "指定内容已关闭或移除"
            : step.value !== undefined
              ? "实际字段值：" + (step.value || "（空）")
              : step.text
                ? "实际内容包含：" + step.text
                : "已呈现 " +
                  evidence.text.trim().length +
                  " 字符，" +
                  evidence.dialogs +
                  " 个窗口",
          changed: evidence.text !== before.text,
          after: step.absent
            ? "指定内容已关闭或移除"
            : matched
              ? boundedText(targetEvidence(matched), step.text)
              : boundedText(
                  documents(doc)
                    .map((current) => current.body?.innerText || "")
                    .find((text) => step.text && text.includes(step.text)) ||
                    evidence.text,
                  step.text,
                ),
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
  assertActive();
  target.scrollIntoView({
    block: "nearest",
    behavior: "instant",
    ...(options.containScroll ? { container: "nearest" } : {}),
  } as ScrollIntoViewOptions);
  try {
    const positioning = highlight(target);
    if (positioning) await awaitPosition(positioning);
    else if (!reducedMotion) await delay(300);
    assertActive();
    const targetIssue = () =>
      !target.isConnected
        ? "控件已移除，请重置或重新选择页面"
        : !visible(target) ||
            target.matches(":disabled,[aria-disabled='true']") ||
            (current.kind === "input" && target.hasAttribute("readonly"))
          ? "控件当前不可操作，请重置或重新选择页面"
          : null;
    const issue = targetIssue();
    if (issue) return { label: step.label, status: "failed", detail: issue };
    const operationBefore = stepEvidence(doc);
    const targetBefore = targetEvidence(target);
    if (current.kind === "input") {
      const input = target as
        | HTMLInputElement
        | HTMLTextAreaElement
        | HTMLSelectElement;
      const realm = input.ownerDocument.defaultView!;
      const isSelect = input.tagName === "SELECT";
      const setter = Object.getOwnPropertyDescriptor(
        isSelect
          ? realm.HTMLSelectElement.prototype
          : input.tagName === "TEXTAREA"
            ? realm.HTMLTextAreaElement.prototype
            : realm.HTMLInputElement.prototype,
        "value",
      )?.set;
      const desired = current.value ?? "复习";
      if (
        isSelect &&
        !Array.from((input as HTMLSelectElement).options).some(
          (option) =>
            option.value === desired &&
            !option.disabled &&
            !option.parentElement?.matches("optgroup:disabled"),
        )
      ) {
        return {
          label: step.label,
          status: "failed",
          detail: "该选项不存在或已禁用，请重新选择",
        };
      }
      const characters = Array.from(desired);
      const stride = Math.max(1, Math.ceil(characters.length / 32));
      const values =
        options.typeCharacters &&
        !isSelect &&
        !reducedMotion &&
        characters.length
          ? Array.from(
              { length: Math.ceil(characters.length / stride) },
              (_, index) => characters.slice(0, (index + 1) * stride).join(""),
            )
          : [desired];
      if (options.typeCharacters)
        input.focus(
          options.containScroll ? { preventScroll: true } : undefined,
        );
      for (let index = 0; index < values.length; index++) {
        if (index > 0) await delay(45);
        assertActive();
        const issue = targetIssue();
        if (issue)
          return { label: step.label, status: "failed", detail: issue };
        const value = values[index];
        const previousValue = input.value;
        setter?.call(input, value);
        const tracker = (
          input as HTMLInputElement & {
            _valueTracker?: { setValue: (value: string) => void };
          }
        )._valueTracker;
        tracker?.setValue(previousValue);
        input.dispatchEvent(
          new realm.InputEvent("input", {
            bubbles: true,
            inputType: value ? "insertText" : "deleteContentBackward",
            data: value || null,
          }),
        );
      }
      assertActive();
      input.dispatchEvent(new realm.Event("change", { bubbles: true }));
    } else {
      // 部分页签在 mousedown 激活；派发完整按压序列保留实际组件事件契约。
      const realm = target.ownerDocument.defaultView!;
      const box = target.getBoundingClientRect();
      const coordinates = {
        bubbles: true,
        cancelable: true,
        button: 0,
        clientX: box.left + box.width / 2,
        clientY: box.top + box.height / 2,
      };
      const Pointer = realm.PointerEvent || realm.MouseEvent;
      const pressEvents = [
        new Pointer("pointerdown", {
          ...coordinates,
          buttons: 1,
          pointerId: 1,
          pointerType: "mouse",
          isPrimary: true,
        }),
        new realm.MouseEvent("mousedown", { ...coordinates, buttons: 1 }),
        new Pointer("pointerup", {
          ...coordinates,
          buttons: 0,
          pointerId: 1,
          pointerType: "mouse",
          isPrimary: true,
        }),
        new realm.MouseEvent("mouseup", { ...coordinates, buttons: 0 }),
      ];
      for (const event of pressEvents) {
        target.dispatchEvent(event);
        // 按压处理器可能切页或停止演示，不向旧控件继续派发操作。
        assertActive();
        const issue = targetIssue();
        if (issue)
          return { label: step.label, status: "failed", detail: issue };
      }
      (target as HTMLElement).click();
    }
    await delay(reducedMotion ? 0 : 500);
    const after = stepEvidence(doc);
    const targetAfter = targetEvidence(target);
    const changed =
      operationBefore.text !== after.text ||
      operationBefore.dialogs !== after.dialogs ||
      targetBefore !== targetAfter;
    const transition =
      current.kind === "input" || operationBefore.text === after.text
        ? { before: targetBefore, after: targetAfter }
        : changedPageText(operationBefore.text, after.text);
    return {
      label: step.label,
      status: "passed",
      detail:
        "已触发 " +
        (
          target.getAttribute("aria-label") ||
          target.textContent?.trim() ||
          target.tagName
        ).slice(0, 90) +
        (changed ? "，已观察到变化" : "，当前内容未变化，继续观察后续结果"),
      target: target.tagName,
      changed,
      ...transition,
    };
  } finally {
    highlight(null);
  }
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
      try {
        if (isReady()) {
          cleanup();
          resolve();
          return;
        }
      } catch (error) {
        cleanup();
        reject(error);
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
