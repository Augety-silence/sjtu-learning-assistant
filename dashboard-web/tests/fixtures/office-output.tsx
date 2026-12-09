import "@/productionStyles";
import { isGalleryFixture } from "../../src/ui/product/galleryFixtureEnvironment";
import { createRoot } from "react-dom/client";
import { AIFileChangeCard } from "@/components/AIFileChangeCard";
import { AITaskState } from "@/components/AITaskState";
if (isGalleryFixture) {
  const original = window.pywebview.api.invoke;
  const diff = [
    "--- /dev/null",
    "+++ b/学习笔记/文本分类复习.md",
    "@@ -0,0 +1,5 @@",
    "+# 文本分类复习",
    "+词袋表示统计每个词的出现次数。",
    "+TF-IDF 降低常见词的权重，突出区分词。",
    "+训练集与测试集固定划分，比较宏平均 F1。",
    "+记录误差例子并检查数据泄漏。",
  ].join("\n");
  window.pywebview.api.invoke = (action, payload) =>
    action === "ai_file_change_get"
      ? Promise.resolve({
          ok: true,
          data: {
            change_id: "a".repeat(32),
            path: "学习笔记/文本分类复习.md",
            workspace: "合成学习工作区",
            mode: "create",
            summary: "整理本项目自编文本分类复习笔记，等待用户确认。",
            added: 5,
            removed: 0,
            diff,
            diff_truncated: false,
            status: "pending",
          },
        })
      : original(action, payload);
}
document.documentElement.dataset.uiRelease = "2";
const params = new URLSearchParams(location.search);
if (params.get("dark") === "1") document.documentElement.classList.add("dark");
function Fixture() {
  const ident = params.get("id") ?? (isGalleryFixture ? "a".repeat(32) : "");
  return <main style={{maxWidth: 880, margin: "auto", padding: 24}}><h1 style={{fontSize: 22}}>AI 文件输出</h1><p><AITaskState state="incomplete" /> 未完成 <AITaskState state="unknown" /> 待核实</p><AIFileChangeCard changeId={ident}/></main>;
}
createRoot(document.getElementById("root")!).render(<Fixture/>);
