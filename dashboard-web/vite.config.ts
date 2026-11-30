import { cpSync, mkdirSync } from "node:fs";
import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig(({ mode }) => {
  const nativeMode = mode === "preview-native" || mode === "bugfix-native";
  const outputPath =
    mode === "bugfix-native"
      ? "bugfix-native-dist"
      : mode === "preview-native"
        ? "preview-native-dist"
        : "dist";
  return {
    base: "./",
    plugins: [
      react(),
      {
        name: "pdf-local-assets",
        closeBundle() {
          mkdirSync(`${outputPath}/pdf-assets`, { recursive: true });
          for (const directory of ["cmaps", "standard_fonts", "wasm"]) {
            cpSync(
              `node_modules/pdfjs-dist/${directory}`,
              `${outputPath}/pdf-assets/${directory}`,
              { recursive: true },
            );
          }
        },
      },
    ],
    resolve: {
      alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
    },
    build: {
      outDir: outputPath,
      emptyOutDir: true,
      rollupOptions: {
        ...(nativeMode
          ? {
              input:
                mode === "bugfix-native"
                  ? "bugfix-native-check.html"
                  : "preview-native-check.html",
            }
          : {}),
        output: {
          manualChunks(id) {
            if (!id.includes("/node_modules/")) return;
            if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id))
              return "react-vendor";
            if (
              /\/node_modules\/(motion|framer-motion|motion-dom|motion-utils)\//.test(
                id,
              )
            )
              return "motion-vendor";
            if (
              /\/node_modules\/(.*(remark|rehype|micromark|mdast|hast|unist|markdown|unified|vfile).*|bail|trough|zwitch)\//.test(
                id,
              )
            )
              return "markdown-vendor";
          },
        },
      },
    },
  };
});
