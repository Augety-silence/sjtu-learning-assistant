import { Settings2 } from "lucide-react";
import { useState } from "react";
import { CompiledKnowledgeBrowser } from "@/components/CompiledKnowledgeBrowser";
import { CourseMarkdownSyncPanel } from "@/components/CourseMarkdownSyncPanel";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";

export function KnowledgeCompilerView() {
  const [open, setOpen] = useState(false);
  return (
    <div className="knowledge-automatic-workspace">
      <CompiledKnowledgeBrowser
        toolbarActions={
          <button
            type="button"
            title="配置课件自动同步"
            onClick={() => setOpen(true)}
          >
            <Settings2 size={17} />
            自动同步
          </button>
        }
      />
      {open && (
        <ExtensionConfigDialog
          title="课件自动同步"
          onClose={() => setOpen(false)}
        >
          <CourseMarkdownSyncPanel />
        </ExtensionConfigDialog>
      )}
    </div>
  );
}
