// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { AIChatMessageBubble } from "@/components/AIChatMessageBubble";
import { MessageMarkdown } from "@/components/AIMarkdown";
import { act, cleanup, fireEvent, render, screen } from "@/test/render";

const probe = vi.hoisted(() => ({ calls: vi.fn(), fail: false }));
vi.mock("react-markdown", async (importOriginal) => {
  const original = await importOriginal<typeof import("react-markdown")>();
  return {
    ...original,
    default: (props: Parameters<typeof original.default>[0]) => {
      probe.calls(props.children);
      if (probe.fail && props.children === "此消息格式化失败")
        throw new Error("Markdown renderer failed");
      return original.default(props);
    },
  };
});
afterEach(() => {
  cleanup();
  probe.calls.mockClear();
  probe.fail = false;
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("消息格式化的隔离与原文保留", () => {
  it("极深引用直接呈现可展开原文，后续普通消息仍能阅读", () => {
    const content = "> ".repeat(1200) + "引用末尾的课程结论";
    const { container } = render(
      <>
        <MessageMarkdown content={content} />
        <MessageMarkdown content="**后续回答正常**" />
      </>,
    );
    expect(probe.calls.mock.calls.some((call) => call[0] === content)).toBe(
      false,
    );
    const summary = screen.getByText(/^展开原文/);
    fireEvent.click(summary);
    expect(summary.closest("details")?.open).toBe(true);
    expect(summary.closest("details")?.querySelector("pre")?.textContent).toBe(
      content,
    );
    expect(container.querySelector("strong")?.textContent).toBe("后续回答正常");
    expect(probe.calls).not.toHaveBeenCalledWith(content);
  });

  it("超长代码流不重复解析，原文和最后一行完整保留", () => {
    const content =
      "```python\n" + "print('课程内容')\n".repeat(2000) + "最后一行\n```";
    const view = render(
      <MessageMarkdown content={content} showCodeLineNumbers />,
    );
    view.rerender(
      <MessageMarkdown content={content + "\n后续内容"} showCodeLineNumbers />,
    );
    expect(probe.calls.mock.calls.length).toBe(0);
    expect(view.container.querySelectorAll(".ai-code-line")).toHaveLength(0);
    const summary = screen.getByText(/^展开原文/);
    fireEvent.click(summary);
    expect(summary.closest("details")?.querySelector("pre")?.textContent).toBe(
      content + "\n后续内容",
    );
  });

  it("长回答运行时直接保留全文，避免逐帧重新解析长前缀", () => {
    vi.useFakeTimers({
      toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"],
    });
    const content = "课程原文与代码。".repeat(4000) + "最后结论";
    const props = {
      message: { id: "stream-long", role: "assistant" as const, content },
      agentName: "学习 Agent",
      onOpenActivity: vi.fn(),
      onRevealAttachment: vi.fn(),
      showCodeLineNumbers: true,
    };
    const view = render(<AIChatMessageBubble {...props} running />);
    act(() => {
      vi.advanceTimersByTime(200);
    });
    expect(probe.calls.mock.calls.length).toBe(0);
    expect(view.container.querySelector("details pre")?.textContent).toBe(
      content,
    );
    view.rerender(<AIChatMessageBubble {...props} />);
    expect(view.container.querySelector("details pre")?.textContent).toBe(
      content,
    );
    expect(probe.calls.mock.calls.length).toBe(0);
  });

  it("超长用户消息只有一个全文入口并保留原文", () => {
    const content = "学生的原始问题。".repeat(4000);
    const view = render(
      <AIChatMessageBubble
        message={{ id: "user-long", role: "user", content }}
        agentName="学习 Agent"
        onOpenActivity={vi.fn()}
        onRevealAttachment={vi.fn()}
        showCodeLineNumbers={false}
      />,
    );
    expect(screen.queryByRole("button", { name: /展开全文/ })).toBeNull();
    fireEvent.click(screen.getByText(/^展开原文/));
    expect(view.container.querySelector("details")?.open).toBe(true);
    expect(view.container.querySelector("details pre")?.textContent).toBe(
      content,
    );
  });

  it("单条格式化异常保留原文，不移除相邻回答", () => {
    probe.fail = true;
    vi.spyOn(console, "error").mockImplementation(() => {});
    const view = render(
      <>
        <MessageMarkdown content="此消息格式化失败" />
        <MessageMarkdown content="**相邻回答**" />
      </>,
    );
    expect(screen.getByText(/无法格式化/)).toBeTruthy();
    fireEvent.click(screen.getByText(/^展开原文/));
    expect(view.container.querySelector("details pre")?.textContent).toBe(
      "此消息格式化失败",
    );
    expect(view.container.querySelector("strong")?.textContent).toBe(
      "相邻回答",
    );
  });

  it("普通未闭合代码保持现有格式化和图片安全规则", () => {
    const { container } = render(
      <MessageMarkdown
        content={"![课程](https://example.test/image)\n\n```js\nconst x = 1;"}
        showCodeLineNumbers
      />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("[图片：课程]")).toBeTruthy();
    expect(
      container.querySelector("pre code")?.textContent,
      container.innerHTML,
    ).toContain("const x = 1;");
    expect(container.querySelector("summary")).toBeNull();
  });

  it("支持 KaTeX 数学公式渲染且保持脚本清洗安全", () => {
    const { container } = render(
      <MessageMarkdown
        content={
          "行内公式 $E = mc^2$ 与块级公式：\n\n$$\n\\int_0^1 x^2\\,dx = \\frac{1}{3}\n$$\n\n<script>alert(1)</script>"
        }
      />,
    );
    expect(container.querySelector(".katex")).not.toBeNull();
    expect(container.querySelector(".katex-display")).not.toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });

  it("代码块展示语言标签与一键复制按钮", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    const { container } = render(
      <MessageMarkdown content={"```python\nprint('hello')\n```"} />,
    );
    expect(container.querySelector(".ai-code-block")).not.toBeNull();
    expect(screen.getByText("python")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "复制代码" }));
    expect(writeText).toHaveBeenCalledWith("print('hello')");
  });
});
