import { cpSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig, type ResolvedConfig } from "vite";

export default defineConfig(({ mode }) => {
  const nativeMode = mode === "preview-native" || mode === "bugfix-native";
  const outputPath =
    mode === "bugfix-native"
      ? "bugfix-native-dist"
      : mode === "preview-native"
        ? "preview-native-dist"
        : "dist";
  let resolved: ResolvedConfig;
  return {
    base: "./",
    plugins: [
      react(),
      {
        name: "pdf-local-assets",
        configResolved(config) {
          resolved = config;
        },
        // Only successful writes need assets; dev/test teardown must not create them.
        writeBundle() {
          const assets = resolve(
            resolved.root,
            resolved.build.outDir,
            "pdf-assets",
          );
          mkdirSync(assets, { recursive: true });
          for (const directory of ["cmaps", "standard_fonts", "wasm"]) {
            cpSync(
              resolve(resolved.root, "node_modules/pdfjs-dist", directory),
              resolve(assets, directory),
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
            if (/\/node_modules\/katex\//.test(id)) return "math-vendor";
            // Keep the adapter with the reader. It imports both math and Markdown.
            if (/\/node_modules\/rehype-katex\//.test(id)) return;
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
