// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { type ComponentProps, createRef, useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AIChatComposer } from "@/components/AIChatComposer";

beforeEach(() => {
  document.documentElement.dataset.uiRelease = "2";
});
afterEach(() => {
  cleanup();
  document.documentElement.dataset.uiRelease = "classic";
});
vi.mock("@/components/AIVoiceInput", () => ({
  AIVoiceInput: ({ onStatus }: { onStatus: (value: string) => void }) => (
    <button type="button" onClick={() => onStatus("识别完成")}>
      仿真语音提示
    </button>
  ),
}));

const base: ComponentProps<typeof AIChatComposer> = {
  draft: "",
  error: null,
  attachmentBusy: false,
  attachments: [],
  active: true,
  presets: [
    {
      id: "general",
      name: "综合助理",
      description: "按需调用工具",
      allowed_tools: [],
      is_default: true,
    },
  ],
  selectedPresetId: "general",
  model: "auto",
  depth: "standard",
  models: [{ value: "auto", label: "自动" }],
  depths: [{ value: "standard", label: "标准" }],
  hasMessages: true,
  sendShortcut: "enter",
  textareaRef: createRef(),
  onDraftChange: vi.fn(),
  onSelectPreset: vi.fn(),
  onModelChange: vi.fn(),
  onDepthChange: vi.fn(),
  onPickAttachment: vi.fn(),
  onRemoveAttachment: vi.fn(),
  onSubmit: vi.fn(),
};

it("超限粘贴保留全文并阻止点击、键盘和表单发送，精简后恢复", () => {
  const submit = vi.fn();
  function Composer() {
    const [draft, setDraft] = useState("");
    return (
      <AIChatComposer
        {...base}
        draft={draft}
        onDraftChange={setDraft}
        onSubmit={submit}
      />
    );
  }
  render(<Composer />);
  const input = screen.getByLabelText("输入问题") as HTMLTextAreaElement;
  const long = "课程资料".repeat(1000) + "末";
  fireEvent.change(input, { target: { value: long } });
  expect(input.value).toBe(long);
  expect(
    screen.getByRole("button", { name: "发送消息" }).hasAttribute("disabled"),
  ).toBe(true);
  expect(screen.getByText(/超出 1 字/)).toBeTruthy();
  fireEvent.keyDown(input, { key: "Enter" });
  fireEvent.submit(input.closest("form")!);
  expect(submit).not.toHaveBeenCalled();
  const valid = long.slice(0, 4000);
  fireEvent.change(input, { target: { value: valid } });
  expect(screen.queryByText(/超出 1 字/)).toBeNull();
  expect(
    screen.getByRole("button", { name: "发送消息" }).hasAttribute("disabled"),
  ).toBe(false);
  fireEvent.keyDown(input, { key: "Enter" });
  expect(submit).toHaveBeenCalledExactlyOnceWith(valid);
});

it("恢复的长草稿不会绕过长度保护，原文和附件保留", () => {
  const submit = vi.fn();
  const long = "复习".repeat(2001);
  render(
    <AIChatComposer
      {...base}
      draft={long}
      onSubmit={submit}
      attachments={[
        { id: 1, name: "讲义.docx", text_status: "ready" } as ComponentProps<
          typeof AIChatComposer
        >["attachments"][number],
      ]}
    />,
  );
  expect((screen.getByLabelText("输入问题") as HTMLTextAreaElement).value).toBe(
    long,
  );
  expect(screen.getByText("讲义.docx")).toBeTruthy();
  expect(screen.getByText(/超出 2 字/)).toBeTruthy();
  fireEvent.submit(screen.getByLabelText("输入问题").closest("form")!);
  expect(submit).not.toHaveBeenCalled();
});

it("与后端一致按Unicode字符计数，不把4000个emoji误判超限", () => {
  const submit = vi.fn();
  const valid = "📚".repeat(4000);
  const { rerender } = render(
    <AIChatComposer {...base} draft={valid} onSubmit={submit} />,
  );
  expect(
    screen.getByRole("button", { name: "发送消息" }).hasAttribute("disabled"),
  ).toBe(false);
  fireEvent.keyDown(screen.getByLabelText("输入问题"), { key: "Enter" });
  expect(submit).toHaveBeenCalledExactlyOnceWith(valid);
  rerender(<AIChatComposer {...base} draft={valid + "📚"} onSubmit={submit} />);
  expect(
    screen.getByRole("button", { name: "发送消息" }).hasAttribute("disabled"),
  ).toBe(true);
  expect(screen.getByText(/超出 1 字/)).toBeTruthy();
});

it("发送错误不会被此前语音完成提示遮住", () => {
  const { rerender } = render(<AIChatComposer {...base} />);
  fireEvent.click(screen.getByRole("button", { name: "仿真语音提示" }));
  expect(screen.getByText("识别完成")).toBeTruthy();
  rerender(<AIChatComposer {...base} error="附件上下文超过可用容量" />);
  expect(screen.getByText("附件上下文超过可用容量")).toBeTruthy();
  expect(screen.queryByText("识别完成")).toBeNull();
});
