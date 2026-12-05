import { FunctionSquare } from "lucide-react";
import type { CSSProperties, KeyboardEvent } from "react";
import { useEffect, useRef, useState } from "react";
import { SpreadsheetChart } from "@/components/SpreadsheetChart";
import type { MaterialPreview } from "@/lib/types";
import "./SpreadsheetPreview.css";

type Spreadsheet = Extract<MaterialPreview, { kind: "spreadsheet" }>;
function columnName(index: number): string {
  let result = "";
  for (let n = index + 1; n; n = Math.floor((n - 1) / 26))
    result = String.fromCharCode(65 + ((n - 1) % 26)) + result;
  return result;
}

export function SpreadsheetPreview({
  content,
  onReady,
}: {
  content: Spreadsheet;
  onReady?: () => void;
}) {
  const [index, setIndex] = useState(0);
  const [selection, select] = useState<[number, number] | null>(null);
  const table = useRef<HTMLTableElement>(null);
  const sheet =
    content.sheets[Math.min(index, Math.max(0, content.sheets.length - 1))];
  useEffect(() => {
    onReady?.();
  }, [content, onReady]);
  const widths = Array.from({ length: sheet?.column_count || 0 }, (_, c) =>
    Math.max(
      24,
      Math.min(420, (sheet?.column_widths?.[c] || (c === 0 ? 26 : 14)) * 7 + 8),
    ),
  );
  const frozen = Math.min(sheet?.frozen_columns ?? 1, widths.length);
  const active = selection
    ? sheet?.cells?.[selection[0]]?.[selection[1]]
    : undefined;
  const raw = selection ? sheet?.rows[selection[0]]?.[selection[1]] : undefined;
  const activeFormula =
    active?.formula || (raw?.startsWith("=") ? raw : undefined);
  const address = selection
    ? `${columnName(selection[1])}${selection[0] + 1}`
    : "";
  function move(event: KeyboardEvent, r: number, c: number) {
    const delta: Record<string, [number, number]> = {
      ArrowUp: [-1, 0],
      ArrowDown: [1, 0],
      ArrowLeft: [0, -1],
      ArrowRight: [0, 1],
    };
    if (!delta[event.key] || !sheet) return;
    event.preventDefault();
    const row = Math.max(
      0,
      Math.min(sheet.rows.length - 1, r + delta[event.key][0]),
    );
    const col = Math.max(
      0,
      Math.min(widths.length - 1, c + delta[event.key][1]),
    );
    select([row, col]);
    table.current
      ?.querySelector<HTMLButtonElement>(`[data-cell="${row}:${col}"]`)
      ?.focus();
  }
  return (
    <section
      className="spreadsheet-preview"
      aria-label={`${content.name} Excel 预览`}
    >
      <header className="sheet-toolbar">
        <nav aria-label="工作表">
          {content.sheets.map((item, i) => (
            <button
              key={item.name}
              type="button"
              aria-pressed={i === index}
              onClick={() => {
                setIndex(i);
                select(null);
              }}
            >
              {item.name}
            </button>
          ))}
        </nav>
        {sheet && (
          <p role="status" aria-label="工作表范围">
            {sheet.row_count} 行 · {sheet.column_count} 列
            {sheet.truncated ? ` · 预览前 ${sheet.rows.length} 行` : ""}
          </p>
        )}
      </header>
      <div className="sheet-formula-bar" aria-label="单元格内容">
        <span className="sheet-address">{address || "单元格"}</span>
        <FunctionSquare size={16} aria-hidden="true" />
        <output title={activeFormula || raw}>
          {activeFormula || raw || "选择单元格查看内容或公式"}
        </output>
        {activeFormula && active?.calculated && (
          <small>预览值 {active.display}</small>
        )}
      </div>
      {sheet ? (
        <div
          className="sheet-body"
          data-has-charts={Boolean(sheet.charts?.length)}
        >
          <div
            className="sheet-scroll"
            tabIndex={0}
            aria-label={`${sheet.name}工作表滚动区域`}
          >
            <table
              ref={table}
              className="sheet-table"
              aria-label={sheet.name}
              style={{ width: 36 + widths.reduce((a, b) => a + b, 0) }}
            >
              <colgroup>
                <col style={{ width: 36 }} />
                {widths.map((width, c) => (
                  <col key={c} style={{ width }} />
                ))}
              </colgroup>
              <thead>
                <tr>
                  <th aria-label="行号" className="sheet-corner" />
                  {widths.map((_, c) => (
                    <th
                      key={c}
                      scope="col"
                      style={{
                        left:
                          c < frozen
                            ? 36 + widths.slice(0, c).reduce((a, b) => a + b, 0)
                            : undefined,
                        position: c < frozen ? "sticky" : undefined,
                        zIndex: c < frozen ? 4 : undefined,
                      }}
                    >
                      {columnName(c)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sheet.rows.map((row, r) => (
                  <tr key={r}>
                    <th scope="row" className="sheet-row-number">
                      {r + 1}
                    </th>
                    {widths.map((_, c) => {
                      const cell = sheet.cells?.[r]?.[c];
                      const style = cell?.style;
                      const sticky = c < frozen || r < (sheet.frozen_rows ?? 1);
                      const css: CSSProperties = {
                        color: style?.color,
                        background: style?.background || "#FFFFFF",
                        fontWeight: style?.bold ? 700 : r === 0 ? 600 : 400,
                        fontStyle: style?.italic ? "italic" : undefined,
                        textAlign: style?.align || "left",
                        paddingInlineStart: style?.indent
                          ? 10 + style.indent * 12
                          : undefined,
                        borderTop:
                          style?.rule === "double"
                            ? "3px double #AAB2BC"
                            : style?.rule === "thin"
                              ? "1px solid #AAB2BC"
                              : undefined,
                        position: sticky ? "sticky" : undefined,
                        left:
                          c < frozen
                            ? 36 + widths.slice(0, c).reduce((a, b) => a + b, 0)
                            : undefined,
                        top:
                          r < (sheet.frozen_rows ?? 1)
                            ? 28 + r * 28
                            : undefined,
                        zIndex: sticky
                          ? c < frozen && r < (sheet.frozen_rows ?? 1)
                            ? 3
                            : 2
                          : undefined,
                      };
                      const display = cell?.display ?? row[c] ?? "";
                      return (
                        <td
                          key={c}
                          style={css}
                          data-kind={cell?.kind}
                          data-selected={
                            selection?.[0] === r && selection?.[1] === c
                          }
                        >
                          <button
                            className="sheet-cell"
                            type="button"
                            data-cell={`${r}:${c}`}
                            onClick={() => select([r, c])}
                            onKeyDown={(event) => move(event, r, c)}
                            aria-label={`${columnName(c)}${r + 1} ${cell?.kind === "formula" ? "公式 " : ""}${display || "空"}`}
                            title={cell?.formula || display}
                          >
                            {display}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {Boolean(sheet.charts?.length) && (
            <aside className="sheet-charts" aria-label="工作表图表">
              {sheet.charts?.map((chart, i) => (
                <SpreadsheetChart key={i} chart={chart} />
              ))}
            </aside>
          )}
        </div>
      ) : (
        <p className="sheet-empty">此文件没有可预览的工作表。</p>
      )}
      <footer className="sheet-footer">
        <span>蓝色输入 · 黑色计算 · 绿色引用 · 黄色假设 · 灰色说明</span>
        {content.note && <small>{content.note}</small>}
      </footer>
    </section>
  );
}
