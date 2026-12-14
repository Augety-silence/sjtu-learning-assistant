// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { AIChatMessageBubble } from "@/components/AIChatMessageBubble";
import { cleanup, render, screen } from "@/test/render";

const props = {
  message: { id: "answer-empty", role: "assistant" as const, content: "   " },
  agentName: "学习 Agent",
  onOpenActivity: vi.fn(),
  onRevealAttachment: vi.fn(),
  showCodeLineNumbers: false,
};
afterEach(cleanup);
it("最终空回答给出可见结果提示，保留相邻非空回答", () => {
  render(
    <>
      <AIChatMessageBubble {...props} />
      <AIChatMessageBubble
        {...props}
        message={{
          ...props.message,
          id: "answer-text",
          content: "实际课程结论",
        }}
      />
    </>,
  );
  expect(screen.getByText(/未返回回答正文/)).toBeTruthy();
  expect(screen.getByText("实际课程结论")).toBeTruthy();
});
it("运行中的空占位不提前显示最终结果提示", () => {
  render(<AIChatMessageBubble {...props} running />);
  expect(screen.queryByText(/未返回回答正文/)).toBeNull();
});
