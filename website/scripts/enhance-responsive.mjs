/** 响应式窗口尺寸与当前章节保持同步，移除地址栏的迭代参数。 */
export function enhanceResponsive(input) {
  let html = input.replace(/\n[ \t]*\/\* sjtu-responsive-align \*\/[\s\S]*?\/\* sjtu-responsive-align-end \*\/\n/g, '')
    .replace(/<script data-sjtu-clean-url>[\s\S]*?<\/script>/g, '');
  const alignStart = html.indexOf('  function align() {');
  const alignEnd = html.indexOf('\n  function halt(', alignStart);
  if (alignStart < 0 || alignEnd < 0) throw new Error('无法定位功能窗口的尺寸同步。');
  const align = `  function align() {
    if (!active || closed) return;
    const box = states.get(active.id).slot.getBoundingClientRect();
    if (box.width <= 0 || box.height <= 0) return;
    live.style.left = box.left + window.scrollX + "px";
    live.style.top = box.top + window.scrollY + "px";
    live.style.width = box.width + "px";
    live.style.height = box.height + "px";
    const scale = box.width / 1280;
    root.style.setProperty('--story-preview-height', box.height / scale + 'px');
    root.style.transform = \`scale(\${scale})\`;
  }
`;
  html = html.slice(0, alignStart) + align + html.slice(alignEnd);
  const resizeStart = html.indexOf('  function onResize() {');
  const resizeEnd = html.indexOf('  function interruptNavigation()', resizeStart);
  if (resizeStart < 0 || resizeEnd < 0) throw new Error('无法定位章节的窗口变化处理。');
  const resize = `  function onResize() {
    const id = navigationTarget || active?.id || currentPage;
    viewportWidth = innerWidth; viewportHeight = innerHeight;
    const target = id === 'welcome' ? shell.querySelector('.story-landing') : id === 'story-end' ? shell.querySelector('.story-footer') : states.get(id)?.page;
    if (target) {
      const header = shell.querySelector('.story-header').getBoundingClientRect().height;
      navigationTarget = id; navigationStartedAt = performance.now();
      clearTimeout(navigationTimer);
      window.scrollTo({top: Math.max(0, target.getBoundingClientRect().top + window.scrollY - header), left: 0, behavior: 'instant'});
    }
    align(); onScroll();
  }
`;
  html = html.slice(0, resizeStart) + resize + html.slice(resizeEnd);
  const cssAnchor = '    .story-live #root { width: var(--story-base); height: 792px; transform-origin: 0 0; }';
  const cssAdaptive = '    .story-live #root { width: var(--story-base); height: var(--story-preview-height, 792px); transform-origin: 0 0; }';
  if (html.includes(cssAnchor)) html = html.replace(cssAnchor, cssAdaptive);
  else if (!html.includes(cssAdaptive)) throw new Error('缺少功能窗口的根尺寸。');
  const stages = 'height: 792px !important;';
  if (html.includes(stages)) html = html.replace(stages, 'height: var(--story-preview-height, 792px) !important;');
  const cleanUrl = '<script data-sjtu-clean-url>(()=>{const u=new URL(location.href);if(["release","check"].some(k=>u.searchParams.has(k))){u.searchParams.delete("release");u.searchParams.delete("check");history.replaceState(history.state,"",u.pathname+u.search+u.hash);}})();</script>';
  if (!html.includes('</head>')) throw new Error('缺少 HTML 头部。');
  return html.replace('</head>', cleanUrl + '</head>');
}
