import type { Meta, StoryObj } from "@storybook/react-vite";
import type { ThemeMode } from "@/lib/types";
import { ProductPreview } from "../product/ProductPreview";

const meta = {
  title: "实际产品/完整页面",
  component: ProductPreview,
  tags: ["!autodocs"],
  parameters: {
    layout: "fullscreen",
    controls: { exclude: ["theme"] },
    docs: {
      description: {
        component:
          "直接挂载生产 App 与原有侧栏、页面布局。消息、课程、录像、云盘和知识库均为合成数据；支持页面导航、筛选、阅读、内存日程与文件夹操作和演示 AI 回复。登录、发信、上传、下载及真实模型调用需在桌面应用完成。",
      },
    },
  },
  args: { view: "overview", scenario: "ready" },
  argTypes: {
    scenario: {
      control: "select",
      options: ["ready", "empty", "error", "loading"],
    },
  },
  render: (args, context) => (
    <ProductPreview {...args} theme={context.globals.theme as ThemeMode} />
  ),
} satisfies Meta<typeof ProductPreview>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Overview: Story = { name: "01 概览与完整导航" };
export const Calendar: Story = {
  name: "02 日程与个人安排",
  args: { view: "calendar" },
};
export const Messages: Story = {
  name: "03 消息与邮件阅读",
  args: { view: "messages" },
};
export const Assignments: Story = {
  name: "04 作业中心",
  args: { view: "assignments" },
};
export const Materials: Story = {
  name: "05 课程资料与文件树",
  args: { view: "materials" },
};
export const Videos: Story = {
  name: "06 课程视频与字幕",
  args: { view: "videos" },
};
export const Drive: Story = { name: "07 交大云盘", args: { view: "backup" } };
export const Knowledge: Story = {
  name: "08 课程知识库",
  args: { view: "knowledge" },
};
export const AIWorkspace: Story = {
  name: "09 AI 对话工作区",
  args: { view: "ai-chat" },
};
export const Settings: Story = {
  name: "10 设置与服务接入",
  args: { view: "settings" },
};
export const CampusWeb: Story = {
  name: "11 校内网页入口",
  args: { view: "campus-web" },
};
export const EmptyMessages: Story = {
  name: "消息 · 空列表",
  args: { view: "messages", scenario: "empty" },
};
export const FailedMessages: Story = {
  name: "消息 · 读取失败",
  args: { view: "messages", scenario: "error" },
};
export const LoadingOverview: Story = {
  name: "概览 · 加载中",
  args: { scenario: "loading" },
};
