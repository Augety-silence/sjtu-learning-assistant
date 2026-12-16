/** 为现有简报加入任务探索；不改变内嵌资源、模块顺序与演示内容。 */
export function enhanceContent(input) {
  if (typeof input !== 'string' || !input.includes('function getScrollModules')) {
    throw new TypeError('内容增强需要既有学习助手介绍页。');
  }
  let html = input.replace(/\n \/\* sjtu-content-start \*\/[\s\S]*?\/\* sjtu-content-end \*\//g, '');
  html = html.replace('<p class="download-eyebrow">上海交通大学学习助手</p>', '');
  html = html.replace(/<div class="download-bottom"><span>为交大学生的日常学习而做<\/span><span>(?:12 个功能模块 · 按任务探索|13 项功能 · 向下探索)<\/span><\/div>/, '');
  html = html.replace('网页内容与文件均为公开合成演示', '功能使用演示数据 · 问卷内容来自公开填写页');
  // 展开文案会移动预览位置；继续使用原观察器同步绝对定位的演示宿主。
  const observation = 'for (const state of states.values()) {observer.observe(state.slot); resizer.observe(state.slot);}';
  const dynamicObservation = 'for (const state of states.values()) {observer.observe(state.slot); resizer.observe(state.slot); resizer.observe(state.page);}\n    if(landing){resizer.observe(shell.querySelector(".story-landing"));resizer.observe(shell.querySelector(".story-footer"));}';
  if (html.includes(observation)) html = html.replace(observation, dynamicObservation);
  else if (!html.includes(dynamicObservation)) throw new Error('无法定位展开内容的布局观察器。');
  const anchor = 'if(scrollMount)scrollMount(scrollModules,scrollPlan,scrollStyle);';
  if (html.split(anchor).length !== 2) throw new Error('无法唯一定位介绍页初始化。');
  const enhancement = `
 /* sjtu-content-start */
 {
  const contentBase=new URL('./',location.href);
  const contentRelease=document.documentElement.dataset.siteRelease||'content';
  if(!document.querySelector('link[data-sjtu-content="true"]')){
   const sheet=document.createElement('link');sheet.rel='stylesheet';sheet.dataset.sjtuContent='true';
   sheet.href=new URL('explore.css?v='+contentRelease,contentBase).href;document.head.append(sheet);
  }
  if(!document.querySelector('script[data-sjtu-content="true"]')){
   const script=document.createElement('script');script.async=false;script.dataset.sjtuContent='true';
   script.src=new URL('explore.js?v='+contentRelease,contentBase).href;document.body.append(script);
  }
 }
 /* sjtu-content-end */`;
  return html.replace(anchor, anchor + enhancement);
}
