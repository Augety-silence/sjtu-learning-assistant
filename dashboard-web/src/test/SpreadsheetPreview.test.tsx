// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { FilePreviewContent } from "@/components/FilePreviewDialog";
import { SpreadsheetPreview } from "@/components/SpreadsheetPreview";
import type { MaterialPreview } from "@/lib/types";
import { cleanup, fireEvent, render, screen } from "@/test/render";

const content: Extract<MaterialPreview, { kind: "spreadsheet" }> = {
  kind: "spreadsheet",
  format: "xlsx",
  name: "统计.xlsx",
  note: "公式以原表达式展示",
  sheets: [
    {
      name: "进度",
      rows: [
        ["科目", "时数"],
        ["建模", "3"],
        ["合计", "=SUM(B2:B3)"],
      ],
      row_count: 3,
      column_count: 2,
      truncated: false,
    },
    {
      name: "备注",
      rows: [["<img src=x onerror=evil()>"], ["其它"]],
      row_count: 1000,
      column_count: 1,
      truncated: true,
    },
  ],
};
afterEach(cleanup);
it("Excel 预览可切换工作表、显示公式并将 HTML 当作文本", () => {
  const ready = vi.fn();
  const { container } = render(
    <SpreadsheetPreview content={content} onReady={ready} />,
  );
  expect(ready).toHaveBeenCalled();
  expect(screen.getByText("=SUM(B2:B3)")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "备注" }));
  expect(screen.getByText("<img src=x onerror=evil()>")).toBeTruthy();
  expect(container.querySelector("img")).toBeNull();
  expect(
    screen.getByRole("status", { name: "工作表范围" }).textContent,
  ).toContain("预览前 2 行");
});
it("文件窗口使用 Excel 预览器而不加载 Office iframe", () => {
  const { container } = render(<FilePreviewContent preview={content} />);
  expect(
    container.querySelector('[data-preview-renderer="spreadsheet"]'),
  ).toBeTruthy();
  expect(screen.getByRole("table", { name: "进度" })).toBeTruthy();
  expect(container.querySelector("iframe")).toBeNull();
});
it("格式化数值可选择并检查原公式，图表可访问且不拉伸数据列", () => {
  const enriched: Extract<MaterialPreview, { kind: "spreadsheet" }> = {
    ...content,
    sheets: [
      {
        name: "统计",
        rows: [
          ["科目", "时数"],
          ["建模", "3"],
          ["优化", "5"],
          ["合计", "=SUM(B2:B3)"],
        ],
        row_count: 4,
        column_count: 2,
        truncated: false,
        column_widths: [24, 13],
        frozen_rows: 1,
        frozen_columns: 1,
        cells: [
          [],
          [
            {
              display: "建模",
              kind: "text",
              style: {
                color: "#24282D",
                background: "#FFFFFF",
                bold: false,
                italic: false,
                indent: 0,
                align: "left",
                rule: "",
              },
            },
            {
              display: "3",
              kind: "number",
              style: {
                color: "#0000FF",
                background: "#FFFFFF",
                bold: false,
                italic: false,
                indent: 0,
                align: "right",
                rule: "",
              },
            },
          ],
          [],
          [
            {
              display: "合计",
              kind: "text",
              style: {
                color: "#24282D",
                background: "#FFFFFF",
                bold: true,
                italic: false,
                indent: 0,
                align: "left",
                rule: "double",
              },
            },
            {
              display: "8",
              formula: "=SUM(B2:B3)",
              calculated: true,
              kind: "formula",
              style: {
                color: "#000000",
                background: "#FFFFFF",
                bold: true,
                italic: false,
                indent: 0,
                align: "right",
                rule: "double",
              },
            },
          ],
        ],
        charts: [
          {
            type: "bar",
            title: "学习时数",
            labels: ["建模", "优化"],
            series: [{ name: "时数", values: [3, 5] }],
          },
        ],
      },
    ],
  };
  const { container } = render(<SpreadsheetPreview content={enriched} />);
  fireEvent.click(screen.getByRole("button", { name: "B4 公式 8" }));
  expect(screen.getByText("=SUM(B2:B3)")).toBeTruthy();
  expect(screen.getByText("预览值 8")).toBeTruthy();
  expect(
    screen.getByRole("img", { name: /学习时数.*建模 3.*优化 5/ }),
  ).toBeTruthy();
  expect(
    container.querySelector('td[data-kind="number"]')?.getAttribute("style"),
  ).toContain("text-align: right");
  expect(container.querySelector("table")?.style.width).toBe("311px");
  fireEvent.keyDown(screen.getByRole("button", { name: "B4 公式 8" }), {
    key: "ArrowUp",
  });
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "B3 5" }),
  );
});

