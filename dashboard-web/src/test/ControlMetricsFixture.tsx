/** 使用真实页面、组件和生产样式；仅允许内存中的合成数据。 */

import { RefreshCw } from "lucide-react";
import { createRoot } from "react-dom/client";
import { Button } from "@/components/ui/Button";
import "./v2VisualAudit";
import "@/productionStyles";

localStorage.removeItem("sjtu.ai.connection-source");
const install = () => {
  const original = window.pywebview?.api?.invoke;
  if (!original) return;
  window.pywebview!.api!.invoke = async (action, payload) => {
    if (action === "school_model_status")
      return {
        ok: true,
        data: {
          phase: "idle",
          saved: false,
          active: false,
          text_verified: false,
          message: "合成状态 · 未连接",
          records: [],
        },
      } as never;
    return original(action, payload);
  };
};
install();
window.addEventListener("pywebviewready", install);
const host = document.getElementById("control-samples")!;
host.hidden = true;
host.style.cssText =
  "position:fixed;inset:16px;z-index:1000;padding:24px;background:var(--v2-bg);overflow:auto";
createRoot(host).render(
  <section aria-label="共享控件状态样本">
    <h2>控件尺寸验收 · 合成数据</h2>
    <div
      data-control-group
      style={{
        display: "flex",
        flexWrap: "wrap",
        alignItems: "center",
        gap: 12,
        margin: "20px 0",
      }}
    >
      <Button>普通按钮</Button>
      <Button disabled>禁用按钮</Button>
      <Button loading>加载按钮</Button>
      <Button variant="outline">次要按钮</Button>
      <select aria-label="普通选择框">
        <option>默认选择</option>
      </select>
      <input aria-label="普通输入" defaultValue="合成数据" />
    </div>
    <div
      className="video-courseware-controls"
      data-control-group
      style={{
        display: "flex",
        flexWrap: "wrap",
        alignItems: "center",
        gap: 12,
      }}
    >
      <Button size="sm">紧凑按钮</Button>
      <Button size="icon" aria-label="刷新样本">
        <RefreshCw />
      </Button>
      <select aria-label="紧凑选择框">
        <option>默认选择</option>
      </select>
    </div>
    <p>这些样本不会调用账户、云端或生产数据库。</p>
  </section>,
);
