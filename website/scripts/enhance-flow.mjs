/** 保留序列化应用资源；窗口外控制章节，窗口内部手势隔离。 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';

const VERSION = '20261216-flow-3';
const MARKER = '/* sjtu-natural-flow-v1 */';
const ASSET_HOOK = `
 /* sjtu-flow-assets */
 {
 const flowBase=new URL('./',location.href);
 const flowStyle=document.createElement('link');flowStyle.rel='stylesheet';flowStyle.href=new URL('flow.css?v=${VERSION}',flowBase).href;document.head.append(flowStyle);
 const flowScript=document.createElement('script');flowScript.src=new URL('flow.js?v=${VERSION}',flowBase).href;flowScript.async=false;document.body.append(flowScript);
 }
 /* sjtu-flow-assets-end */
`;
const ASSET_ANCHOR = 'if(scrollMount)scrollMount(scrollModules,scrollPlan,scrollStyle);';

function withAssets(source) {
  return source.includes('/* sjtu-flow-assets */') ? source.replace(/\n \/\* sjtu-flow-assets \*\/[\s\S]*?\/\* sjtu-flow-assets-end \*\/\n/, ASSET_HOOK) : once(source, ASSET_ANCHOR, ASSET_ANCHOR + ASSET_HOOK);
}
function stripAssets(source) {
  return source.replace(/\n \/\* sjtu-flow-assets \*\/[\s\S]*?\/\* sjtu-flow-assets-end \*\/\n/, '');
}
function withLayoutStability(source) {
  if (source.includes('/* sjtu-flow-layout */')) return source;
  const start = source.indexOf('function mountScrollShowcase(');
  const end = source.indexOf('})(modules,plan,style,', start);
  if (start < 0 || end < 0) throw new Error('缺少布局观察宿主');
  let host = source.slice(start, end);
  host = once(host, '  function arbitrate() {', '  /* sjtu-flow-layout */\n  function arbitrate(layoutOnly = false) {');
  const header = '    const header = shell.querySelector(".story-header").getBoundingClientRect().height || (innerWidth <= 900 ? 60 : 72);';
  host = once(host, header, header + `
    if (layoutOnly && active) {
      const box = states.get(active.id).page.getBoundingClientRect();
      const readingPoint = header + (innerHeight - header) * .35;
      if (box.top <= readingPoint && box.bottom > readingPoint) {align();return;}
    }`);
  host = once(host, '      arbitrate();\n    }, {rootMargin:', '      arbitrate(true);\n    }, {rootMargin:');
  host = once(host, '      align(); arbitrate();', '      align(); arbitrate(true);');
  return source.slice(0, start) + host + source.slice(end);
}

function withPageRestore(source) {
  if (source.includes('/* sjtu-flow-page-restore */')) return source;
  const start = source.indexOf('function mountScrollShowcase(');
  const end = source.indexOf('})(modules,plan,style,', start);
  if (start < 0 || end < 0) throw new Error('缺少页面恢复宿主');
  let host = source.slice(start, end);
  host = once(host, 'window.removeEventListener("pagehide",cleanup);', 'window.removeEventListener("pagehide",pageHide);window.removeEventListener("pageshow",pageShow);');
  host = once(host, '  window.addEventListener("pagehide",cleanup,{once:true});', `  /* sjtu-flow-page-restore */
  function pageHide(event) {
    if (!event.persisted) {cleanup();return;}
    halt();interruptNavigation();cancelAnimationFrame(scrollFrame);scrollFrame=0;
  }
  function pageShow(event) {if (event.persisted && !closed) onResize();}
  window.addEventListener("pagehide",pageHide);
  window.addEventListener("pageshow",pageShow);`);
  return source.slice(0, start) + host + source.slice(end);
}

function withChapterControl(source) {
  if (source.includes('/* sjtu-flow-chapter-control */')) return source.replace('  // touch 与 iframe 边缘手势共用章节锁。', '  // 窗口外 touch 控制章节，窗口内部始终隔离。');
  const start = source.indexOf('function mountScrollShowcase(');
  const end = source.indexOf('})(modules,plan,style,', start);
  if (start < 0 || end < 0) throw new Error('缺少章节导航宿主');
  let host = source.slice(start, end);
  host = once(host, '    if (!target || closed) return;', '    if (!target || closed) return;\n    /* sjtu-flow-chapter-control */\n    window.__SJTU_FLOW__?.beginNavigation(id);');
  host = once(host, '  window.addEventListener("wheel",interruptNavigation,{passive:true});', '  // wheel 手势锁由 flow.js 统一持有，惯性不会解除正在进行的导航。');
  host = once(host, '  window.addEventListener("touchstart",interruptNavigation,{passive:true});', '  // 窗口外 touch 控制章节，窗口内部始终隔离。');
  return source.slice(0, start) + host + source.slice(end);
}

