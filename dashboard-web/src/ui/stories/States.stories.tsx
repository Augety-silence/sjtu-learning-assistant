import type { Meta, StoryObj } from "@storybook/react-vite";
import { Button, EmptyState, ErrorState, LoadingState } from "..";

const meta = {
  title: "组件/内容状态",
  parameters: {
    docs: {
      description: {
        component:
          "统一加载、空、错误状态；加载与重试有 busy 语义，减少动态效果时立即显示。",
      },
    },
  },
} satisfies Meta;
export default meta;
type Story = StoryObj<typeof meta>;
export const Loading: Story = {
  name: "加载",
  render: () => <LoadingState label="正在读取模拟资料…" />,
};
export const Empty: Story = {
  name: "空内容",
  render: () => (
    <EmptyState
      title="暂无资料"
      description="先选择课程，或添加本地文件。"
      action={<Button variant="outline">选择课程</Button>}
    />
  ),
};
export const Error: Story = {
  name: "错误与重试",
  render: () => (
    <ErrorState
      message="模拟服务暂时不可用。"
      retry={() => new Promise((resolve) => setTimeout(resolve, 700))}
    />
  ),
};
