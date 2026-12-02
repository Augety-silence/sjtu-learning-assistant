import { build } from "../dashboard-web/node_modules/vite/dist/node/index.js";
process.chdir("dashboard-web");
await build({configFile:"vite.config.ts",build:{outDir:"control-audit-preview-dist",rollupOptions:{input:"control-audit-check.html"}}});
