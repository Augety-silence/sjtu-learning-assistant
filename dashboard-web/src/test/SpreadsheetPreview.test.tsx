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
