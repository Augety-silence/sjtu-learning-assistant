import App from "@/App";
import type { ThemeMode, ViewName } from "@/lib/types";
import type { PreviewScenario } from "./PreviewBridge";
import { PreviewEnvironment } from "./PreviewEnvironment";
import "./ProductPreview.css";

/** 完整生产 App；只替换服务数据，保留页面、布局与交互实现。 */
export function ProductPreview({
  view = "overview",
  theme = "light",
  scenario = "ready",
  reducedMotion = "always",
}: {
  view?: ViewName;
  theme?: ThemeMode;
  scenario?: PreviewScenario;
  reducedMotion?: "always" | "user";
}) {
  return (
    <div className="sjtu-product-preview">
      <PreviewEnvironment
        key={`${view}:${theme}:${scenario}`}
        view={view}
        theme={theme}
        scenario={scenario}
        reducedMotion={reducedMotion}
      >
        <App />
      </PreviewEnvironment>
    </div>
  );
}
