import { build } from "../dashboard-web/node_modules/vite/dist/node/index.js";
process.chdir("dashboard-web");
await build({ configFile: "vite.config.ts", build: { outDir: "slide-search-preview-dist", rollupOptions: { input: "slide-search-check.html" } } });
