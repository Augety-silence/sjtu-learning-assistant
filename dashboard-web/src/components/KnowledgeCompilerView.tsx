import { CloudUpload, Settings2 } from "lucide-react";
import { useState } from "react";
import { CompiledKnowledgeBrowser } from "@/components/CompiledKnowledgeBrowser";
import { CourseMarkdownSyncPanel } from "@/components/CourseMarkdownSyncPanel";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
import { KnowledgeCloudBackupPanel } from "@/components/KnowledgeCloudBackupPanel";
import { lazyView } from "@/components/lazyView";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/ui";

const CourseWikiBrowser = lazyView<
  NonNullable<
    Parameters<
      typeof import("@/components/CourseWikiBrowser").CourseWikiBrowser
    >[0]
  >
>(() => import("./CourseWikiBrowser").then((m) => m.CourseWikiBrowser));

export function KnowledgeCompilerView({
  syncing = false,
}: {
  syncing?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [backupOpen, setBackupOpen] = useState(false);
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
              <>
                <button
                  type="button"
                  title="知识库云盘备份与恢复"
                  onClick={() => setBackupOpen(true)}
                >
                  <CloudUpload size={17} />
                  云盘备份
                </button>
                <button
                  type="button"
                  title="配置课件自动同步"
                  onClick={() => setOpen(true)}
                >
                  <Settings2 size={17} />
                  自动同步
                </button>
              </>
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
      {backupOpen && (
        <ExtensionConfigDialog
          title="知识库云盘备份与恢复"
          onClose={() => setBackupOpen(false)}
        >
          <KnowledgeCloudBackupPanel />
        </ExtensionConfigDialog>
      )}
    </div>
  );
}
