import type { Meta, StoryObj } from "@storybook/react-vite";
import type { ThemeMode } from "@/lib/types";
import { ProductShowcase } from "../product/ProductShowcase";

const meta = {
  title: "产品展示/产品与组件",
  component: ProductShowcase,
  tags: ["!autodocs"],
  parameters: { layout: "fullscreen", controls: { disable: true } },
  render: (_args, context) => (
    <ProductShowcase theme={context.globals.theme as ThemeMode} />
  ),
} satisfies Meta<typeof ProductShowcase>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Showcase: Story = { name: "交互展示与组件目录" };
