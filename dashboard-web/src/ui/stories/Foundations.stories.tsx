import type { Meta, StoryObj } from "@storybook/react-vite";
import { Button } from "..";

const meta = {
  title: "基础规范/设计变量",
  parameters: {
    docs: {
      description: {
        component:
          "设计变量从成熟界面提取，保持原有主题覆盖顺序。预览和实际产品共用 productionStyles。使用顶部主题工具栏查看浅色、深色与系统主题。",
      },
    },
  },
} satisfies Meta;
export default meta;
type Story = StoryObj<typeof meta>;
const colors = [
  "surface-page",
  "surface-subtle",
  "surface-selected",
  "border-subtle",
  "text-primary",
  "text-secondary",
  "action-primary",
  "status-success",
  "status-warning",
  "status-danger",
];
export const Colors: Story = {
  name: "语义颜色",
  render: () => (
    <div className="sjtu-ui-token-grid">
      {colors.map((name) => (
        <div className="sjtu-ui-swatch" key={name}>
          <div
            className="sjtu-ui-swatch-color"
            style={{ background: `var(--${name})` }}
          />
          <code>--{name}</code>
        </div>
      ))}
    </div>
  ),
};
export const Typography: Story = {
  name: "字体与层级",
  render: () => (
    <div className="sjtu-ui-showcase">
      <h1>页面标题 · 25px</h1>
      <h2>区域标题 · 17px</h2>
      <p>正文使用系统字体，支持中文和 English。</p>
      <p className="sjtu-ui-hint">说明文字 · 12px</p>
    </div>
  ),
};
export const Metrics: Story = {
  name: "间距与控件尺寸",
  render: () => (
    <div className="sjtu-ui-showcase">
      <div className="sjtu-ui-showcase-row">
        {[1, 2, 3, 4, 6].map((n) => (
          <div className="sjtu-ui-swatch" key={n}>
            <div
              style={{
                width: `var(--ui-space-${n})`,
                height: 24,
                background: "var(--action-primary)",
              }}
            />
            <code>--ui-space-{n}</code>
          </div>
        ))}
      </div>
      <div className="sjtu-ui-showcase-row">
        <Button>标准控件 · 36px</Button>
        <Button size="sm">紧凑控件 · 32px</Button>
      </div>
      <p className="sjtu-ui-hint">
        圆角：控件 7px · 面板 10px · 弹窗 12px。阴影：--shadow-popover。
      </p>
    </div>
  ),
};
