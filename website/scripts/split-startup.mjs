/** 将原离线资源逐字外置，先显示同一下载首页。不会改变 Gallery 资源与任务实现。 */
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { createHash } from 'node:crypto';
import { splitFontResources } from './split-font-resources.mjs';
const dir = path.resolve(process.argv[2] || 'website/public');
const filename = path.join(dir, 'index.html');
const original = fs.readFileSync(filename, 'utf8');
if (original.includes('data-sjtu-progressive')) {
  console.log(JSON.stringify({ message: '首页已拆分，保留当前资源与运行时。', ...splitFontResources(dir) }));
  process.exit(0);
}
const match = [...original.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)].find(item => item[1].includes('function runtime('));
if (!match) throw new Error('原演示运行时缺失');
const script = match[1], open = script.indexOf('})(') + 3;
if (open < 3 || script[open] !== '{') throw new Error('资源参数不能唯一定位');
// JSON 对象无代码；字符串中的花括号不会计入深度。
let depth = 0, quoted = false, escaped = false, end;
for (let i = open; i < script.length; i++) {
  const c = script[i];
  if (quoted) { if (escaped) escaped = false; else if (c === '\\') escaped = true; else if (c === '"') quoted = false; }
  else if (c === '"') quoted = true;
  else if (c === '{') depth++;
  else if (c === '}' && --depth === 0) { end = i + 1; break; }
}
if (!end) throw new Error('资源 JSON 不完整');
const resources = script.slice(open, end), parsed = JSON.parse(resources), tail = script.slice(end);
if (Object.keys(parsed).length !== 441) throw new Error('资源数量发生变化');
const ctx = { window: {}, document: {} };
vm.runInNewContext('((...args)=>{globalThis.args=args})(null' + tail, ctx, { timeout: 10000 });
const i = tail.indexOf('function getDownloadContent()'), j = tail.indexOf('}));})),', i) + 1;
if (i < 0 || j <= i) throw new Error('原下载首页工厂缺失');
const landing = vm.runInNewContext('(' + tail.slice(i, j) + ')()', {}, { timeout: 1000 });
landing.welcomeHtml = landing.welcomeHtml.replaceAll('<h3>', '<h2>').replaceAll('</h3>', '</h2>');
const shellStyle = (ctx.args[6]() + landing.style).replace('.download-platform h3', '.download-platform :is(h2,h3)');
const runtime = 'window.__SJTU_BOOT_GALLERY__ = (resources) => ' + script.slice(0, open) + 'resources' + tail;
const sha256 = createHash('sha256').update(resources).digest('hex');
const finalRuntime = runtime.replaceAll('20261216-11', '20261217-12').replace('<h3>macOS</h3>', '<h2>macOS</h2>').replace('<h3>Windows</h3>', '<h2>Windows</h2>').replace('.download-platform h3', '.download-platform :is(h2,h3)');
const runtimeSha = createHash('sha256').update(finalRuntime).digest('hex');
fs.writeFileSync(path.join(dir, 'story-resources.json'), resources);
fs.writeFileSync(path.join(dir, 'story-runtime.js'), finalRuntime);
const html = `<!doctype html><html lang="zh-CN" data-ui-release="2" data-site-release="20261217-12" data-sjtu-progressive="true"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>上海交通大学学习助手</title><style>${shellStyle}
html[data-sjtu-progressive] { scroll-snap-type:none; }
.story-boot-status { display:flex; align-items:center; gap:14px; min-height:28px; margin:16px 0 0; color:var(--story-muted); font-size:14px; line-height:24px; }
.story-boot-status button { padding:0; border:0; background:transparent; color:var(--story-ink); font:inherit; text-decoration:underline; text-underline-offset:4px; cursor:pointer; }
.story-boot-status button[hidden] { display:none; }
a:focus-visible,button:focus-visible { outline:2px solid var(--story-ink); outline-offset:4px; }
</style><link rel="stylesheet" href="identity.css?v=20261217-12"><link rel="stylesheet" href="responsive.css?v=20261217-12"></head><body><main class="story-shell" data-sjtu-identity="true"><header class="story-header"><a class="story-brand" href="#welcome">SJTU<span>学习助手</span></a></header><section id="welcome" class="story-landing" aria-labelledby="welcome-title">${landing.welcomeHtml}</section></main><script src="boot.js?v=20261217-12" defer data-resources-sha="${sha256}" data-runtime-sha="${runtimeSha}"></script><noscript><p>功能演示需要启用 JavaScript；上方下载渠道仍可使用。</p></noscript></body></html>`;
fs.writeFileSync(filename, html.split('\n').map(line => line.trimEnd()).join('\n'));
const fontAssets = splitFontResources(dir);
console.log(JSON.stringify({ release:'20261217-12', originalHtmlBytes:Buffer.byteLength(original), htmlBytes:Buffer.byteLength(html), runtimeBytes:Buffer.byteLength(runtime), resourcesBytes:Buffer.byteLength(resources), resources:441, resourcesSha256:fontAssets.resourcesSha256, runtimeSha256:fontAssets.runtimeSha256, staticFonts:fontAssets.files.length }));
