import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { resolve } from "node:path";
import { build, createServer } from "../dashboard-web/node_modules/vite/dist/node/index.js";
const root=fileURLToPath(new URL("../dashboard-web/",import.meta.url));
process.chdir(root);
await build({root,configFile:`${root}vite.config.ts`,build:{outDir:"mcp-config-preview-dist",emptyOutDir:true,rollupOptions:{input:`${root}tests/fixtures/mcp-config.html`}}});
// A caller's outDir must carry PDF resources, independently of production dist.
for (const directory of ["cmaps", "standard_fonts", "wasm"]) {
  const actual = readdirSync(resolve(root, "mcp-config-preview-dist/pdf-assets", directory)).sort();
  const expected = readdirSync(resolve(root, "node_modules/pdfjs-dist", directory)).sort();
  assert.ok(actual.length > 0, `缺少 PDF ${directory} 资源`);
  assert.deepEqual(actual, expected, `PDF ${directory} 未完整写入实际 outDir`);
}
console.log("MCP fixture 实际输出目录的 PDF 资源检查通过。");

// Dev/test teardown and failed builds must not produce output as a side effect.
const temporary = mkdtempSync(resolve(tmpdir(), "sjtu-pdf-assets-check-"));
const outDir = resolve(temporary, "output");
try {
  const server = await createServer({root,configFile:resolve(root,"vite.config.ts"),
    build:{outDir},server:{middlewareMode:true,hmr:false}});
  await server.close();
  assert.equal(existsSync(outDir), false, "测试服务关闭不能复制 PDF 资源");
  await assert.rejects(build({root,configFile:resolve(root,"vite.config.ts"),
    build:{outDir,emptyOutDir:true,rollupOptions:{input:resolve(temporary,"missing.html")}}}),
    /Could not resolve entry module/);
  assert.equal(existsSync(outDir), false, "失败构建不能复制 PDF 资源");
  console.log("服务关闭与失败构建的 PDF 资源副作用检查通过。");
} finally {
  rmSync(temporary, {recursive:true,force:true});
}
