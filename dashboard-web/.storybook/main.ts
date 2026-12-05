import { fileURLToPath } from "node:url";
import type { StorybookConfig } from "@storybook/react-vite";

const config: StorybookConfig = {
  stories: ["../src/ui/stories/**/*.stories.tsx"],
  staticDirs: [
    { from: "../node_modules/pdfjs-dist/cmaps", to: "/pdf-assets/cmaps" },
    { from: "../node_modules/pdfjs-dist/standard_fonts", to: "/pdf-assets/standard_fonts" },
    { from: "../node_modules/pdfjs-dist/wasm", to: "/pdf-assets/wasm" },
  ],
  addons: ["@storybook/addon-docs", "@storybook/addon-a11y"],
  framework: {
    name: "@storybook/react-vite",
    options: { builder: { viteConfigPath: fileURLToPath(new URL("./vite.config.ts", import.meta.url)) } },
  },
  core: { disableTelemetry: true },
  features: { docgenServer: false },
  typescript: { reactDocgen: "react-docgen" },
};
export default config;
