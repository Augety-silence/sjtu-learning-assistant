// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { useChatMeasure } from "@/lib/useChatMeasure";

function MeasureHarness({
  threadWidth,
  conversationLeft = 0,
  threadLeft = 0,
}: {
  threadWidth: number;
  conversationLeft?: number;
  threadLeft?: number;
}) {
  const { conversationRef, readingStyle } = useChatMeasure(true, true);
  return (
    <section
      data-testid="conversation"
      ref={(node) => {
        if (node) {
          node.getBoundingClientRect = () =>
            ({ left: conversationLeft }) as DOMRect;
        }
        (conversationRef as { current: HTMLElement | null }).current = node;
      }}
      style={readingStyle}
    >
      <div
        className="ai-chat-thread"
        ref={(node) => {
          if (node) {
            Object.defineProperty(node, "clientWidth", {
              configurable: true,
              value: threadWidth,
            });
            Object.defineProperty(node, "clientLeft", {
              configurable: true,
              value: 0,
            });
            node.getBoundingClientRect = () =>
              ({ left: threadLeft }) as DOMRect;
          }
        }}
      />
    </section>
  );
}

describe("useChatMeasure", () => {
  const originalInnerWidth = window.innerWidth;

  afterEach(() => {
    cleanup();
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      value: originalInnerWidth,
    });
  });

  const setViewportWidth = (width: number) => {
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      value: width,
    });
  };

  it("uses 28px horizontal inset (14px each side) at narrow drawer widths (<700px)", () => {
    setViewportWidth(640);
    const { getByTestId } = render(<MeasureHarness threadWidth={640} />);
    const el = getByTestId("conversation");
    expect(el.style.getPropertyValue("--ai-reading-width")).toBe("612px");
    expect(el.style.getPropertyValue("--ai-reading-left")).toBe("14px");
  });

  it("keeps reading width and left aligned with a desktop scrollbar at narrow widths", () => {
    setViewportWidth(699);
    const { getByTestId } = render(<MeasureHarness threadWidth={684} />);
    const el = getByTestId("conversation");
    expect(el.style.getPropertyValue("--ai-reading-width")).toBe("656px");
    expect(el.style.getPropertyValue("--ai-reading-left")).toBe("14px");
  });

  it("uses 40px horizontal inset between 700px and 1199px", () => {
    setViewportWidth(700);
    const { getByTestId } = render(<MeasureHarness threadWidth={476} />);
    const el = getByTestId("conversation");
    expect(el.style.getPropertyValue("--ai-reading-width")).toBe("436px");
    expect(el.style.getPropertyValue("--ai-reading-left")).toBe("20px");
  });

  it("caps reading width at 780px and centers it with 64px minimum inset at >=1200px", () => {
    setViewportWidth(1280);
    const { getByTestId } = render(<MeasureHarness threadWidth={1032} />);
    const el = getByTestId("conversation");
    expect(el.style.getPropertyValue("--ai-reading-width")).toBe("780px");
    expect(el.style.getPropertyValue("--ai-reading-left")).toBe("126px");
  });
});