it("搜索正文后下一处跳到另一工作表，清空和无结果不留旧选择", () => {
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  const searchable = {
    ...content,
    sheets: content.sheets.map((sheet, i) => ({
      ...sheet,
      rows:
        i === 0
          ? [
              ["优化", "3"],
              ["其他", "5"],
            ]
          : [["优化", "8"]],
    })),
  };
  const { container } = render(<SpreadsheetPreview content={searchable} />);
  const input = screen.getByRole("searchbox", { name: "搜索文档正文" });
  fireEvent.change(input, { target: { value: "优化" } });
  expect(screen.getByText("1 / 2")).toBeTruthy();
  const firstLocation = screen.getByRole("status", {
    name: "搜索定位",
  }).textContent;
  fireEvent.click(screen.getByRole("button", { name: "下一个匹配" }));
  expect(screen.getByText("2 / 2")).toBeTruthy();
  expect(screen.getByRole("table", { name: "备注" })).toBeTruthy();
  expect(screen.getByRole("status", { name: "搜索定位" }).textContent).not.toBe(
    firstLocation,
  );
  expect(scroll.mock.contexts.at(-1)).toBe(
    container.querySelector('.sheet-cell[data-search-current="true"]'),
  );
  expect(
    screen.getByRole("status", { name: "搜索定位" }).textContent,
  ).toContain("备注 · A1");
  fireEvent.change(input, { target: { value: "不存在的关键词" } });
  expect(screen.getByText("0 / 0")).toBeTruthy();
  expect(container.querySelector('[data-search-current="true"]')).toBeNull();
  expect(
    (screen.getByRole("button", { name: "下一个匹配" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "清除搜索" }));
  expect((input as HTMLInputElement).value).toBe("");
  expect(container.querySelector('td[data-selected="true"]')).toBeNull();
});

it("公式也可搜索，连续下一处与回绕仍定位当前单元格并保持原式", () => {
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  render(<SpreadsheetPreview content={content} />);
  const field = screen.getByRole("searchbox", { name: "搜索文档正文" });
  fireEvent.change(field, { target: { value: "3" } });
  expect(screen.getByText("1 / 2")).toBeTruthy();
  expect(
    screen.getByRole("status", { name: "搜索定位" }).textContent,
  ).toContain("进度 · B2");
  const next = screen.getByRole("button", { name: "下一个匹配" });
  fireEvent.click(next);
  expect(screen.getByText("2 / 2")).toBeTruthy();
  expect(
    screen.getByRole("status", { name: "搜索定位" }).textContent,
  ).toContain("进度 · B3");
  expect(document.querySelector(".sheet-formula-bar output")?.textContent).toBe(
    "=SUM(B2:B3)",
  );
  fireEvent.click(next);
  fireEvent.click(next);
  expect(screen.getByText("2 / 2")).toBeTruthy();
  expect(scroll.mock.contexts.at(-1)).toBe(
    document.querySelector('.sheet-cell[data-cell="2:1"]'),
  );
  fireEvent.keyDown(field, { key: "Enter", shiftKey: true });
  expect(screen.getByText("1 / 2")).toBeTruthy();
});

it("切换文件或手动切工作表重置搜索，Esc清空后预览仍可操作", () => {
  Element.prototype.scrollIntoView = vi.fn();
  const view = render(<SpreadsheetPreview content={content} />);
  const field = screen.getByRole("searchbox", { name: "搜索文档正文" });
  fireEvent.change(field, { target: { value: "建模" } });
  fireEvent.click(screen.getByRole("button", { name: "备注" }));
  expect((field as HTMLInputElement).value).toBe("");
  expect(screen.getByRole("table", { name: "备注" })).toBeTruthy();
  fireEvent.change(field, { target: { value: "其它" } });
  fireEvent.keyDown(field, { key: "Escape" });
  expect((field as HTMLInputElement).value).toBe("");
  expect(document.querySelector('[data-search-current="true"]')).toBeNull();
  fireEvent.change(field, { target: { value: "建模" } });
  view.rerender(
    <SpreadsheetPreview content={{ ...content, name: "另一个文件.xlsx" }} />,
  );
  expect(
    (
      screen.getByRole("searchbox", {
        name: "搜索文档正文",
      }) as HTMLInputElement
    ).value,
  ).toBe("");
  expect(document.querySelector('[data-search-current="true"]')).toBeNull();
});
