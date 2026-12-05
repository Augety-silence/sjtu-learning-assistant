// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useRef, useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { Button as LegacyButton } from "@/components/ui/Button";
import { useModalFocus as LegacyFocus } from "@/lib/useModalFocus";
import { Button, Dialog, Field, Input, useModalFocus } from "@/ui";

afterEach(cleanup);

describe("组件库集成", () => {
  it("兼容入口与公共入口共用组件和焦点管理实例", () => {
    expect(LegacyButton).toBe(Button);
    expect(LegacyFocus).toBe(useModalFocus);
  });

  it("表单说明、错误与原生标签正确关联", () => {
    render(
      <Field label="邮箱" hint="使用模拟地址" error="格式错误" required>
        {(control) => <Input {...control} type="email" required />}
      </Field>,
    );
    const input = screen.getByLabelText("邮箱 *") as HTMLInputElement;
    expect(input.required).toBe(true);
    expect(input.getAttribute("aria-invalid")).toBe("true");
    const ids = input.getAttribute("aria-describedby")?.split(" ") ?? [];
    expect(ids.map((id) => document.getElementById(id)?.textContent)).toEqual([
      "使用模拟地址",
      "格式错误",
    ]);
  });

  it("弹窗自动聚焦、圈定Tab、Escape关闭并恢复触发点", async () => {
    function Example() {
      const [open, setOpen] = useState(false);
      const inputRef = useRef<HTMLInputElement>(null);
      return (
        <>
          <Button onClick={() => setOpen(true)}>打开</Button>
          <Dialog
            open={open}
            onOpenChange={setOpen}
            title="编辑"
            initialFocusRef={inputRef}
          >
            <Field label="名称">
              {(control) => <Input {...control} ref={inputRef} />}
            </Field>
            <Button onClick={() => setOpen(false)}>保存</Button>
          </Dialog>
        </>
      );
    }
    render(<Example />);
    const trigger = screen.getByRole("button", { name: "打开" });
    trigger.focus();
    fireEvent.click(trigger);
    const input = screen.getByLabelText("名称");
    await waitFor(() => expect(document.activeElement).toBe(input));
    const save = screen.getByRole("button", { name: "保存" });
    save.focus();
    fireEvent.keyDown(save, { key: "Tab" });
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "关闭弹窗" }),
    );
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(trigger);
    expect(trigger.closest("[inert]")).toBeNull();
  });
});
