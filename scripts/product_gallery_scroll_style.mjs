/** 单文件演示的展示样式；应用组件保留本机视觉与布局。 */
export function getScrollShowcaseStyle() {
  return `
    :root {
      --story-paper: #fff;
      --story-ink: #171717;
      --story-muted: #6c6c6c;
      --story-line: #1717171a;
      --story-enter: cubic-bezier(.12,.23,.5,1);
    }
    html { scroll-padding-top: 78px; }
    body {
      margin: 0 !important;
      background: var(--story-paper) !important;
      color: var(--story-ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", sans-serif;
    }
    .story-shell { position: relative; }
    .story-header {
      position: sticky; top: 0; z-index: 20; height: 72px;
      display: flex; align-items: center; justify-content: space-between;
      gap: 24px; padding: 0 5vw; box-sizing: border-box;
      background: var(--story-paper); border-bottom: 1px solid var(--story-line);
    }
    .story-brand { display: flex; align-items: center; gap: 12px; flex-shrink: 0; color: var(--story-ink); text-decoration: none; font-size: 16px; font-weight: 600; letter-spacing: -.3px; }
    .story-brand span { font-size: 14px; font-weight: 500; }
    .story-brand b {
      display: inline-grid; place-items: center; width: 30px; height: 30px;
      margin-right: 10px; color: var(--story-paper); background: var(--story-ink);
      border-radius: 50%; font-size: 12px; font-weight: 500;
    }
    .story-menu { position: relative; flex-shrink: 0; }
    .story-menu > summary {
      display: flex; align-items: center; gap: 14px; list-style: none; cursor: pointer;
      padding: 12px 0 12px 14px; font-size: 14px; user-select: none;
    }
    .story-menu > summary::-webkit-details-marker { display: none; }
    .story-menu > summary::after { content: "+"; font-family: Menlo, monospace; font-size: 20px; line-height: 1; }
    .story-menu[open] > summary::after { content: "−"; }
    .story-nav {
      position: absolute; right: 0; top: calc(100% + 8px); z-index: 21;
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
      width: min(370px, calc(100vw - 36px)); max-height: calc(100svh - 100px);
      gap: 2px; padding: 12px; box-sizing: border-box; overflow-y: auto;
      border: 1px solid var(--story-line); border-radius: 14px;
      background: var(--story-paper); box-shadow: 0 18px 45px #17171712;
    }
    .story-nav a {
      display: block; padding: 12px; border-radius: 8px;
      color: var(--story-muted); font-size: 14px; line-height: 1.5;
      text-decoration: none; overflow-wrap: anywhere;
      transition: background-color 160ms ease-out, color 160ms ease-out;
    }
    .story-nav a[aria-current] { color: var(--story-paper); background: var(--story-ink); }
    .story-page {
      position: relative; min-height: calc(100svh - 72px); box-sizing: border-box;
      display: flex; align-items: center; padding: 56px 5vw;
      scroll-margin-top: 72px;
      border-bottom: 1px solid var(--story-line);
    }
    .story-page[data-module="overview"], .story-page[data-module="assistant"] { isolation: isolate; }
    .story-texture {
      position: absolute; inset: auto auto 12px 4vw; width: min(360px, 38vw);
      height: 150px; z-index: -1; opacity: .42; pointer-events: none; filter: grayscale(1);
    }
    .story-inner {
      display: grid; grid-template-columns: minmax(230px, .82fr) minmax(0, 1.86fr);
      align-items: center; gap: clamp(32px, 4vw, 68px);
      width: 100%; max-width: 1480px; margin: auto; min-width: 0;
      transition: opacity 500ms var(--story-enter);
    }
    .story-enhanced .story-page:not(.is-revealed) .story-inner { opacity: 0; }
    .story-copy { min-width: 0; }
    .story-kicker {
      display: flex; align-items: center; flex-wrap: wrap; gap: 14px;
      font-size: 14px; line-height: 1.5; color: var(--story-muted);
    }
    .story-kicker span { font-family: "SFMono-Regular", Menlo, monospace; font-variant-numeric: tabular-nums; }
    .story-kicker b { color: var(--story-ink); font-weight: 500; }
    .story-copy h1, .story-copy h2 {
      margin: 24px 0; max-width: 460px; font-size: 58px; font-weight: 500;
      line-height: 1.14; letter-spacing: -.045em; overflow-wrap: anywhere;
    }
    .story-letter { display: inline-block; }
    .story-enhanced .story-page:not(.is-revealed) .story-letter { opacity: 0; filter: blur(6px); }
    .story-page.is-revealed .story-letter {
      animation: story-letter-reveal 650ms var(--story-enter) both;
      animation-delay: calc(var(--story-letter-index, var(--i, 0)) * 22ms);
    }
    @keyframes story-letter-reveal { from { opacity: 0; filter: blur(6px); } to { opacity: 1; filter: blur(0); } }
    .story-copy > p { max-width: 360px; margin: 0; color: var(--story-muted); font-size: 16px; line-height: 1.85; }
    .story-local, .story-tags, .story-footnote { display: none; }
    .story-demobox { width: 100%; max-width: 900px; min-width: 0; position: relative; justify-self: end; }
    .story-windowbar {
      height: 34px; display: flex; align-items: center; gap: 6px;
      padding: 0 14px; box-sizing: border-box; background: #fff;
      border: 1px solid var(--story-line); border-bottom: 0; border-radius: 14px 14px 0 0;
    }
    .story-windowbar i { width: 6px; height: 6px; border-radius: 50%; background: #d3d3d3; }
    .story-windowbar span { margin: auto; padding-right: 30px; font-size: 13px; color: var(--story-muted); }
    .story-windowbar em { display: none; }
    .story-preview {
      position: relative; width: 100%; aspect-ratio: 1280 / 792;
      overflow: hidden; box-sizing: border-box; background: #fff;
      border: 1px solid var(--story-line); border-radius: 0 0 13px 13px;
      box-shadow: 0 20px 55px #1717170b;
    }
    .story-wait {
      position: absolute; inset: 0; display: flex; flex-direction: column;
      align-items: center; justify-content: center; gap: 12px;
      padding: 24px; box-sizing: border-box; text-align: center; background: #fff;
      color: var(--story-muted);
    }
    .story-wait strong { font-size: 18px; color: var(--story-ink); font-weight: 500; }
    .story-wait span { max-width: 380px; font-size: 14px; line-height: 1.7; }
    .story-page.is-current .story-wait { visibility: hidden; }
    .story-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 16px; }
    .story-shell button, .story-shell select, .story-close {
      box-sizing: border-box; font: inherit; font-size: 14px; line-height: 1.35;
      min-height: 40px; padding: 9px 12px; border: 1px solid var(--story-line);
      border-radius: 8px; background: transparent; color: var(--story-ink);
      cursor: pointer; touch-action: manipulation;
      transition: background-color 160ms ease-out, color 160ms ease-out, transform 120ms ease-out;
    }
    .story-shell button.primary { background: var(--story-ink); color: #fff; border-color: var(--story-ink); }
    .story-shell button:active, .story-close:active { transform: scale(.98); }
    .story-shell button:disabled { opacity: .45; cursor: default; }
    .story-shell select { flex: 0 1 190px; width: 190px; max-width: 100%; min-width: 0; padding-right: 24px; }
    .story-shell :focus-visible, .story-close:focus-visible { outline: 2px solid #5c5c5c; outline-offset: 3px; }
    .story-status { flex: 1 1 140px; min-width: 0; font-size: 14px; line-height: 1.6; color: var(--story-muted); overflow-wrap: anywhere; }
    .story-status[data-state="failed"] { color: #343434; }
    .story-flow { position: relative; flex-shrink: 0; }
    .story-flow > summary {
      display: flex; align-items: center; gap: 10px; width: fit-content; min-height: 40px;
      padding: 9px 12px; box-sizing: border-box; border: 1px solid var(--story-line);
      border-radius: 8px; list-style: none; cursor: pointer; user-select: none;
      font-size: 14px; line-height: 1.35; color: var(--story-ink); background: transparent;
      transition: background-color 160ms ease-out;
    }
    .story-flow > summary::-webkit-details-marker { display: none; }
    .story-flow > summary::after { content: "+"; font-family: Menlo, monospace; }
    .story-flow[open] > summary::after { content: "−"; }
    .story-flow-content {
      position: absolute; right: 0; top: calc(100% + 10px); z-index: 26;
      width: min(380px, calc(100vw - 36px)); max-height: min(330px, 60svh);
      overflow-y: auto; overscroll-behavior: contain; padding: 16px; box-sizing: border-box;
      border: 1px solid var(--story-line); border-radius: 12px;
      background: var(--story-paper); box-shadow: 0 15px 40px #17171716;
    }
    .story-flow:not([open]) > .story-flow-content { display: none; }
    .story-flow-content select { width: 100%; max-width: 100%; margin: 0; flex: none; background: #fff; }
    .story-flow-content .story-records { margin-top: 12px; }
    .story-flow-content .story-records ol { margin-top: 8px; padding-top: 8px; padding-bottom: 8px; }
    .story-progress { height: 2px; margin-top: 14px; border-radius: 2px; background: var(--story-line); overflow: hidden; }
    .story-progress > i { display: block; height: 100%; width: 0; background: var(--story-ink); transform-origin: left; transition: transform 160ms ease-out; }
    .story-records { margin-top: 12px; color: var(--story-muted); font-size: 14px; }
    .story-records > summary { cursor: pointer; width: fit-content; padding: 4px 0; }
    .story-records ol { max-height: 220px; overflow-y: auto; margin: 12px 0 0; padding: 12px 20px 12px 32px; line-height: 1.8; background: #ffffff80; border-radius: 8px; }
    .story-records li[data-state="failed"] { color: #343434; }
    .story-records p { margin: 4px 0; max-height: 110px; overflow-y: auto; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
    .story-next { display: inline-flex; align-items: center; gap: 14px; margin-top: 30px; color: var(--story-ink); font-size: 14px; text-decoration: none; }
    .story-next svg { width: 17px; height: 17px; }
    .story-footer { scroll-margin-top: 72px; display: grid; justify-items: center; padding: 72px 5vw; box-sizing: border-box; font-size: 14px; line-height: 1.6; color: var(--story-muted); text-align: center; }
    .story-footer > p { max-width: 650px; margin: 0; font-size: 32px; font-weight: 500; line-height: 1.35; letter-spacing: -.035em; color: var(--story-ink); overflow-wrap: anywhere; }
    .story-end-action {
      display: inline-flex; align-items: center; justify-content: center;
      min-height: 48px; max-width: 100%; padding: 13px 24px; margin-top: 24px;
      box-sizing: border-box; border: 1px solid var(--story-ink); border-radius: 9px;
      background: var(--story-ink); color: #fff; font-size: 16px; line-height: 1.35;
      text-decoration: none; text-align: center; overflow-wrap: anywhere;
      cursor: pointer; touch-action: manipulation;
      transition: background-color 160ms ease-out, transform 120ms ease-out;
    }
    .story-end-action:active { transform: scale(.98); }
    .story-footer > small { display: block; max-width: 100%; margin-top: 20px; font-size: 14px; line-height: 1.7; overflow-wrap: anywhere; }
    .story-live {
      --story-base: 1280px; position: absolute; z-index: 3; overflow: hidden;
      border-radius: 0 0 12px 12px; background: #fff; pointer-events: none;
    }
    .story-live:not([hidden]):not(.is-expanded) { animation: story-window-reveal 420ms var(--story-enter) both; }
    @keyframes story-window-reveal { from { opacity: .001; } to { opacity: 1; } }
    .story-live[data-manual="true"] { pointer-events: auto; }
    .story-live[hidden] { display: none; }
    .story-live #root { width: var(--story-base); height: 792px; transform-origin: 0 0; }
    .story-live .gallery { padding: 0 !important; margin: 0 !important; width: var(--story-base); max-width: none !important; background: #fff; }
    .story-live .gallery-layout { display: block !important; padding: 0 !important; margin: 0 !important; }
    .story-live .gallery-workspace { padding: 0 !important; margin: 0 !important; border: 0 !important; border-radius: 0 !important; }
    .story-live .gallery-stage, .story-live .gallery-extent, .story-live .gallery-viewport, .story-live iframe.gallery-frame { height: 792px !important; }
    .story-live .gallery-stage { min-height: 0 !important; margin: 0 !important; border: 0 !important; border-radius: 0 !important; overflow: hidden !important; }
    .story-live .gallery-header, .story-live .gallery-local, .story-live .gallery-local-empty,
    .story-live .gallery-originals, .story-live .gallery-directory, .story-live .gallery-toolbar,
    .story-live .gallery-playback, .story-live .gallery-steps, .story-live .gallery-source { display: none !important; }
    .story-live.is-expanded {
      position: fixed !important; inset: 72px 20px 24px !important;
      width: auto !important; height: auto !important; z-index: 32; overflow: auto;
      pointer-events: auto; border: 1px solid #17171733; border-radius: 12px;
      box-shadow: 0 0 0 100vmax #17171780;
    }
    .story-live.is-expanded #root, .story-live.is-expanded .gallery-stage,
    .story-live.is-expanded .gallery-extent, .story-live.is-expanded .gallery-viewport,
    .story-live.is-expanded iframe.gallery-frame { height: var(--story-height, 792px) !important; }
    .story-close { position: fixed; right: 20px; top: 16px; z-index: 35; background: var(--story-paper); }
    .story-close[hidden] { display: none; }
    .story-open { overflow: hidden; }
    @media (hover: hover) and (pointer: fine) {
      .story-shell button:not(:disabled):hover, .story-close:hover { background: #17171709; }
      .story-shell button.primary:hover { background: #373737; }
      .story-nav a:not([aria-current]):hover { background: #17171708; color: var(--story-ink); }
      .story-flow > summary:hover { background: #17171709; }
      .story-end-action:hover { background: #373737; }
    }
    @media (max-width: 1200px) and (min-width: 901px) {
      .story-inner { grid-template-columns: minmax(220px, .8fr) minmax(0, 1.75fr); gap: 28px; }
      .story-copy h1, .story-copy h2 { font-size: 48px; }
    }
    @media (max-width: 900px) {
      html { scroll-padding-top: 66px; }
      .story-header { height: 60px; padding: 0 24px; }
      .story-page { min-height: calc(100svh - 60px); padding: 36px 24px; scroll-margin-top: 60px; }
      .story-inner { grid-template-columns: minmax(0, 1fr); max-width: 760px; gap: 28px; }
      .story-copy h1, .story-copy h2 { max-width: 650px; font-size: 42px; margin: 16px 0; }
      .story-copy > p { max-width: 600px; font-size: 16px; }
      .story-demobox { max-width: none; }
      .story-copy .story-next { display: none; }
      .story-texture { width: 250px; height: 100px; opacity: .3; }
    }
    @media (max-width: 480px) {
      .story-header { padding: 0 18px; gap: 12px; }
      .story-brand { font-size: 14px; }
      .story-brand b { width: 26px; height: 26px; margin-right: 8px; }
      .story-page { padding: 30px 18px 36px; }
      .story-inner { gap: 24px; }
      .story-copy h1, .story-copy h2 { font-size: 32px; line-height: 1.2; letter-spacing: -.035em; }
      .story-copy > p { font-size: 15px; line-height: 1.8; }
      .story-windowbar { height: 30px; padding: 0 12px; }
      .story-controls { gap: 7px; margin-top: 12px; }
      .story-shell button, .story-shell select { padding: 9px 10px; font-size: 14px; }
      .story-shell select { width: 100%; flex: 1 1 160px; }
      .story-status { flex-basis: 100%; }
      .story-flow { flex-basis: 100%; }
      .story-flow-content { width: 100%; max-width: 100%; }
      .story-live.is-expanded { inset: 60px 8px 16px !important; }
      .story-close { right: 10px; top: 10px; }
      .story-footer { padding: 48px 18px; }
      .story-footer > p { font-size: 28px; }
    }
    @media (prefers-reduced-motion: reduce) {
      html { scroll-behavior: auto; }
      .story-inner, .story-progress > i, .story-letter, .story-live, .story-shell button,
      .story-shell select, .story-nav a, .story-close, .story-flow > summary, .story-end-action { animation: none !important; transition: none !important; }
      .story-enhanced .story-page:not(.is-revealed) .story-inner,
      .story-enhanced .story-page:not(.is-revealed) .story-letter { opacity: 1; filter: none; }
      .story-texture { display: none; }
      .story-shell button:active, .story-close:active, .story-end-action:active { transform: none; }
    }
  `;
}
