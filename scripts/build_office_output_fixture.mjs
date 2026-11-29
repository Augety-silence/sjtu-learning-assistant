import { build } from "../dashboard-web/node_modules/vite/dist/node/index.js";
import { readFileSync, writeFileSync } from "node:fs";
process.chdir("dashboard-web");
await build({ configFile: "vite.config.ts", build: {outDir: "office-output-preview-dist", rollupOptions: {input: "tests/fixtures/office-output.html"}} });
// WKWebView 的 file 资源访问范围以入口目录为界，入口与 assets 同级。
writeFileSync("office-output-preview-dist/office-output.html",
  readFileSync("office-output-preview-dist/tests/fixtures/office-output.html", "utf8")
    .replaceAll("../../assets/", "./assets/"));
