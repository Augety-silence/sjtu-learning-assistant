import { Settings2 } from "lucide-react";
import { useState } from "react";
import { CompiledKnowledgeBrowser } from "@/components/CompiledKnowledgeBrowser";
import { CourseMarkdownSyncPanel } from "@/components/CourseMarkdownSyncPanel";
import { CourseWikiBrowser } from "@/components/CourseWikiBrowser";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/ui";

export function KnowledgeCompilerView({
  syncing = false,
}: {
  syncing?: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="knowledge-automatic-workspace">
      <Tabs defaultValue="markdown">
        <TabsList aria-label="知识库内容">
          <TabsTrigger value="markdown">资料 Markdown</TabsTrigger>
          <TabsTrigger value="wiki">课程 Wiki</TabsTrigger>
        </TabsList>
        <TabsContent value="markdown">
          <CompiledKnowledgeBrowser
            syncing={syncing}
            onConfigure={() => setOpen(true)}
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
        </TabsContent>
        <TabsContent value="wiki">
          <CourseWikiBrowser onConfigure={() => setOpen(true)} />
        </TabsContent>
      </Tabs>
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
