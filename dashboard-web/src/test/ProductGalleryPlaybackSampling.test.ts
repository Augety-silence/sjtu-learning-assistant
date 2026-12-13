// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  pageEvidence,
  playGalleryStep,
} from "@/ui/product/productGalleryPlayback";

beforeEach(() => {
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
    left: 0,
    right: 240,
    bottom: 36,
    toJSON() {},
  } as DOMRect);
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  document.body.innerHTML = "";
  delete window.__SJTU_GALLERY_AUDIT__;
  vi.restoreAllMocks();
});
function fillUnrelated() {
  const fragment = document.createDocumentFragment();
  for (let index = 0; index < 320; index++) {
    const button = document.createElement("button");
    button.dataset.unrelated = "true";
    button.textContent = "其他操作" + index;
    fragment.append(button);
  }
  document.body.append(fragment);
}
const play = (step: Parameters<typeof playGalleryStep>[1]) =>
  playGalleryStep(
    document,
    step,
    new AbortController().signal,
    () => {},
    0.01,
    100,
    { reducedMotion: true },
  );

describe("播放采样不重复审计无关控件", () => {
  it("精确观察输出只检查目标，不遍历日历等无关按钮样式", async () => {
    fillUnrelated();
    const output = document.createElement("output");
    output.id = "connection";
    output.textContent = "新增课程";
    document.body.append(output);
    const styles = vi.spyOn(window, "getComputedStyle");
    const result = await play({
      kind: "observe",
      selector: "#connection",
      text: "新增课程",
      label: "观察连接",
    });
    const unrelated = styles.mock.calls.filter(([element]) =>
      element.hasAttribute("data-unrelated"),
    ).length;
    console.info("sampling-observe", {
      total: styles.mock.calls.length,
      unrelated,
    });
    expect(result.status).toBe("passed");
    expect(result.detail).toContain("实际内容包含：新增课程");
    expect(unrelated).toBe(0);
    expect(styles.mock.calls.length).toBeLessThanOrEqual(2);
  });
  it("点击末尾精确目标保留变化回执，不采样无关按钮样式", async () => {
    fillUnrelated();
    const target = document.createElement("button");
    target.textContent = "连接课程";
    target.onclick = () => {
      target.textContent = "课程已连接";
    };
    document.body.append(target);
    const styles = vi.spyOn(window, "getComputedStyle");
    const result = await play({
      kind: "click",
      text: "连接课程",
      exact: true,
      label: "连接",
    });
    const unrelated = styles.mock.calls.filter(([element]) =>
      element.hasAttribute("data-unrelated"),
    ).length;
    console.info("sampling-click", {
      total: styles.mock.calls.length,
      unrelated,
    });
    expect(result.status).toBe("passed");
    expect(result.changed).toBe(true);
    expect(result.detail).toContain("已观察到变化");
    expect(result.before).toContain("连接课程");
    expect(result.after).toContain("课程已连接");
    expect(unrelated).toBe(0);
    expect(styles.mock.calls.length).toBeLessThanOrEqual(12);
  });
  it("同名隐藏与禁用候选不会被点击，仍匹配真实可访问名称", async () => {
    document.body.innerHTML =
      '<button style="display:none" aria-label="执行">隐藏</button>' +
      '<div hidden><button aria-label="执行">祖先隐藏</button></div>' +
      '<button disabled aria-label="执行">禁用</button>' +
      '<button id="valid" aria-label="执行">图标</button>';
    const invalid = vi.fn(),
      valid = vi.fn();
    for (const button of document.querySelectorAll("button"))
      button.addEventListener("click", button.id === "valid" ? valid : invalid);
    const result = await play({
      kind: "click",
      text: "执行",
      exact: true,
      label: "点击可用项",
    });
    expect(result.status).toBe("passed");
    expect(valid).toHaveBeenCalledOnce();
    expect(invalid).not.toHaveBeenCalled();
  });
  it("精确观察仍忽略隐藏目标，保留缺失语义", async () => {
    document.body.innerHTML = '<output id="closed" hidden>关闭结果</output>';
    const result = await play({
      kind: "observe",
      selector: "#closed",
      text: "关闭结果",
      absent: true,
      label: "确认关闭",
    });
    expect(result.status).toBe("passed");
    expect(result.detail).toBe("指定内容已关闭或移除");
  });
  it("外部完整审计仍检查全部控件样式并保留调用、禁用和窗口信息", () => {
    document.body.innerHTML =
      '<button>可用项</button><button disabled>禁用项</button><button hidden>隐藏项</button><section role="dialog">配置</section>';
    window.__SJTU_GALLERY_AUDIT__ = {
      calls: ["native_calendar_connect"],
      unsupported: new Set(["unknown"]),
    };
    const styles = vi.spyOn(window, "getComputedStyle");
    const evidence = pageEvidence(document);
    expect(styles.mock.calls.length).toBe(3);
    expect(evidence.controls.map((control) => control.label)).toEqual([
      "可用项",
      "禁用项",
    ]);
    expect(evidence.controls[1].disabled).toBe(true);
    expect(evidence.actions).toEqual(["native_calendar_connect"]);
    expect(evidence.unsupported).toEqual(["unknown"]);
    expect(evidence.dialogs).toBe(1);
  });
});