function once(source, before, after) {
  if (source.split(before).length !== 2) throw new Error('无法唯一定位滚动宿主：' + before.slice(0, 100));
  return source.replace(before, after);
}

export function transformFlowHtml(input) {
  if (input.includes(MARKER)) return withChapterControl(withPageRestore(withAssets(withLayoutStability(input))));
  const start = input.indexOf('function mountScrollShowcase(');
  const end = input.indexOf('})(modules,plan,style,', start);
  if (start < 0 || end < 0) throw new Error('缺少序列化滚动宿主');
  const prefix = input.slice(0, start);
  let host = input.slice(start, end);
  let tail = input.slice(end);
  host = once(host, '  let viewportWidth = innerWidth, viewportHeight = innerHeight;',
    `${MARKER}\n  let navigationStartedAt = 0, navigationTimer = 0;\n  let viewportWidth = innerWidth, viewportHeight = innerHeight;`);
  const lock = '    if(navigationTarget) {const target=navigationTarget==="story-end"?shell.querySelector(".story-footer"):navigationTarget==="welcome"?shell.querySelector(".story-landing"):states.get(navigationTarget)?.page;if(target && Math.abs(target.getBoundingClientRect().top-header)>3)return;navigationTarget=null;}';
  host = once(host, lock, `    if (navigationTarget) {
      const target = navigationTarget === "story-end" ? shell.querySelector(".story-footer") : navigationTarget === "welcome" ? shell.querySelector(".story-landing") : states.get(navigationTarget)?.page;
      if (target && performance.now() - navigationStartedAt < 1200 && Math.abs(target.getBoundingClientRect().top - header) > 3) return;
      navigationTarget = null; clearTimeout(navigationTimer);
    }`);
  host = once(host, '    navigationTarget=id;', '    navigationTarget=id; navigationStartedAt=performance.now(); clearTimeout(navigationTimer);\n    navigationTimer=setTimeout(()=>{navigationTarget=null;arbitrate();},1200);');
  host = once(host, '    target.scrollIntoView({block:"start",behavior:reduced()?"instant":"smooth"});',
    '    const header=shell.querySelector(".story-header").getBoundingClientRect().height;\n    window.scrollTo({top:Math.max(0,target.getBoundingClientRect().top+window.scrollY-header),left:window.scrollX,behavior:reduced()?"instant":"smooth"});');
  const resizeStart = host.indexOf('  function onResize() {');
  const resizeEnd = host.indexOf('  function interruptNavigation()', resizeStart);
  if (resizeStart < 0 || resizeEnd < 0) throw new Error('缺少窗口变化处理');
  host = host.slice(0, resizeStart) + `  function onResize() {
    viewportWidth = innerWidth; viewportHeight = innerHeight;
    align(); onScroll();
  }
` + host.slice(resizeEnd);
  host = once(host, '  function interruptNavigation(){navigationTarget=null;}',
    '  function interruptNavigation(){navigationTarget=null;clearTimeout(navigationTimer);}\n  window.addEventListener("sjtu-flow-input",interruptNavigation);');
  host = once(host, 'window.removeEventListener("wheel",interruptNavigation);',
    'window.removeEventListener("wheel",interruptNavigation);window.removeEventListener("sjtu-flow-input",interruptNavigation);clearTimeout(navigationTimer);window.__SJTU_FLOW__?.cleanup();');
  host = once(host, '      navigate, pause:() => halt(),', '      navigate, cancelNavigation:interruptNavigation, pause:() => halt(),');
  tail = once(tail, 'html.story-ready { scroll-snap-type: y mandatory; }', 'html.story-ready { scroll-snap-type: none; }');
  let output = prefix + host + tail;
  output = withChapterControl(withPageRestore(withLayoutStability(withAssets(output))));
  // All mutations occur outside the resource dictionary and pageGuard prefix.
  const resultStart = output.indexOf('function mountScrollShowcase(');
  // The only prefix addition is the external flow assets loader.
  if (stripAssets(output.slice(0, resultStart)) !== stripAssets(prefix)) throw new Error('应用资源或 pageGuard 被意外修改');
  if (transformFlowHtml(output) !== output) throw new Error('滚动变换不幂等');
  return output;
}

export const enhanceFlow = transformFlowHtml;

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const input = path.resolve(process.argv[2] || 'website/public/index.html');
  const output = path.resolve(process.argv[3] || input);
  const original = fs.readFileSync(input, 'utf8');
  const result = transformFlowHtml(original);
  fs.mkdirSync(path.dirname(output), { recursive: true });
  fs.writeFileSync(output, result);
  console.log(JSON.stringify({ version: VERSION, changed: original !== result, bytes: Buffer.byteLength(result), sha256: createHash('sha256').update(result).digest('hex'), preservedResourceDictionary: true, preservedPageGuard: true }));
}
