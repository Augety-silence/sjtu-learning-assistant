import type { Meta, StoryObj } from "@storybook/react-vite";
import { CloudDriveView } from "@/components/CloudDriveView";
import { CourseMaterialsView } from "@/components/CourseMaterialsView";
import { KnowledgeCompilerView } from "@/components/KnowledgeCompilerView";
import { MessagesView } from "@/components/MessagesView";
import type { ThemeMode } from "@/lib/types";
import { BusinessAIExample } from "../product/BusinessAIExample";
import { PreviewEnvironment } from "../product/PreviewEnvironment";
import "../product/ProductPreview.css";

const meta = {
  title: "业务组件/真实工作区",
  tags: ["!autodocs"],
  parameters: { layout: "fullscreen", controls: { disable: true } },
  decorators: [
    (Story, context) => (
      <PreviewEnvironment
        key={`${context.id}:${context.globals.theme}`}
        theme={context.globals.theme as ThemeMode}
      >
        <div className="sjtu-business-preview">
          <Story />
        </div>
      </PreviewEnvironment>
    ),
  ],
} satisfies Meta;
export default meta;
type Story = StoryObj<typeof meta>;
export const MessageReader: Story = {
  name: "消息列表与正文双栏",
  render: () => <MessagesView />,
};
export const DriveBrowser: Story = {
  name: "云盘文件浏览与操作",
  render: () => <CloudDriveView />,
};
export const MaterialTree: Story = {
  name: "课程资料树与预览",
  render: () => <CourseMaterialsView />,
};
export const KnowledgeReader: Story = {
  name: "知识库目录与阅读",
  render: () => <KnowledgeCompilerView />,
};
export const AIMessage: Story = {
  name: "AI 回复与工具执行卡",
  render: () => <BusinessAIExample />,
};
export const Activity: Story = {
  name: "AI 执行轨迹面板",
  render: () => <BusinessAIExample activityOnly />,
};
export const FileChange: Story = {
  name: "AI 文件修改提议与差异",
  render: () => <BusinessAIExample fileChange />,
};
