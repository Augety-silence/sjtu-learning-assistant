/** 为既有介绍页加入独立动效资源，保持演示运行时和资料参数。 */
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';

const input = path.resolve(process.argv[2] || 'website/public/index.html');
const output = path.resolve(process.argv[3] || input);
const release = '20261215-4';
let html = fs.readFileSync(input, 'utf8');
if (!html.includes('getDownloadContent') || !html.includes('mountScrollShowcase')) {
  throw new Error('缺少既有15页介绍与下载实现');
}
html = html.replace(/\n \/\* sjtu-motion-start \*\/[\s\S]*?\/\* sjtu-motion-end \*\//, '');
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
 for(const filename of ['particles.js','motion.js']){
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
