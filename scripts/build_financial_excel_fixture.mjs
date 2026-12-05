import { fileURLToPath } from "node:url";
import { build } from "../dashboard-web/node_modules/vite/dist/node/index.js";
import react from "../dashboard-web/node_modules/@vitejs/plugin-react/dist/index.js";
const root = fileURLToPath(new URL("../dashboard-web/",import.meta.url));
await build({ root, configFile:false, base:"./", plugins:[react()], resolve:{alias:{"@":`${root}src`}},
  build:{outDir:"financial-excel-preview-dist",emptyOutDir:true,rollupOptions:{input:`${root}tests/fixtures/financial-excel.html`}} });
