/** 在序列化介绍运行时的唯一初始化锚点加入独立品牌资源。 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const directory = path.dirname(fileURLToPath(import.meta.url));
const marker = /\n[ \t]*\/\* sjtu-identity-start \*\/[\s\S]*?\/\* sjtu-identity-end \*\//g;

export function enhanceIdentity(html, options = {}) {
  const release = options.release || '20261216-1';
  if (!/^[\w.-]+$/.test(release)) throw new Error('无效的品牌资源版本');
  const anchor = 'if(scrollMount)scrollMount(scrollModules,scrollPlan,scrollStyle);';
  const clean = html.replace(marker, '');
  if (clean.split(anchor).length !== 2) throw new Error('无法唯一定位介绍宿主初始化');
  const svg = fs.readFileSync(path.join(directory, '../public/brand-mark.svg'), 'utf8');
  if (!svg.includes('viewBox="0 0 112 112"') || !svg.includes('千丝万缕聚合')) throw new Error('品牌标识缺失');
  const hook = `
 /* sjtu-identity-start */
 {
  document.documentElement.dataset.identityRelease=${JSON.stringify(release)};
  window.__SJTU_IDENTITY_MARK__=${JSON.stringify(svg).replace(/</g, '\\u003c')};
  const identityBase=new URL('./',location.href);
  const identityStyle=document.createElement('link');
  identityStyle.rel='stylesheet';identityStyle.href=new URL('identity.css?v=${release}',identityBase).href;
  identityStyle.dataset.sjtuIdentity='true';document.head.append(identityStyle);
  const identityScript=document.createElement('script');
  identityScript.src=new URL('identity.js?v=${release}',identityBase).href;
  identityScript.async=false;identityScript.dataset.sjtuIdentity='true';document.body.append(identityScript);
 }
 /* sjtu-identity-end */`;
  return clean.replace(anchor, anchor + hook);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  const input = path.resolve(process.argv[2] || path.join(directory, '../public/index.html'));
  const output = path.resolve(process.argv[3] || input);
  const html = enhanceIdentity(fs.readFileSync(input, 'utf8'));
  fs.mkdirSync(path.dirname(output), { recursive: true });
  fs.writeFileSync(output, html);
  console.log(JSON.stringify({output,bytes:Buffer.byteLength(html),identityRelease:'20261216-1'}));
}
