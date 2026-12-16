// @vitest-environment jsdom
import { useRef, useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { AIFloatingMenu } from "@/components/AIFloatingMenu";
import { cleanup, render, screen, waitFor } from "@/test/render";

afterEach(cleanup);

function Harness({
  mounted = true,
  hidden = false,
  inert = false,
  onClose,
}: {
  mounted?: boolean;
  hidden?: boolean;
  inert?: boolean;
  onClose: () => void;
}) {
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(true);
  return (
    <>
      {mounted && (
        <div hidden={hidden} inert={inert || undefined}>
          <button ref={anchor} type="button">
            菜单入口
          </button>
        </div>
      )}
      {open && (
        <AIFloatingMenu
          anchorRef={anchor}
          onClose={() => {
            onClose();
            setOpen(false);
          }}
        >
          <section role="dialog" aria-label="操作菜单">
            菜单内容
          </section>
        </AIFloatingMenu>
      )}
    </>
  );
}

it("入口离开工作区后释放全局菜单", async () => {
  const close = vi.fn();
  const view = render(<Harness onClose={close} />);
  expect(screen.getByRole("dialog", { name: "操作菜单" })).toBeTruthy();
  expect(close).not.toHaveBeenCalled();
  view.rerender(<Harness mounted={false} onClose={close} />);
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "操作菜单" })).toBeNull(),
  );
  expect(close).toHaveBeenCalledOnce();
});

it.each(["hidden", "inert"] as const)(
  "入口被 %s 隐藏后释放全局菜单",
  async (attribute) => {
    const close = vi.fn();
    const view = render(<Harness onClose={close} />);
    expect(screen.getByRole("dialog", { name: "操作菜单" })).toBeTruthy();
    view.rerender(
      <Harness
        hidden={attribute === "hidden"}
        inert={attribute === "inert"}
        onClose={close}
      />,
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "操作菜单" })).toBeNull(),
    );
    expect(close).toHaveBeenCalledOnce();
  },
);
