import type { Meta, StoryObj } from "@storybook/react-vite";
import { Plus } from "lucide-react";
import { Button } from "..";

const meta = {
  title: "组件/按钮",
  component: Button,
  args: { children: "保存", variant: "default", size: "default" },
  parameters: {
    docs: {
      description: {
        component:
          "统一按钮接口：variant、size、loading 和 disabled。键盘焦点与 hover 使用产品样式；loading 会阻止重复提交。",
      },
    },
  },
  argTypes: {
    variant: {
      control: "select",
      options: ["default", "outline", "ghost", "link"],
    },
    size: { control: "select", options: ["default", "sm", "icon"] },
    onClick: { action: "点击按钮" },
  },
} satisfies Meta<typeof Button>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Default: Story = { name: "默认" };
export const Loading: Story = {
  name: "加载中",
  args: { loading: true, loadingLabel: "保存中…" },
};
export const Disabled: Story = { name: "禁用", args: { disabled: true } };
export const Variants: Story = {
  name: "样式与尺寸",
  render: () => (
    <div className="sjtu-ui-showcase">
      <div className="sjtu-ui-showcase-row">
        <Button>主要操作</Button>
        <Button variant="outline">次要操作</Button>
        <Button variant="ghost">取消</Button>
        <Button variant="link">查看详情</Button>
      </div>
      <div className="sjtu-ui-showcase-row">
        <Button size="sm">紧凑操作</Button>
        <Button size="icon" aria-label="添加">
          <Plus aria-hidden="true" />
        </Button>
        <Button disabled>禁用</Button>
        <Button loading loadingLabel="保存中…">
          保存
        </Button>
      </div>
    </div>
  ),
};
