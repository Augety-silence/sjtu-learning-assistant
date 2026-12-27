import { CloudUpload, FolderSync, HardDrive } from "lucide-react";
import { useState } from "react";
import { BackupView } from "@/components/BackupView";
import { ContentReveal } from "@/components/ContentReveal";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
import { KnowledgeCloudBackupPanel } from "@/components/KnowledgeCloudBackupPanel";
import { Button } from "@/components/ui/Button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import { DriveBrowser } from "./cloud-drive/DriveBrowser";
import { ConflictDialog } from "./cloud-drive/DriveDialogs";
import {
  driveTransfers,
  useDriveTransfers,
} from "./cloud-drive/driveTransfers";
import { TransferTray } from "./cloud-drive/TransferTray";

type DriveTab = "files" | "sync";
/**
 * 交大云盘页面：主体是可浏览、上传、下载、整理的文件管理器；
 * 原“云盘备份”工作流降级为「本地同步」子页签。
 */
export function CloudDriveView() {
  const [tab, setTab] = useState<DriveTab>("files");
  const [backupOpen, setBackupOpen] = useState(false);
  const { conflict } = useDriveTransfers();
  return (
    <ContentReveal className={"v2-drive-page"} afterLoad>
      <Tabs value={tab} onValueChange={(value) => setTab(value as DriveTab)}>
        <header className="drive-page-head">
          <TabsList indicator indicatorRadius={8} aria-label="交大云盘视图">
            <TabsTrigger value="files">
              <HardDrive aria-hidden="true" className="drive-tab-icon" />
              我的文件
            </TabsTrigger>
            <TabsTrigger value="sync">
              <FolderSync aria-hidden="true" className="drive-tab-icon" />
              本地同步
            </TabsTrigger>
          </TabsList>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setBackupOpen(true)}
            >
              <CloudUpload aria-hidden="true" size={16} />
              知识库备份
            </Button>
            {tab === "sync" && <TransferTray placement="header" />}
          </div>
        </header>
        {/* 文件浏览保持挂载：切到「本地同步」再回来时保留所在文件夹、选择与滚动位置。 */}
        <TabsContent
          value="files"
          forceMount
          hidden={tab !== "files"}
          className="drive-tab-panel"
        >
          <DriveBrowser active={tab === "files"} />
        </TabsContent>
        <TabsContent value="sync" className="drive-tab-panel">
          <BackupView />
        </TabsContent>
      </Tabs>

      {conflict && (
        <ConflictDialog
          key={conflict.id}
          name={conflict.name}
          remaining={conflict.remaining}
          onChoose={(choice, applyAll) =>
            driveTransfers.resolveConflict(choice, applyAll)
          }
        />
      )}

      {backupOpen && (
        <ExtensionConfigDialog
          title="知识库云盘备份与恢复"
          onClose={() => setBackupOpen(false)}
        >
          <KnowledgeCloudBackupPanel />
        </ExtensionConfigDialog>
      )}
    </ContentReveal>
  );
}
