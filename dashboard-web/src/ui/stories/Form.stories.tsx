import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { Field, InfoTooltip, Input, SecretInput } from "..";

const meta = {
  title: "组件/输入与提示",
  component: Input,
  args: { "aria-label": "输入框", placeholder: "请输入内容" },
  parameters: {
    docs: {
      description: {
        component:
          "Input 保留原生属性与 ref。Field 统一 label、hint、error 的关联；实际 required 属性传给控件。SecretInput 示例仅包含模拟字符串。",
      },
    },
  },
} satisfies Meta<typeof Input>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Default: Story = { name: "默认输入" };
export const Disabled: Story = {
  name: "禁用输入",
  args: { disabled: true, value: "不可修改", readOnly: true },
};
export const Validation: Story = {
  name: "表单校验",
  render: () => (
    <div className="sjtu-ui-showcase" style={{ maxWidth: 460 }}>
      <Field label="名称" hint="最多 80 个字" required>
        {(control) => <Input {...control} required placeholder="输入名称" />}
      </Field>
      <Field label="邮箱" error="请输入有效邮箱地址">
        {(control) => (
          <Input {...control} type="email" defaultValue="invalid-demo" />
        )}
      </Field>
    </div>
  ),
};
function DemoSecret() {
  const [value, setValue] = useState("example-only");
  return (
    <SecretInput
      label="模拟密码"
      hint="仅演示显示与隐藏"
      value={value}
      placeholder="输入模拟密码"
      autoComplete="off"
      required={false}
      active
      onChange={setValue}
    />
  );
}
export const Secret: Story = {
  name: "模拟密码显示",
  render: () => (
    <div style={{ maxWidth: 460 }}>
      <DemoSecret />
    </div>
  ),
};
export const Tooltip: Story = {
  name: "说明提示",
  render: () => (
    <div className="sjtu-ui-showcase-row">
      <span>同步范围</span>
      <InfoTooltip label="查看同步说明">
        只同步所选课程。支持键盘焦点、Escape 关闭和窗口边界定位。
      </InfoTooltip>
    </div>
  ),
};
