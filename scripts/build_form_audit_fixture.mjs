import { build } from "../dashboard-web/node_modules/vite/dist/node/index.js";
process.chdir("dashboard-web");
await build({configFile:"vite.config.ts",build:{outDir:"form-audit-preview-dist",rollupOptions:{input:"form-audit-check.html"}}});
