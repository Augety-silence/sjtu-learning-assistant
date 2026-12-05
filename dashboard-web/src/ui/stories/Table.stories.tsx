import type { Meta, StoryObj } from "@storybook/react-vite";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "..";

const meta = {
  title: "组件/表格",
  component: Table,
  parameters: {
    docs: {
      description: {
        component:
          "长文本可选择换行或省略。宽表只在实际溢出时增加可聚焦、有名称的滚动区域，支持键盘横向滚动。",
      },
    },
  },
} satisfies Meta<typeof Table>;
export default meta;
type Story = StoryObj<typeof meta>;
function SampleTable({ wide = false }: { wide?: boolean }) {
  return (
    <Table
      aria-label="模拟课程资料"
      style={wide ? { minWidth: 800 } : undefined}
    >
      <caption className="text-left text-sm">模拟课程资料</caption>
      <TableHeader>
        <TableRow>
          <TableHead>文件名</TableHead>
          <TableHead>格式</TableHead>
          <TableHead>状态</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        <TableRow>
          <TableCell className="whitespace-normal break-words">
            线性代数第一讲：矩阵运算与线性方程组.pdf
          </TableCell>
          <TableCell>PDF</TableCell>
          <TableCell>已同步</TableCell>
        </TableRow>
        <TableRow>
          <TableCell title="模拟课程项目资料汇总与本周阅读清单.pdf">
            模拟课程项目资料汇总与本周阅读清单.pdf
          </TableCell>
          <TableCell>PDF</TableCell>
          <TableCell>等待同步</TableCell>
        </TableRow>
      </TableBody>
    </Table>
  );
}
export const Default: Story = {
  name: "默认与长文本",
  render: () => <SampleTable />,
};
export const Overflow: Story = {
  name: "宽表横向滚动",
  render: () => (
    <div style={{ maxWidth: 380 }}>
      <SampleTable wide />
    </div>
  ),
};
