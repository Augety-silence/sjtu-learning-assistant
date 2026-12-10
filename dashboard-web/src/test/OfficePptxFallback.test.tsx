// @vitest-environment jsdom

import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import JSZip from "jszip";
import { afterEach, expect, it, vi } from "vitest";
import { OfficePreview } from "@/components/OfficePreview";
import { readPptxTextPages } from "@/lib/pptxTextPages";

vi.mock("pptx-preview", () => ({
  init: () => ({ slideCount: 2, preview: async () => {}, destroy: vi.fn() }),
}));
async function source(missing = false) {
  const zip = new JSZip();
  zip.file(
    "ppt/presentation.xml",
    '<p:presentation xmlns:p="urn:p" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldIdLst><p:sldId r:id="B"/><p:sldId r:id="A"/><p:sldId r:id="C"/></p:sldIdLst></p:presentation>',
  );
  zip.file(
    "ppt/_rels/presentation.xml.rels",
    '<Relationships xmlns="urn:rels"><Relationship Id="A" Type="urn:types/slide" Target="slides/slide7.xml"/><Relationship Id="B" Type="urn:types/slide" Target="slides/slide2.xml"/><Relationship Id="C" Type="urn:types/slide" Target="slides/slide9.xml"/></Relationships>',
  );
  for (const [n, body] of [
    [2, "宏观经济学导入"],
    [7, "宏观经济学模型"],
    [9, "宏观经济学结果"],
  ] as const) {
    if (missing && n === 9) continue;
    zip.file(
      `ppt/slides/slide${n}.xml`,
      `<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:p><a:r><a:t>${body}</a:t></a:r></a:p></p:sld>`,
    );
  }
  zip.file("ppt/slides/slide1.xml", "<orphan/>");
  return zip.generateAsync({ type: "arraybuffer" });
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
it("全文按原始关系顺序读取，忽略未引用页，缺页明确失败", async () => {
  expect(await readPptxTextPages(await source())).toEqual([
    ["宏观经济学导入"],
    ["宏观经济学模型"],
    ["宏观经济学结果"],
  ]);
  await expect(readPptxTextPages(await source(true))).rejects.toThrow(
    "部件缺失",
  );
});
it("库静默截断时显示全部真实正文与降级说明，搜索可到遗漏页", async () => {
  const callbacks: ResizeObserverCallback[] = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(callback: ResizeObserverCallback) {
        callbacks.push(callback);
      }
      observe() {}
      disconnect() {}
    },
  );
  const bytes = await source();
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ arrayBuffer: async () => bytes })),
  );
  const view = render(
    <OfficePreview
      dataUrl="data:application/octet-stream;base64,AA=="
      format="pptx"
      title="真实课件"
    />,
  );
  const frame = view.container.querySelector("iframe")!;
  frame.contentDocument!.body.innerHTML =
    '<div id="renderer-styles"></div><div id="stage"></div><div id="sizing"></div>';
  Object.defineProperty(
    Object.getPrototypeOf(frame.contentDocument!.createElement("mark")),
    "scrollIntoView",
    { configurable: true, value: vi.fn() },
  );
  Object.defineProperty(frame, "clientWidth", {
    configurable: true,
    value: 320,
  });
  fireEvent.load(frame);
  await waitFor(() => expect(screen.getByText(/PPT全文阅读模式/)).toBeTruthy());
  expect(screen.getByText("3 页")).toBeTruthy();
  expect(frame.contentDocument!.getElementById("stage")!.style.width).toBe(
    "288px",
  );
  expect(frame.contentDocument!.getElementById("stage")!.style.transform).toBe(
    "scale(1)",
  );
  expect(
    frame.contentDocument!.querySelectorAll(".pptx-text-page"),
  ).toHaveLength(3);
  const input = screen.getByLabelText("搜索文档正文");
  fireEvent.change(input, { target: { value: "宏观经济学" } });
  await waitFor(() => expect(screen.getByText("1 / 3")).toBeTruthy());
  fireEvent.click(screen.getByLabelText("下一个匹配"));
  fireEvent.click(screen.getByLabelText("下一个匹配"));
  await waitFor(() => expect(screen.getByText("3 / 3")).toBeTruthy());
  expect(
    frame
      .contentDocument!.querySelector("mark[data-search-current='true']")
      ?.closest(".pptx-text-page")
      ?.getAttribute("data-pptx-page"),
  ).toBe("3");
  const scroll = frame.contentDocument!.querySelector<HTMLElement>(
    "mark[data-search-current='true']",
  )!.scrollIntoView as ReturnType<typeof vi.fn>;
  const before = scroll.mock.calls.length;
  Object.defineProperty(frame, "clientWidth", {
    configurable: true,
    value: 400,
  });
  callbacks.at(-1)!([], {} as ResizeObserver);
  await waitFor(() =>
    expect(frame.contentDocument!.getElementById("stage")!.style.width).toBe(
      "368px",
    ),
  );
  expect(scroll.mock.calls.length).toBeGreaterThan(before);
  expect(screen.getByText("3 / 3")).toBeTruthy();
});
