import { Folder } from "lucide-react";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { AIExtensionSkills } from "@/components/AIExtensionSkills";
import { AIWorkspaceNavigation } from "@/components/AIWorkspaceNavigation";
import {
  FilePreviewContent,
  FilePreviewDialog,
} from "@/components/FilePreviewDialog";
import type {
  AIChatSessionSummary,
  AIExtensionSkill,
  MaterialPreview,
} from "@/lib/types";
import { MaterialNavigationFixture } from "./MaterialNavigationFixture";
import "@/v2/design.css";
import "@/v2/features.css";
import "@/v2/file-browser.css";
import "@/ui-2.css";
import "@/v2/extensions.css";

const noop = () => {};
const states = [
  "running",
  "completed",
  "incomplete",
  "failed",
  "unknown",
] as const;
const sessions = states.map((state, index) => ({
  id: String(index),
  title: [
    "整理学习资料",
    "检索课程内容",
    "日程等待确认",
    "文件执行失败",
    "旧会话状态未知",
  ][index],
  model: "deepseek-chat",
  preset_id: "general",
  thinking_depth: "standard",
  task_state: state,
})) as AIChatSessionSummary[];
const builtin = [
  ["course-navigator", "课程导航"],
  ["material-manager", "资料整理"],
  ["deadline-coach", "截止规划"],
  ["message-analyst", "消息分析"],
  ["review-planner", "复习规划"],
  ["course-summarizer", "课程总结"],
  ["learning-diagnostics", "学习诊断"],
  ["file-assistant", "文件编辑"],
];
const skills = builtin.map(([id, name]) => ({
  id,
  name,
  description: "读取已同步资料并协助学习",
  source: "builtin",
  enabled: true,
  allow_scripts: false,
  instructions: "测试夹具",
  files: [],
})) as AIExtensionSkill[];
function Fixture() {
  const [preview, setPreview] = useState<MaterialPreview | null>(null);
  const [dialog, setDialog] = useState(false);
  const [materials, setMaterials] = useState(false);
  (window as unknown as { previewTest: unknown }).previewTest = {
    show: (value: MaterialPreview) => {
      setDialog(false);
      setMaterials(false);
      setPreview(value);
    },
    showDialog: (value: MaterialPreview) => {
      setDialog(true);
      setMaterials(false);
      setPreview(value);
    },
    showUI: () => {
      setMaterials(false);
      setPreview(null);
    },
    showMaterials: () => {
      setPreview(null);
      setMaterials(true);
    },
  };
  if (materials) return <MaterialNavigationFixture />;
  if (preview && dialog)
    return (
      <FilePreviewDialog preview={preview} onClose={() => setPreview(null)} />
    );
  if (preview)
    return (
      <main
        style={{ height: "100vh", display: "flex", flexDirection: "column" }}
      >
        <header style={{ padding: "8px 16px", fontSize: 13 }}>
          {preview.name}
        </header>
        <FilePreviewContent
          key={preview.kind === "text" ? preview.text : preview.data_url}
          preview={preview}
        />
      </main>
    );
  return (
    <main
      style={{
        display: "grid",
        gridTemplateColumns: "240px minmax(0,1fr)",
        height: "100vh",
      }}
    >
      <AIWorkspaceNavigation
        open
        onClose={noop}
        onBack={noop}
        onNew={noop}
        presets={[
          {
            id: "general",
            name: "综合助手",
            description: "",
            allowed_tools: [],
            is_default: true,
          },
        ]}
        selectedPresetId="general"
        onSelectPreset={noop}
        sessions={sessions}
        onOpenSession={noop}
        onDeleteSession={noop}
        page={null}
        onPage={noop}
      />
      <section style={{ minWidth: 0, padding: 24, overflow: "auto" }}>
        <h2 style={{ fontSize: 18, marginBottom: 16 }}>技能配置</h2>
        <AIExtensionSkills skills={skills} onChanged={noop} />
        <h2 style={{ fontSize: 18, marginTop: 24, marginBottom: 12 }}>
          资料目录
        </h2>
        <button className="v2-knowledge-folder-row" type="button">
          <Folder />
          <span title={"a".repeat(128)}>{"a".repeat(128)}</span>
          <small>128 份资料</small>
        </button>
      </section>
    </main>
  );
}
createRoot(document.getElementById("root")!).render(<Fixture />);
