import { createRoot } from "react-dom/client";
import { SpreadsheetPreview } from "../../src/components/SpreadsheetPreview";
import type { MaterialPreview } from "../../src/lib/types";
import data from "./financial-excel.json";
type Spreadsheet = Extract<MaterialPreview, {kind:"spreadsheet"}>;
const learning = data.learning as Spreadsheet, financial = data.financial as Spreadsheet;
document.head.insertAdjacentHTML("beforeend", `<style>body{margin:0;padding:32px;background:#F2F3F5;color:#24282D;font-family:Arial,'Microsoft YaHei',sans-serif}*{box-sizing:border-box}h1{font-size:22px;margin:0 0 24px}h2{font-size:14px;margin:24px 0 12px}article{width:1100px;max-width:100%;height:490px;background:white;border:1px solid #DCE1E7;border-radius:8px;overflow:hidden}article.compact{width:640px;height:620px}</style>`);
createRoot(document.getElementById("root")!).render(<main><h1>Excel 预览验收 · 合成数据</h1>
  <h2>学习统计 · 1100px</h2><article id="learning"><SpreadsheetPreview content={learning}/></article>
  <h2>金融模型 · 1100px</h2><article id="financial"><SpreadsheetPreview content={financial}/></article>
  <h2>金融模型 · 640px</h2><article id="compact" className="compact"><SpreadsheetPreview content={financial}/></article>
</main>);
