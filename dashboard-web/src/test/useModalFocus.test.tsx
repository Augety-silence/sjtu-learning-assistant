// @vitest-environment jsdom

import { useRef } from "react";
import { createPortal } from "react-dom";
import { afterEach, describe, expect, it } from "vitest";
import { useModalFocus } from "@/lib/useModalFocus";
import { cleanup, render, waitFor } from "@/test/render";

afterEach(cleanup);

function TestModal({ label }: { label: string }) {
  const dialogRef = useRef<HTMLDivElement>(null);
  useModalFocus(dialogRef, () => undefined, {
    shouldRestoreFocus: () => false,
  });
  return createPortal(
    <div data-modal-layer="">
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
      >
        <button type="button">close</button>
      </div>
    </div>,
    document.body,
  );
}

describe("useModalFocus background ownership", () => {
  it("keeps the page locked when overlapping modals close out of order", async () => {
    const view = render(
      <div>
        <TestModal key="first" label="first" />
        <TestModal key="second" label="second" />
      </div>,
    );

    await waitFor(() =>
      expect(view.container.hasAttribute("inert")).toBe(true),
    );
    expect(view.container.getAttribute("aria-hidden")).toBe("true");
    const layers = document.querySelectorAll<HTMLElement>("[data-modal-layer]");
    expect(layers).toHaveLength(2);
    expect(layers[0].hasAttribute("inert")).toBe(true);
    expect(layers[1].hasAttribute("inert")).toBe(false);

    view.rerender(
      <div>
        <TestModal key="second" label="second" />
      </div>,
    );
    expect(view.container.hasAttribute("inert")).toBe(true);
    expect(view.container.getAttribute("aria-hidden")).toBe("true");

    view.rerender(<div />);
    await waitFor(() =>
      expect(view.container.hasAttribute("inert")).toBe(false),
    );
    expect(view.container.hasAttribute("aria-hidden")).toBe(false);
  });
});

function HeadingFocusModal({ label }: { label: string }) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  useModalFocus(dialogRef, () => undefined, {
    initialFocusRef: headingRef,
    shouldRestoreFocus: () => false,
  });
  return createPortal(
    <div data-modal-layer="">
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
      >
        <h2 ref={headingRef} tabIndex={-1}>
          {label} heading
        </h2>
        <button type="button">{label} first</button>
        <button type="button">{label} last</button>
      </div>
    </div>,
    document.body,
  );
}

describe("useModalFocus non-tabbable initial focus", () => {
  it.each([
    { shiftKey: true, target: "last" },
    { shiftKey: false, target: "first" },
  ])(
    "routes Tab from the initial heading to $target (shift=$shiftKey)",
    async ({ shiftKey, target }) => {
      const view = render(<HeadingFocusModal label="guide" />);
      const heading = view.getByRole("heading", { name: "guide heading" });
      await waitFor(() => expect(document.activeElement).toBe(heading));
      const event = new KeyboardEvent("keydown", {
        key: "Tab",
        shiftKey,
        bubbles: true,
        cancelable: true,
      });
      heading.dispatchEvent(event);
      expect(event.defaultPrevented).toBe(true);
      expect(document.activeElement).toBe(
        view.getByRole("button", { name: `guide ${target}` }),
      );
    },
  );

  it("keeps the top modal in control when its initial heading is non-tabbable", async () => {
    const view = render(
      <>
        <HeadingFocusModal label="outer" />
        <HeadingFocusModal label="inner" />
      </>,
    );
    const heading = view.getByRole("heading", { name: "inner heading" });
    await waitFor(() => expect(document.activeElement).toBe(heading));
    const event = new KeyboardEvent("keydown", {
      key: "Tab",
      shiftKey: true,
      bubbles: true,
      cancelable: true,
    });
    heading.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(
      view.getByRole("button", { name: "inner last" }),
    );
  });
});
