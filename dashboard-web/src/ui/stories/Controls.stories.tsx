import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import {
  FilterChip,
  MetaTag,
  StatusBadge,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "..";

const meta = {
  title: "组件/标签与导航",
  parameters: {
    docs: {
      description: {
        component:
          "状态色通过 tone 选择；筛选由 pressed 控制；Tabs 基于 Radix，支持方向键切换和受控状态。",
      },
    },
  },
} satisfies Meta;
export default meta;
type Story = StoryObj<typeof meta>;
export const Tones: Story = {
  name: "标签与状态",
  render: () => (
    <div className="sjtu-ui-showcase">
      <div className="sjtu-ui-showcase-row">
        <MetaTag>课程资料</MetaTag>
        <MetaTag>PDF</MetaTag>
      </div>
      <div className="sjtu-ui-showcase-row">
        {(["neutral", "info", "success", "warning", "danger"] as const).map(
          (tone, index) => (
            <StatusBadge key={tone} tone={tone}>
              {["未开始", "同步中", "已完成", "待处理", "失败"][index]}
            </StatusBadge>
          ),
        )}
      </div>
    </div>
  ),
};
function Filters() {
  const [selected, setSelected] = useState("全部");
  return (
    <div className="sjtu-ui-showcase-row" role="group" aria-label="文件类型">
      {["全部", "课件", "视频"].map((value, index) => (
        <FilterChip
          key={value}
          count={[12, 8, 4][index]}
          pressed={selected === value}
          onClick={() => setSelected(value)}
        >
          {value}
        </FilterChip>
      ))}
      <FilterChip pressed={false} disabled>
        禁用筛选
      </FilterChip>
    </div>
  );
}
export const Filter: Story = { name: "可操作筛选", render: () => <Filters /> };
export const Navigation: Story = {
  name: "键盘导航",
  render: () => (
    <Tabs defaultValue="list">
      <TabsList aria-label="内容视图">
        <TabsTrigger value="list">列表</TabsTrigger>
        <TabsTrigger value="detail">详情</TabsTrigger>
        <TabsTrigger value="disabled" disabled>
          禁用
        </TabsTrigger>
      </TabsList>
      <TabsContent value="list">
        <p>列表内容。使用方向键切换标签。</p>
      </TabsContent>
      <TabsContent value="detail">
        <p>详情内容。</p>
      </TabsContent>
    </Tabs>
  ),
};
