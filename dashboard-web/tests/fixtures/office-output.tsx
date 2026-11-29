import { createRoot } from "react-dom/client";
import { AIFileChangeCard } from "@/components/AIFileChangeCard";
import { AITaskState } from "@/components/AITaskState";
import "../../src/index.css";
import "../../src/v2/design.css";
import "../../src/v2/features.css";
import "../../src/v2/file-changes.css";
import "../../src/ui-2.css";
document.documentElement.dataset.uiRelease = "2";
const params = new URLSearchParams(location.search);
if (params.get("dark") === "1") document.documentElement.classList.add("dark");
function Fixture() {
  const ident = params.get("id") ?? "";
  return <main style={{maxWidth: 880, margin: "auto", padding: 24}}><h1 style={{fontSize: 22}}>AI 文件输出</h1><p><AITaskState state="incomplete" /> 未完成 <AITaskState state="unknown" /> 待核实</p><AIFileChangeCard changeId={ident}/></main>;
}
createRoot(document.getElementById("root")!).render(<Fixture/>);
