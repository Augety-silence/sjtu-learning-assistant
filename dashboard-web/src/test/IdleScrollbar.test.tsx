// @vitest-environment jsdom
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useIdleScrollbar } from "@/lib/useIdleScrollbar";

function Surface() {
  const ref = useIdleScrollbar();
  return <div ref={ref} data-testid="scroll-area" />;
}
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
it("shows on interaction, keeps its DOM and hides after idle", () => {
  vi.useFakeTimers();
  const { getByTestId } = render(<Surface />);
  const element = getByTestId("scroll-area");
  expect(element.hasAttribute("data-scroll-active")).toBe(false);
  fireEvent.scroll(element);
  expect(element.dataset.scrollActive).toBe("true");
  act(() => vi.advanceTimersByTime(800));
  fireEvent.pointerMove(element);
  act(() => vi.advanceTimersByTime(800));
  expect(element.dataset.scrollActive).toBe("true");
  act(() => vi.advanceTimersByTime(201));
  expect(element.hasAttribute("data-scroll-active")).toBe(false);
  expect(getByTestId("scroll-area")).toBe(element);
});
it("does not hide in a scrollbar drag and cleans timers on unmount", () => {
  vi.useFakeTimers();
  const { getByTestId, unmount } = render(<Surface />);
  const element = getByTestId("scroll-area");
  fireEvent.pointerDown(element);
  act(() => vi.advanceTimersByTime(2000));
  expect(element.dataset.scrollActive).toBe("true");
  fireEvent.pointerUp(window);
  act(() => vi.advanceTimersByTime(1001));
  expect(element.hasAttribute("data-scroll-active")).toBe(false);
  fireEvent.pointerDown(element);
  fireEvent.blur(window);
  act(() => vi.advanceTimersByTime(1001));
  expect(element.hasAttribute("data-scroll-active")).toBe(false);
  fireEvent.scroll(element);
  unmount();
  expect(vi.getTimerCount()).toBe(0);
});
