// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, expect, it } from "vitest";

afterEach(() => {
  document.body.innerHTML = "";
  document.querySelector("#matrix-test-style")?.remove();
});
it("matrix默认跟随视口，1440桌面对照仅进入有界可滚动容器并可切回", () => {
  const html = readFileSync(resolve("v2-matrix.html"), "utf8");
  const parsed = new DOMParser().parseFromString(html, "text/html");
  const style = document.createElement("style");
  style.id = "matrix-test-style";
  style.textContent = parsed.querySelector("style")!.textContent;
  document.head.append(style);
  document.body.innerHTML = parsed.body.innerHTML;
  const script = Array.from(parsed.querySelectorAll("script")).find(
    (script) => !script.src,
  )!.textContent!;
  new Function("document", script)(document);
  const frame = document.querySelector<HTMLIFrameElement>("#preview")!;
  const container = document.querySelector<HTMLElement>(
    ".matrix-preview-scroll",
  )!;
  const buttons = document.querySelectorAll<HTMLButtonElement>(
    ".matrix-toolbar button",
  );
  expect(document.querySelector(".matrix-toolbar p")!.textContent).toContain(
    "横向滚动",
  );
  expect(getComputedStyle(frame).width).toBe("100%");
  expect(getComputedStyle(container).overflow).toBe("auto");
  buttons[1].click();
  expect(container.dataset.mode).toBe("desktop");
  expect(getComputedStyle(frame).width).toBe("1440px");
  expect(buttons[1].getAttribute("aria-pressed")).toBe("true");
  buttons[0].click();
  expect(getComputedStyle(frame).width).toBe("100%");
  expect(buttons[0].getAttribute("aria-pressed")).toBe("true");
});
