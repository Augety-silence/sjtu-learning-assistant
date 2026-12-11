// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { playGalleryStep } from "@/ui/product/productGalleryPlayback";

beforeEach(() => {
  vi.useFakeTimers();
  Object.defineProperty(document.body, "innerText", {
    configurable: true,
    get() {
      return this.textContent || "";
    },
  });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    x: 0,
    y: 0,
    width: 240,
    height: 36,
    top: 0,
    right: 240,
    bottom: 36,
    left: 0,
    toJSON() {},
  } as DOMRect);
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  document.body.innerHTML = "";
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("鼠标定位完成后才执行操作", () => {
  it("异步定位未完成时不点击，抵达后才记录点击结果", async () => {
    document.body.innerHTML = "<button>打开主题</button>";
    const order: string[] = [];
    document
      .querySelector("button")!
      .addEventListener("click", () => order.push("click"));
    let arrive!: () => void;
    const pending = playGalleryStep(
      document,
      { kind: "click", text: "打开主题", label: "打开" },
      new AbortController().signal,
      (element) => {
        if (!element) return;
        order.push("moving");
        return new Promise<void>((resolve) => {
          arrive = () => {
            order.push("arrived");
            resolve();
          };
        });
      },
      0.01,
      1000,
    );
    await vi.advanceTimersByTimeAsync(30);
    expect(order).toEqual(["moving"]);
    arrive();
    await vi.runAllTimersAsync();
    expect((await pending).status).toBe("passed");
    expect(order).toEqual(["moving", "arrived", "click"]);
  });
  it("取消立即结束未完成的定位，定位晚到不能再点击", async () => {
    document.body.innerHTML = "<button>打开主题</button>";
    const clicked = vi.fn();
    document.querySelector("button")!.addEventListener("click", clicked);
    let arrive!: () => void;
    const controller = new AbortController();
    const highlight = vi.fn((element: Element | null) =>
      element
        ? new Promise<void>((resolve) => {
            arrive = resolve;
          })
        : undefined,
    );
    const pending = playGalleryStep(
      document,
      { kind: "click", text: "打开主题", label: "打开" },
      controller.signal,
      highlight,
      0.01,
      1000,
    );
    const assertion = expect(pending).rejects.toMatchObject({
      name: "AbortError",
    });
    controller.abort();
    await assertion;
    expect(highlight).toHaveBeenLastCalledWith(null);
    arrive();
    await vi.runAllTimersAsync();
    expect(clicked).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });
  it.each(["disabled", "hidden", "removed"] as const)(
    "定位期间控件变为%s时停止操作并给出失败",
    async (change) => {
      document.body.innerHTML = "<button>打开主题</button>";
      const button = document.querySelector("button")!;
      const clicked = vi.fn();
      button.addEventListener("click", clicked);
      const pending = playGalleryStep(
        document,
        { kind: "click", text: "打开主题", label: "打开" },
        new AbortController().signal,
        (element) => {
          if (!element) return;
          return new Promise<void>((resolve) => {
            setTimeout(() => {
              if (change === "disabled") button.disabled = true;
              else if (change === "hidden") button.style.display = "none";
              else button.remove();
              resolve();
            }, 50);
          });
        },
        0.01,
        1000,
      );
      await vi.runAllTimersAsync();
      expect((await pending).status).toBe("failed");
      expect(clicked).not.toHaveBeenCalled();
    },
  );
});

