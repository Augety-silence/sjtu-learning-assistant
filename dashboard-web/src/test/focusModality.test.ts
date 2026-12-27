// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { installFocusModalityTracker } from "@/lib/focusModality";

describe("focusModality & global focus ring hygiene", () => {
  let cleanup: (() => void) | null = null;

  afterEach(() => {
    cleanup?.();
    cleanup = null;
    delete document.documentElement.dataset.inputModality;
  });

  it("defaults to pointer modality, enables keyboard on Tab, and resets on pointerdown", () => {
    cleanup = installFocusModalityTracker(document, window);
    expect(document.documentElement.dataset.inputModality).toBe("pointer");

    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab" }));
    expect(document.documentElement.dataset.inputModality).toBe("keyboard");

    window.dispatchEvent(new MouseEvent("mousedown"));
    expect(document.documentElement.dataset.inputModality).toBe("pointer");
  });

  it("does not switch to keyboard modality when moving cursor inside text inputs", () => {
    cleanup = installFocusModalityTracker(document, window);
    const input = document.createElement("input");
    input.type = "search";
    document.body.appendChild(input);

    input.dispatchEvent(
      new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }),
    );
    expect(document.documentElement.dataset.inputModality).toBe("pointer");

    input.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Tab", bubbles: true }),
    );
    expect(document.documentElement.dataset.inputModality).toBe("keyboard");

    input.remove();
  });

  it("removes harsh black/blue outline rings from search bars, selects, dialogs, and Wiki reader", () => {
    const readCss = (rel: string) =>
      readFileSync(resolve(process.cwd(), "src", rel), "utf8");

    const controlFocus = readCss("v2/control-focus.css");
    expect(controlFocus).toContain(
      ':root[data-ui-release="2"]:not([data-input-modality="keyboard"]) *:is(:focus, :focus-visible)',
    );
    expect(controlFocus).toContain('[role="dialog"]');
    expect(controlFocus).not.toMatch(
      /outline:\s*2px\s+solid\s+var\(--focus-ring\)/,
    );

    const wikiCss = readCss("components/knowledge-reading.css");
    expect(wikiCss).not.toContain("#507acd");
    expect(wikiCss).not.toMatch(
      /\.wiki-field:focus-within\s*\{[^}]*(outline:\s*2px|border-color|box-shadow)/,
    );

    const designCss = readCss("v2/design.css");
    expect(designCss).not.toMatch(
      /:focus-within\s*\{[^}]*(background:|border-color:)/,
    );

    const settingsCss = readCss("v2/settings-preferences.css");
    expect(settingsCss).not.toMatch(
      /\.v2-settings-search:focus-within\s*\{[^}]*(outline:\s*2px|border-color|box-shadow)/,
    );

    const aiBrowserCss = readCss("components/ai-browser.css");
    expect(aiBrowserCss).not.toContain("#5279d1");

    const fileBrowserCss = readCss("v2/file-browser.css");
    expect(fileBrowserCss).toMatch(
      /\.v2-file-preview-dialog\s*\{[^}]*outline:\s*none/,
    );
  });
});
