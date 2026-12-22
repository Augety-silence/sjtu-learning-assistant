/* 将墨流宿主铺到视口边缘，保留内容栏的原始对齐与文字避让。 */
(() => {
  'use strict';
  const shell = document.querySelector('.page-shell');
  if (!shell) return;
  let previous = -1;
  const sync = () => {
    const box = shell.getBoundingClientRect();
    const padding = parseFloat(getComputedStyle(shell).paddingLeft) || 0;
    const edge = Math.max(0, box.left + padding);
    if (Math.abs(edge - previous) < 0.01) return;
    previous = edge;
    shell.style.setProperty('--market-edge', `${edge}px`);
    // 内容宽度不变时，仍通知共享画布重新测量扩展后的边界。
    window.dispatchEvent(new Event('resize'));
  };
  sync();
  window.addEventListener('resize', sync, { passive: true });
  if (window.ResizeObserver) {
    const observer = new ResizeObserver(sync);
    observer.observe(shell);
    observer.observe(document.documentElement);
  }
})();
