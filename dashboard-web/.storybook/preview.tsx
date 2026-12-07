import type { Preview } from "@storybook/react-vite";
import { useEffect, type ReactNode } from "react";
import { applyThemeMode, type UIThemeMode } from "../src/ui";
import "../src/ui/styles";
import "../src/ui/stories/preview.css";

document.documentElement.dataset.uiRelease = "2";

function PreviewTheme({ mode, children }: { mode: UIThemeMode; children: ReactNode }) {
  useEffect(() => applyThemeMode(mode), [mode]);
  return <div className="sjtu-ui-preview">{children}</div>;
}

const preview: Preview = {
  tags: ["autodocs"],
  initialGlobals: { theme: "light" },
  globalTypes: {
    theme: {
      description: "与应用共用主题",
      toolbar: {
        title: "主题", icon: "circlehollow", dynamicTitle: true,
        items: [
          { value: "light", title: "浅色" },
          { value: "dark", title: "深色" },
          { value: "system", title: "跟随系统" },
          { value: "aime", title: "Aime" },
        ],
      },
    },
  },
  decorators: [(Story, context) => <PreviewTheme mode={context.globals.theme as UIThemeMode}><Story /></PreviewTheme>],
  parameters: {
    layout: "padded",
    options: { storySort: { order: ["产品展示", "实际产品", "业务组件", "基础规范", "组件", "组合模式"] } },
    controls: { expanded: true },
    a11y: { test: "error" },
  },
};
export default preview;
