import "@/productionStyles";
import { isGalleryFixture } from "../../src/ui/product/galleryFixtureEnvironment";
import { MarkdownSyncProgress } from "../../src/components/MarkdownSyncProgress";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { AppShell } from "@/components/AppShell";
import { ToastProvider } from "@/components/Toast";
import type { ViewName } from "@/lib/types";

function Fixture() {
  const [view, setView] = useState<ViewName>("knowledge");
  const [drawerOpen, setDrawerOpen] = useState(false);
  return <ToastProvider><AppShell view={view} setView={setView} drawerOpen={drawerOpen}
    setDrawerOpen={setDrawerOpen} syncStatus={null} syncing={false} onSync={() => {}} onOpenAI={() => {}}>
    {isGalleryFixture && <MarkdownSyncProgress onNavigate={setView}/>}
    <section><h2>合成界面验收</h2><p>合成同步进度：展开进度和异常明细查看具体文件；布局跟随当前视口，不调用学校 API。</p></section>
  </AppShell></ToastProvider>;
}
const root = document.getElementById("root");
if (root) createRoot(root).render(<Fixture />);
