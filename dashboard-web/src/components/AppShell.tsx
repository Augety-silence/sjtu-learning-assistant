import type { ReactNode } from "react";
import type { SidebarAIRequest } from "@/components/SidebarAssistant";
import type { SyncStatus, ViewName } from "@/lib/types";
import { V2Shell } from "@/v2/Shell";
export function AppShell(props: {
  view: ViewName;
  availableViews?: readonly ViewName[];
  setView: (view: ViewName) => void;
  drawerOpen: boolean;
  setDrawerOpen: (open: boolean) => void;
  syncStatus: SyncStatus | null;
  syncing: boolean;
  onSync: () => void;
  onOpenAI: (request?: SidebarAIRequest) => void;
  headerActions?: ReactNode;
  children: ReactNode;
}) {
  return <V2Shell {...props} />;
}
