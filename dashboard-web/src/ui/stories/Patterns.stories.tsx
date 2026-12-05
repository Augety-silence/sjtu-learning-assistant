import type { Meta, StoryObj } from "@storybook/react-vite";
import { useRef, useState } from "react";
import { Button, Dialog, Field, Input, Panel, StatusBadge } from "..";

const meta = {
  title: "组合模式/面板与弹窗",
  component: Dialog,
  args: {
    open: false,
    onOpenChange: () => undefined,
    title: "演示",
    children: null,
  },
  parameters: {
    docs: {
      description: {
        component:
          "Dialog 受控 open/onOpenChange；自动圈定焦点、Escape 关闭、背景隔离和关闭后焦点恢复。Panel 统一标题、说明、操作区域与内容结构。",
      },
    },
  },
} satisfies Meta<typeof Dialog>;
export default meta;
type Story = StoryObj<typeof meta>;
function DialogExample() {
  const [open, setOpen] = useState(false);
  const focus = useRef<HTMLInputElement>(null);
  return (
    <>
      <Button onClick={() => setOpen(true)}>打开设置弹窗</Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title="演示设置"
        description="可使用 Tab 导航，Escape 关闭。"
        initialFocusRef={focus}
        footer={
          <>
            <Button variant="outline" onClick={() => setOpen(false)}>
              取消
            </Button>
            <Button onClick={() => setOpen(false)}>保存</Button>
          </>
        }
      >
        <Field label="显示名称" hint="仅演示控件交互">
          {(control) => (
            <Input {...control} ref={focus} defaultValue="学习助手" />
          )}
        </Field>
      </Dialog>
    </>
  );
}
export const Modal: Story = {
  name: "可操作弹窗",
  render: () => <DialogExample />,
};
export const ContentPanel: Story = {
  name: "内容面板",
  render: () => (
    <Panel
      title="课程资料"
      description="面板的说明与主要操作区域"
      action={
        <>
          <StatusBadge tone="success">已同步</StatusBadge>
          <Button size="sm" variant="outline">
            查看全部
          </Button>
        </>
      }
    >
      <p>使用统一内容容器组织列表、表单或详情。</p>
    </Panel>
  ),
};