describe("有界逐字输入与减少动效", () => {
  it("输入过程可见，最后保持完整 Unicode 内容", async () => {
    document.body.innerHTML = "<input>";
    const input = document.querySelector("input")!;
    const values: string[] = [];
    input.addEventListener("input", () => values.push(input.value));
    const pending = playGalleryStep(
      document,
      { kind: "input", selector: "input", value: "复习🙂", label: "输入" },
      new AbortController().signal,
      () => Promise.resolve(),
      1,
      1000,
      { typeCharacters: true, reducedMotion: false },
    );
    await vi.runAllTimersAsync();
    expect((await pending).status).toBe("passed");
    expect(values).toEqual(["复", "复习", "复习🙂"]);
    expect(input.value).toBe("复习🙂");
  });
  it("逐字输入中取消立即停止，不继续修改草稿", async () => {
    document.body.innerHTML = "<textarea></textarea>";
    const input = document.querySelector("textarea")!;
    const controller = new AbortController();
    const values: string[] = [];
    input.addEventListener("input", () => {
      values.push(input.value);
      controller.abort();
    });
    const pending = playGalleryStep(
      document,
      { kind: "input", selector: "textarea", value: "继续复习", label: "输入" },
      controller.signal,
      () => Promise.resolve(),
      1,
      1000,
      { typeCharacters: true, reducedMotion: false },
    );
    const assertion = expect(pending).rejects.toMatchObject({
      name: "AbortError",
    });
    await vi.runAllTimersAsync();
    await assertion;
    expect(values).toEqual(["继"]);
    expect(input.value).toBe("继");
    expect(vi.getTimerCount()).toBe(0);
  });
  it("减少动效一次呈现输入，无逐字等待", async () => {
    document.body.innerHTML = "<input>";
    const input = document.querySelector("input")!;
    const changed = vi.fn();
    input.addEventListener("input", changed);
    const pending = playGalleryStep(
      document,
      { kind: "input", selector: "input", value: "完整问题", label: "输入" },
      new AbortController().signal,
      () => {},
      1,
      1000,
      { typeCharacters: true, reducedMotion: true },
    );
    await vi.advanceTimersByTimeAsync(0);
    expect((await pending).status).toBe("passed");
    expect(input.value).toBe("完整问题");
    expect(changed).toHaveBeenCalledOnce();
    expect(vi.getTimerCount()).toBe(0);
  });
  it("定位没有结束时显示超时错误并清理监听", async () => {
    document.body.innerHTML = "<button>打开主题</button>";
    const controller = new AbortController();
    const remove = vi.spyOn(controller.signal, "removeEventListener");
    const highlight = vi.fn((element: Element | null) =>
      element ? new Promise<void>(() => {}) : undefined,
    );
    const pending = playGalleryStep(
      document,
      { kind: "click", text: "打开主题", label: "打开" },
      controller.signal,
      highlight,
      1,
      40,
    );
    const assertion = expect(pending).rejects.toThrow("鼠标定位超时");
    await vi.advanceTimersByTimeAsync(50);
    await assertion;
    expect(remove).toHaveBeenCalledWith("abort", expect.any(Function));
    expect(highlight).toHaveBeenLastCalledWith(null);
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe("已展开导航与真实展开操作", () => {
  it("目标导航可见时不点击隐藏的展开按钮", async () => {
    document.body.innerHTML =
      '<aside class="ai-sidebar">工作区</aside><button style="display:none" aria-label="打开对话导航">打开</button>';
    const click = vi.fn();
    document.querySelector("button")!.addEventListener("click", click);
    const result = await playGalleryStep(
      document,
      {
        kind: "click",
        selector: "button[aria-label='打开对话导航']",
        skipIfVisible: ".ai-sidebar",
        label: "导航",
      },
      new AbortController().signal,
      vi.fn(),
    );
    expect(result.status).toBe("passed");
    expect(result.detail).toContain("已经可见");
    expect(click).not.toHaveBeenCalled();
  });
  it("屏幕外的导航仍需要实际点击展开，缺失控件不能假通过", async () => {
    document.body.innerHTML =
      '<aside class="ai-sidebar">工作区</aside><button aria-label="打开对话导航">打开</button>';
    const nav = document.querySelector("aside")!,
      button = document.querySelector("button")!;
    vi.spyOn(nav, "getBoundingClientRect").mockReturnValue({
      x: -300,
      left: -300,
      right: -60,
      top: 0,
      bottom: 600,
      width: 240,
      height: 600,
    } as DOMRect);
    const clicked = vi.fn();
    button.addEventListener("click", clicked);
    const step = {
      kind: "click" as const,
      selector: "button[aria-label='打开对话导航']",
      skipIfVisible: ".ai-sidebar",
      label: "导航",
    };
    const pending = playGalleryStep(
      document,
      step,
      new AbortController().signal,
      vi.fn(),
      0.01,
      100,
    );
    await vi.runAllTimersAsync();
    expect((await pending).status).toBe("passed");
    expect(clicked).toHaveBeenCalledTimes(1);
    button.remove();
    const absent = playGalleryStep(
      document,
      step,
      new AbortController().signal,
      vi.fn(),
      0.01,
      100,
    );
    await vi.runAllTimersAsync();
    expect((await absent).status).toBe("failed");
  });
  it("已取消时也不能凭可见目标继续播放", async () => {
    document.body.innerHTML = '<aside class="ai-sidebar">工作区</aside>';
    const controller = new AbortController();
    controller.abort();
    await expect(
      playGalleryStep(
        document,
        { kind: "click", skipIfVisible: ".ai-sidebar", label: "导航" },
        controller.signal,
        vi.fn(),
      ),
    ).rejects.toMatchObject({ name: "AbortError" });
  });
});

it("纵向嵌入只定位内部滚动容器，输入聚焦不带动宿主页", async () => {
  document.body.innerHTML = "<input>";
  const input = document.querySelector("input")!;
  const focus = vi.spyOn(input, "focus");
  const pending = playGalleryStep(
    document,
    { kind: "input", selector: "input", value: "复习", label: "输入关键词" },
    new AbortController().signal,
    () => Promise.resolve(),
    0.01,
    1000,
    { typeCharacters: true, containScroll: true },
  );
  await vi.runAllTimersAsync();
  expect((await pending).status).toBe("passed");
  expect(input.scrollIntoView).toHaveBeenCalledWith({
    block: "nearest",
    behavior: "instant",
    container: "nearest",
  });
  expect(focus).toHaveBeenCalledWith({ preventScroll: true });
});

describe("配置演示的原生模型选项", () => {
  it("模型select一次选中完整值并派发一次change，不进行逐字输入", async () => {
    document.body.innerHTML =
      '<select aria-label="模型"><option value="old">原模型</option><option value="qwen">Qwen</option></select>';
    const select = document.querySelector("select")!;
    const inputs: string[] = [];
    const changed = vi.fn();
    select.addEventListener("input", () => inputs.push(select.value));
    select.addEventListener("change", changed);
    const result = playGalleryStep(
      document,
      { kind: "input", selector: "select", value: "qwen", label: "选择模型" },
      new AbortController().signal,
      () => {},
      0.01,
      1000,
      { typeCharacters: true },
    ).then(
      (value) => ({ value }),
      (error) => ({ error }),
    );
    await vi.runAllTimersAsync();
    const outcome = await result;
    expect("value" in outcome && outcome.value.status).toBe("passed");
    expect(select.value).toBe("qwen");
    expect(inputs).toEqual(["qwen"]);
    expect(changed).toHaveBeenCalledOnce();
  });
  it.each(["missing", "disabled"])(
    "不存在或禁用的%s选项有反馈，保留原值",
    async (kind) => {
      document.body.innerHTML =
        '<select><option value="old">原模型</option><option value="disabled" disabled>不可用</option></select>';
      const select = document.querySelector("select")!;
      const changed = vi.fn();
      select.addEventListener("change", changed);
      const result = playGalleryStep(
        document,
        { kind: "input", selector: "select", value: kind, label: "选择模型" },
        new AbortController().signal,
        () => {},
        0.01,
        1000,
        { typeCharacters: true },
      ).then(
        (value) => ({ value }),
        (error) => ({ error }),
      );
      await vi.runAllTimersAsync();
      const outcome = await result;
      expect("value" in outcome && outcome.value.status).toBe("failed");
      expect(select.value).toBe("old");
      expect(changed).not.toHaveBeenCalled();
    },
  );
  it("模型输入后取消不会触发晚到change", async () => {
    document.body.innerHTML =
      '<select><option value="old">原模型</option><option value="qwen">Qwen</option></select>';
    const select = document.querySelector("select")!;
    const controller = new AbortController();
    const changed = vi.fn();
    select.addEventListener("input", () => controller.abort());
    select.addEventListener("change", changed);
    const result = playGalleryStep(
      document,
      { kind: "input", selector: "select", value: "qwen", label: "选择模型" },
      controller.signal,
      () => {},
      0.01,
      1000,
    ).then(
      (value) => ({ value }),
      (error) => ({ error }),
    );
    await vi.runAllTimersAsync();
    const outcome = await result;
    expect("error" in outcome && outcome.error.name).toBe("AbortError");
    expect(changed).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe("按压期间取消与控件变更", () => {
  it.each(["pointerdown", "pointerup", "mouseup"])(
    "%s处理器取消播放后不继续发送按压或点击",
    async (cancelAt) => {
      document.body.innerHTML = "<button>打开资料</button>";
      const button = document.querySelector("button")!;
      const controller = new AbortController();
      const observed: string[] = [];
      const events = [
        "pointerdown",
        "mousedown",
        "pointerup",
        "mouseup",
        "click",
      ];
      for (const event of events) {
        button.addEventListener(event, () => {
          observed.push(event);
          if (event === cancelAt) controller.abort();
        });
      }
      const pending = playGalleryStep(
        document,
        { kind: "click", text: "打开资料", label: "打开" },
        controller.signal,
        () => {},
        0.01,
        1000,
      );
      const assertion = expect(pending).rejects.toMatchObject({
        name: "AbortError",
      });
      await vi.runAllTimersAsync();
      await assertion;
      expect(observed).toEqual(events.slice(0, events.indexOf(cancelAt) + 1));
      expect(vi.getTimerCount()).toBe(0);
    },
  );
  it.each(["removed", "disabled", "hidden"])(
    "按下切换页面使控件%s时不向旧控件发出点击",
    async (change) => {
      document.body.innerHTML = "<button>打开资料</button>";
      const button = document.querySelector("button")!;
      const clicked = vi.fn();
      button.addEventListener("click", clicked);
      button.addEventListener("mousedown", () => {
        if (change === "removed") button.remove();
        else if (change === "disabled")
          button.setAttribute("aria-disabled", "true");
        else button.hidden = true;
      });
      const pending = playGalleryStep(
        document,
        { kind: "click", text: "打开资料", label: "打开" },
        new AbortController().signal,
        () => {},
        0.01,
        1000,
      );
      await vi.runAllTimersAsync();
      expect((await pending).status).toBe("failed");
      expect(clicked).not.toHaveBeenCalled();
    },
  );
});
