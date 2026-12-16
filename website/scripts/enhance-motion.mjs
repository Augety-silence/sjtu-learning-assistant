/** 为既有介绍页加入独立动效资源，保持演示运行时和资料参数。 */
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { enhanceSurvey } from './survey-adapter.mjs';
import { enhanceTheme } from './enhance-theme.mjs';
import { enhanceFlow } from './enhance-flow.mjs';
import { enhanceIdentity } from './enhance-identity.mjs';
import { enhanceContent } from './enhance-content.mjs';
import { enhanceTasks } from './enhance-tasks.mjs';
import { enhanceTaskGallery } from './task-gallery.mjs';
import { enhanceResponsive } from './enhance-responsive.mjs';

const input = path.resolve(process.argv[2] || 'website/public/index.html');
const output = path.resolve(process.argv[3] || input);
const release = '20261217-12';
let html = fs.readFileSync(input, 'utf8');
if (html.includes('data-sjtu-progressive')) {
  throw new Error('渐进首页已装配；请对拆分前的完整离线导出运行增强，再运行 split-startup.mjs。不能把首页壳当作原演示源。');
}
if (!html.includes('getDownloadContent') || !html.includes('mountScrollShowcase')) {
  throw new Error('缺少既有15页介绍与下载实现');
}
html = html.replace(/\n \/\* sjtu-motion-start \*\/[\s\S]*?\/\* sjtu-motion-end \*\//, '');
if (!html.includes('/* sjtu-recording-adapter */') && !html.includes('/* sjtu-survey-animation-adapter */')) {
  const activation = '    live.hidden = false;\n    live.inert = true;\n    live.dataset.manual = String(!autoplay);';
  if (html.split(activation).length !== 2) throw new Error('无法定位模块激活流程');
  const adapter = `    /* sjtu-recording-adapter */
    if (module.id === "resources") {
      live.hidden = true; live.inert = true; frameDocument = null;
      state.page.dataset.recording = "true";
      updateRecords(module, []);
      const started = performance.now();
      function openRecording() {
        if (closed || active !== module || token !== sequence) return;
        const demo = window.__SJTU_RECORDING_DEMO__;
        if (!demo) {
          if (performance.now() - started > 15000) setStatus(module, "failed", "文件与真实流程暂未打开，请重试");
          else readyTimer = setTimeout(openRecording, 80);
          return;
        }
        try {
          let host = state.slot.querySelector(".recording-host");
          if (!host) {host = document.createElement("div");host.className = "recording-host";state.slot.append(host);}
          demo.mount(host); demo.activate({autoplay: Boolean(autoplay)});
          state.slot.querySelector(".story-wait")?.setAttribute("hidden", "");
          setStatus(module, "ready", "真实流程与本机文件已就绪");
        } catch (error) {setStatus(module, "failed", String(error.message || error));}
      }
      openRecording(); return;
    }
`;
  html = html.replace(activation, adapter + activation);
  html = html.replace('    api()?.pause();', '    if (active?.id === "resources") window.__SJTU_RECORDING_DEMO__?.pause();\n    api()?.pause();');
  html = html.replace('function cleanup() {closed=true;halt();', 'function cleanup() {closed=true;halt();window.__SJTU_RECORDING_DEMO__?.cleanup();window.__SJTU_RESTORE_FILE_FETCH__?.();');
  html = html.replace('return modules.filter(module => module.scenes.length);', 'return modules.filter(module => module.id === "resources" || module.scenes.length);');
  html = html.replace('function getScrollPlaybackPlan(scene, module) {', 'function getScrollPlaybackPlan(scene, module) {\n  if (!scene || module.id === "resources") return {sceneId:scene?.id || "recording-flow",stepIndices:[],total:0};');
  html = html.replace('resources: "本机文件\\n直接接着读",', 'resources: "从本机附件\\n到问卷发布",');
  html = html.replace('"把示例文件带进来，直接打开阅读。"', '"回看真实操作流程，也可以选择自己的文件，在页面内直接预览。"');
}
html = enhanceResponsive(enhanceTasks(enhanceTaskGallery(enhanceContent(enhanceIdentity(enhanceFlow(enhanceTheme(enhanceSurvey(html))), {release})))));
const anchor = 'if(scrollMount)scrollMount(scrollModules,scrollPlan,scrollStyle);';
if (html.split(anchor).length !== 2) throw new Error('无法唯一定位介绍宿主初始化');
const hook = `
 /* sjtu-motion-start */
 document.documentElement.dataset.siteRelease='${release}';
 document.documentElement.dataset.effectsRelease='${release}';
 const effectsBase=new URL('./',location.href);
 for(const link of document.querySelectorAll('.story-shell a[href$="components.html"]')){
  link.href=new URL('components.html',effectsBase).href;
 }
 const effectsStyle=document.createElement('link');
 effectsStyle.rel='stylesheet';effectsStyle.href=new URL('motion.css?v=${release}',effectsBase).href;
 effectsStyle.dataset.sjtuEffects='true';document.head.append(effectsStyle);
 for(const filename of ['survey-preview.css','survey-story.css','chapter-motion.css','responsive.css']){
  const sheet=document.createElement('link');sheet.rel='stylesheet';sheet.href=new URL(filename+'?v='+document.documentElement.dataset.siteRelease,effectsBase).href;document.head.append(sheet);
 }
 for(const filename of ['particles.js','motion.js','survey-data.js','survey-preview.js','survey-story.js','chapter-motion.js']){
  const enhancement=document.createElement('script');
  enhancement.src=new URL(filename+'?v=${release}',effectsBase).href;
  enhancement.async=false;enhancement.dataset.sjtuEffects='true';
  document.body.append(enhancement);
 }
 /* sjtu-motion-end */`;
html = html.replace(anchor, anchor + hook).replace(/data-site-release="[^"]+"/, `data-site-release="${release}"`);
fs.mkdirSync(path.dirname(output), { recursive: true });
fs.writeFileSync(output, html);
console.log(JSON.stringify({ release, sha256: createHash('sha256').update(html).digest('hex'), bytes: Buffer.byteLength(html), preservedGalleryParameters: true }));
