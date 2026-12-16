/** 单文件演示的展示样式；应用组件保留本机视觉与布局。 */
export function getScrollShowcaseStyle() {
  return `
    :root {
      --story-header: 72px;
      --story-paper: #fff;
      --story-ink: #171717;
      --story-muted: #6c6c6c;
      --story-line: #1717171a;
      --story-enter: cubic-bezier(.12,.23,.5,1);
    }
    html { scroll-padding-top: var(--story-header); }
    html.story-ready { scroll-snap-type: y mandatory; }
    body {
      margin: 0 !important;
      background: var(--story-paper) !important;
      color: var(--story-ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", sans-serif;
    }
    .story-shell { position: relative; }
    .story-header {
      position: sticky; top: 0; z-index: 20; height: var(--story-header);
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
      position: relative; height: calc(100svh - var(--story-header)); min-height: 480px; box-sizing: border-box;
      display: flex; align-items: center; padding: 40px 5vw;
      scroll-margin-top: 0; scroll-snap-align: start;
      border-bottom: 1px solid var(--story-line);
    }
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
    .story-demobox { width: 100%; max-width: min(900px, calc((100svh - var(--story-header) - 114px) * 1.616161)); min-width: 0; position: relative; justify-self: center; }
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
    .story-shell button {
      box-sizing:border-box; font:inherit; border:0; border-radius:6px;
      background:transparent; color:var(--story-ink); cursor:pointer; min-width:36px; min-height:36px;
    }
    .story-shell button:disabled { opacity:.3; cursor:default; }
    .story-shell :focus-visible { outline:2px solid #5c5c5c; outline-offset:3px; }
    .story-pagination { display:flex;align-items:center;gap:10px;margin-left:auto; }
    .story-position { min-width:56px;font:12px Menlo,monospace;white-space:nowrap;color:var(--story-muted); }
    .story-status { position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%); }
    .story-next { display: inline-flex; align-items: center; gap: 14px; margin-top: 30px; color: var(--story-ink); font-size: 14px; text-decoration: none; }
    .story-next svg { width: 17px; height: 17px; }
    .story-footer { scroll-margin-top: 0; scroll-snap-align: start; min-height:calc(100svh - var(--story-header)); display: flex; flex-direction:column; align-items:center; justify-content:center; padding: 72px 5vw; box-sizing: border-box; font-size: 14px; line-height: 1.6; color: var(--story-muted); text-align: center; }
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
      border-radius: 0 0 12px 12px; background: #fff; pointer-events: auto;
    }
    .story-live:not([hidden]) { animation: story-window-reveal 420ms var(--story-enter) both; }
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
    @media (hover: hover) and (pointer: fine) {
      .story-shell button:not(:disabled):hover { background: #17171709; }
      .story-nav a:not([aria-current]):hover { background: #17171708; color: var(--story-ink); }
      .story-end-action:hover { background: #373737; }
    }
    @media (max-width: 1200px) and (min-width: 761px) {
      .story-inner { grid-template-columns: minmax(220px, .8fr) minmax(0, 1.75fr); gap: 28px; }
      .story-copy h1, .story-copy h2 { font-size: 48px; }
    }
    @media (max-width: 760px) {
      :root { --story-header: 60px; }
      html.story-ready { scroll-snap-type: none; }
      .story-header { height: var(--story-header); padding: 0 24px; }
      .story-page { height:auto; min-height:calc(100svh - var(--story-header)); padding:16px 24px; scroll-margin-top:0; }
      .story-inner { grid-template-columns: minmax(0, 1fr); max-width: 760px; gap: 16px; }
      .story-kicker { font-size: 12px; margin-bottom: 12px; }
      .story-copy h1, .story-copy h2 { max-width: 650px; font-size: 30px; line-height: 1.1; margin: 0 0 12px; }
      .story-copy > p { max-width: 600px; font-size: 14px; line-height: 1.5; margin-bottom: 12px; }
      .story-demobox { max-width:760px; }
      .story-copy .story-next { margin-top:0; font-size: 14px; }
      .story-texture { width: 250px; height: 100px; opacity: .3; }
    }
    @media (max-width: 480px) {
      .story-header { padding: 0 18px; gap: 12px; }
      .story-brand { font-size: 14px; gap:6px; }
      .story-pagination { gap:0; }
      .story-position { min-width:48px;font-size:11px; }
      .story-menu > summary { gap:6px;font-size:12px;padding-left:4px; }
      .story-brand b { width: 26px; height: 26px; margin-right: 8px; }
      .story-page { padding: 16px 18px; }
      .story-copy h1, .story-copy h2 { letter-spacing: -.035em; }
      .story-windowbar { height: 30px; padding: 0 12px; }
      .story-footer { padding: 48px 18px; }
      .story-footer > p { font-size: 28px; }
    }
    @media (max-width: 360px) {
      .story-header { padding: 0 12px; gap: 6px; }
      .story-brand { flex-direction: column; align-items: flex-start; gap: 0; line-height: 1.25; }
      .story-menu > summary { gap: 4px; padding-left: 0; }
    }
    @media (max-height: 560px) { html.story-ready { scroll-snap-type:none; } .story-page { height:auto; min-height:calc(100svh - var(--story-header)); } .story-demobox { max-width:900px; } }
    @media (prefers-reduced-motion: reduce) {
      html { scroll-behavior: auto; }
      .story-inner, .story-letter, .story-live, .story-shell button, .story-nav a, .story-end-action { animation: none !important; transition: none !important; }
      .story-enhanced .story-page:not(.is-revealed) .story-inner,
      .story-enhanced .story-page:not(.is-revealed) .story-letter { opacity: 1; filter: none; }
      .story-texture { display: none; }
      .story-shell button:active, .story-end-action:active { transform: none; }
    }
    /* 体验室以内容和操作组织版面；纯白工作区按本机可用窗口原尺寸显示。 */
    :root {
      --lab-paper: #fff;
      --lab-surface: #fff;
      --lab-ink: #222;
      --lab-muted: #666;
      --lab-line: #dedede;
      --lab-soft: #f4f4f4;
      --lab-focus: #444;
      --lab-header: 68px;
      --lab-ease: cubic-bezier(.16,1,.3,1);
    }
    html:has(.lab-shell) { scroll-snap-type: none !important; scroll-padding-top: var(--lab-header); }
    body:has(.lab-shell) { background: var(--lab-paper) !important; }
    .lab-shell {
      min-height: 100svh; width: 100%; background: var(--lab-paper); color: var(--lab-ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", sans-serif;
      font-size: 14px; line-height: 1.55;
    }
    .lab-shell *, .lab-shell *::before, .lab-shell *::after { box-sizing: border-box; }
    .lab-shell[hidden], .lab-shell [hidden] { display: none !important; }
    .lab-shell[data-theme="dark"] {
      --lab-paper: #202020; --lab-surface: #282828; --lab-ink: #f0f0f0;
      --lab-muted: #b6b6b6; --lab-line: #454545; --lab-soft: #343434; --lab-focus: #d8d8d8;
      color-scheme: dark;
    }
    .lab-shell ::selection { background: var(--lab-ink); color: var(--lab-paper); }
    .lab-shell input, .lab-shell textarea { caret-color: var(--lab-ink); }
    .lab-shell a { color: inherit; text-underline-offset: 4px; text-decoration-thickness: 1px; }
    .lab-shell button, .lab-shell input, .lab-shell select { font: inherit; }
    .lab-shell button, .lab-button {
      min-height: 36px; border: 1px solid var(--lab-line); border-radius: 5px;
      background: var(--lab-surface); color: var(--lab-ink); padding: 7px 12px;
      cursor: pointer; line-height: 1.35;
      transition: background-color 150ms var(--lab-ease), border-color 150ms var(--lab-ease);
    }
    .lab-shell button:disabled { opacity: .5; cursor: default; }
    .lab-shell :focus-visible { outline: 2px solid var(--lab-focus); outline-offset: 3px; }
    .lab-shell .lab-primary, .lab-shell button[data-primary="true"] {
      border-color: var(--lab-ink); color: var(--lab-paper); background: var(--lab-ink);
    }
    .lab-shell button[aria-pressed="true"] { border-color: var(--lab-ink); background: var(--lab-soft); font-weight: 600; }
    .lab-header {
      position: sticky; top: 0; z-index: 30; min-height: var(--lab-header);
      display: flex; align-items: center; gap: 24px; padding: 12px 24px;
      background: var(--lab-paper); border-bottom: 1px solid var(--lab-line);
    }
    .lab-brand { display: inline-flex; align-items: center; gap: 11px; text-decoration: none; white-space: nowrap; }
    .lab-brand b { font-size: 18px; letter-spacing: -.025em; font-weight: 650; }
    .lab-brand span { padding-left: 11px; border-left: 1px solid var(--lab-line); font-size: 14px; font-weight: 500; }
    .lab-brand svg { width: 24px; height: 24px; flex: 0 0 24px; }
    .lab-mode-tabs { display: flex; align-items: center; gap: 4px; }
    .lab-mode-tabs button { background: transparent; border-color: transparent; padding: 7px 13px; color: var(--lab-muted); }
    .lab-mode-tabs button[aria-selected="true"], .lab-mode-tabs button[aria-pressed="true"] {
      color: var(--lab-ink); font-weight: 600; border-color: var(--lab-line); background: var(--lab-surface);
    }
    .lab-header-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-left: auto; }
    .lab-header-actions button { background: transparent; font-size: 12px; min-height: 34px; padding: 6px 10px; }
    .lab-header-actions .lab-primary { background: var(--lab-ink); }
    .lab-body { display: grid; grid-template-columns: 204px minmax(0,1fr); width: 100%; min-height: calc(100svh - var(--lab-header)); }
    .lab-sidebar { min-width: 0; border-right: 1px solid var(--lab-line); padding: 22px 16px 30px; background: var(--lab-paper); }
    .lab-sidebar h2 { font-size: 14px; font-weight: 600; margin: 0 0 14px; padding: 0 4px; }
    .lab-search { display: block; position: relative; margin-bottom: 20px; }
    .lab-search input, input.lab-search {
      display: block; width: 100%; min-height: 36px; padding: 8px 10px; border: 1px solid var(--lab-line);
      border-radius: 5px; background: var(--lab-surface); color: var(--lab-ink); font-size: 12px;
    }
    .lab-search input::placeholder, input.lab-search::placeholder { color: var(--lab-muted); opacity: 1; }
    .lab-search svg { width: 15px; height: 15px; position: absolute; left: 10px; top: 11px; pointer-events: none; }
    .lab-search:has(svg) input { padding-left: 31px; }
    .lab-nav-group { padding: 14px 0 12px; border-top: 1px solid var(--lab-line); }
    .lab-nav-group h3, .lab-nav-label { display: block; margin: 0 0 8px; padding: 0 6px; color: var(--lab-muted); font-size: 12px; font-weight: 500; }
    .lab-shell .lab-nav-item {
      width: 100%; display: flex; align-items: center; gap: 9px; text-align: left;
      padding: 9px 10px; border: 1px solid transparent; border-radius: 5px; background: transparent;
      text-decoration: none; margin: 2px 0; color: var(--lab-muted); font-size: 13px;
    }
    .lab-shell .lab-nav-item[aria-current], .lab-shell .lab-nav-item.is-active {
      color: var(--lab-ink); background: var(--lab-soft); border-color: var(--lab-line); font-weight: 600;
    }
    .lab-nav-item svg { width: 16px; height: 16px; flex: 0 0 16px; }
    .lab-nav-item small, .lab-nav-count { margin-left: auto; font-size: 11px; font-weight: 400; font-variant-numeric: tabular-nums; color: var(--lab-muted); }
    .lab-sidebar-note { margin: 22px 4px 0; color: var(--lab-muted); font-size: 12px; line-height: 1.75; }
    .lab-main { min-width: 0; width: 100%; padding: 20px 22px 24px; }
    .lab-intro { display: flex; align-items: flex-end; flex-wrap: wrap; gap: 10px 24px; margin: 0 0 18px; }
    .lab-intro h1, .lab-intro h2 { margin: 0; font-size: clamp(25px,2.6vw,34px); line-height: 1.24; letter-spacing: -.035em; font-weight: 550; text-wrap: balance; }
    .lab-intro p { margin: 7px 0 0; color: var(--lab-muted); line-height: 1.7; font-size: 13px; }
    .lab-intro>div { min-width: 0; flex: 1; }
    .lab-intro-actions { display: flex; gap: 8px; flex-wrap: wrap; flex: 0 0 auto !important; }
    .lab-toolbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
    .lab-toolbar-group { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; min-width: 0; }
    .lab-toolbar button { font-size: 12px; min-height: 33px; padding: 6px 10px; }
    .lab-toolbar label { color: var(--lab-muted); font-size: 12px; }
    .lab-toolbar select { min-width: 0; min-height: 33px; padding: 5px 28px 5px 9px; border: 1px solid var(--lab-line); border-radius: 5px; color: var(--lab-ink); background: var(--lab-surface); font-size: 12px; }
    .lab-stage {
      position: relative; width: 100%; height: var(--lab-stage-height,calc(100svh - var(--lab-header) - 212px));
      min-height: 280px; aspect-ratio: auto; overflow: hidden;
      background: #fff; border: 1px solid var(--lab-line); border-radius: 5px;
    }
    .lab-stage .story-preview { width: 100%; height: 100%; aspect-ratio: auto; border: 0; border-radius: 0; box-shadow: none; }
    .lab-stage .story-wait { color: #666; }
    .lab-stage .story-wait strong { color: #222; }
    .lab-stage-caption { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; margin-top: 10px; color: var(--lab-muted); font-size: 12px; line-height: 1.65; }
    .lab-stage-caption p { margin: 0; }
    .lab-stage-caption a { white-space: nowrap; }
    .lab-workspace { display: block; min-width: 0; width: 100%; }
    .lab-scene-list { display: grid; gap: 1px; margin: 0; padding: 0; list-style: none; }
    .lab-shell .lab-scene-item { display: block; width: 100%; padding: 12px 0; text-align: left; border: 0; border-bottom: 1px solid var(--lab-line); border-radius: 0; background: transparent; }
    .lab-shell .lab-scene-item:first-child { border-top: 1px solid var(--lab-line); }
    .lab-scene-item strong { display: block; color: var(--lab-ink); font-size: 13px; font-weight: 500; line-height: 1.55; }
    .lab-scene-item small { display: block; color: var(--lab-muted); font-size: 11px; line-height: 1.6; margin-top: 4px; }
    .lab-shell .lab-scene-item[aria-current], .lab-shell .lab-scene-item[aria-pressed="true"] { padding-left: 9px; padding-right: 9px; background: var(--lab-soft); font-weight: 600; }
    .lab-steps { margin: 0; padding: 0; list-style: none; }
    .lab-step { padding: 9px 0; font-size: 12px; line-height: 1.7; color: var(--lab-muted); border-bottom: 1px solid var(--lab-line); }
    .lab-step[data-state="current"], .lab-step[aria-current="step"] { color: var(--lab-ink); font-weight: 600; }
    .lab-step[data-state="complete"] { color: var(--lab-ink); }
    .lab-step button { width: 100%; text-align: left; border: 0; background: transparent; padding: 0; min-height: 28px; }
    .lab-status { font-size: 12px; color: var(--lab-muted); line-height: 1.6; font-variant-numeric: tabular-nums; }
    .lab-status[data-state="failed"] { color: var(--lab-ink); }
    .lab-help { display: grid; gap: 7px; margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--lab-line); }
    .lab-help p { margin: 0; font-size: 12px; color: var(--lab-muted); line-height: 1.75; }
    .lab-empty { padding: 24px 8px; font-size: 13px; line-height: 1.75; color: var(--lab-muted); }
    .lab-empty button { margin-top: 12px; }
    .lab-footer { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; padding: 16px 22px; border-top: 1px solid var(--lab-line); font-size: 11px; line-height: 1.8; color: var(--lab-muted); }
    .lab-footer p { margin: 0; }
    .lab-footer a { white-space: nowrap; }
    .lab-scroll, .lab-sidebar { scrollbar-width: thin; scrollbar-color: var(--lab-line) transparent; }
    .lab-shell[data-layout="focus"] .lab-sidebar { display: none; }
    .lab-shell[data-layout="focus"] .lab-body { grid-template-columns: minmax(0,1fr); }
    .lab-shell[data-layout="focus"] .lab-main { width: 100%; padding-inline: 18px; }
    .lab-shell[data-layout="focus"] .lab-stage { height: var(--lab-stage-height,calc(100svh - var(--lab-header) - 112px)); }
    .lab-shell[data-layout="focus"] .lab-intro { margin-bottom: 14px; }
    .lab-shell[data-layout="focus"] .lab-toolbar { margin-bottom: 12px; }
    .lab-shell[data-layout="focus"] .lab-stage-caption { margin-top: 10px; }
    .lab-sidebar-toggle { display: none; }
    .lab-shell .lab-live { position: absolute !important; inset: 0 !important; width: 100% !important; height: 100% !important; border-radius: 4px; box-shadow: none; }
    .lab-shell .lab-live #root,
    .lab-shell .lab-live .gallery,
    .lab-shell .lab-live .gallery-layout,
    .lab-shell .lab-live .gallery-workspace,
    .lab-shell .lab-live .gallery-stage,
    .lab-shell .lab-live .gallery-extent,
    .lab-shell .lab-live .gallery-viewport,
    .lab-shell .lab-live iframe.gallery-frame {
      width: 100% !important; height: 100% !important; min-height: 0 !important;
      transform: none !important; transform-origin: 0 0; max-width: none !important;
    }
    @media (hover:hover) and (pointer:fine) {
      .lab-shell button:not(:disabled):hover { background: var(--lab-soft); border-color: var(--lab-muted); }
      .lab-shell .lab-nav-item:not([aria-current]):hover { color: var(--lab-ink); border-color: transparent; }
      .lab-shell .lab-primary:not(:disabled):hover { background: var(--lab-muted); color: var(--lab-paper); border-color: var(--lab-muted); }
      .lab-shell .lab-scene-item:not(:disabled):hover { background: var(--lab-soft); border-color: var(--lab-line); }
    }
    @media (min-width:901px) {
      .lab-sidebar { position: sticky; top: var(--lab-header); height: calc(100svh - var(--lab-header)); overflow-y: auto; }
    }
    @media (max-width:1300px) {
      .lab-body { grid-template-columns: 184px minmax(0,1fr); }
      .lab-main { padding: 20px 18px 24px; }
      .lab-header { gap: 18px; padding-inline: 18px; }
    }
    @media (max-width:1100px) {
      .lab-header { flex-wrap: wrap; gap: 8px 20px; }
      .lab-header-actions { gap: 6px; }
    }
    @media (max-width:900px) {
      :root { --lab-header: 62px; }
      .lab-header { padding: 10px 16px; }
      .lab-brand b { font-size: 16px; }
      .lab-brand span { font-size: 13px; }
      .lab-header-actions { margin-left: auto; }
      .lab-body { display: block; }
      .lab-sidebar { display: none; border-right: 0; border-bottom: 1px solid var(--lab-line); padding: 18px 16px; }
      .lab-shell[data-sidebar="open"] .lab-sidebar { display: block; }
      .lab-shell[data-layout="focus"][data-sidebar="open"] .lab-sidebar { display: block; }
      .lab-sidebar-toggle { display: inline-flex; }
      .lab-sidebar .lab-nav-group { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 2px 6px; }
      .lab-nav-group h3, .lab-nav-label { grid-column: 1 / -1; }
      .lab-sidebar .lab-search { margin-bottom: 12px; }
      .lab-sidebar-note { margin-top: 12px; }
      .lab-main { padding: 20px 16px; }
      .lab-intro h1, .lab-intro h2 { font-size: 28px; }
      .lab-mode-tabs { order: 3; width: 100%; }
      .lab-mode-tabs button { min-height: 32px; padding: 6px 12px; }
      .lab-shell[data-layout="focus"] .lab-main { padding: 16px; }
      .lab-footer { padding: 16px; }
    }
    @media (max-width:600px) {
      .lab-header { gap: 10px; }
      .lab-brand { gap: 7px; }
      .lab-brand span { padding-left: 7px; }
      .lab-header-actions button { min-height: 32px; font-size: 11px; padding: 5px 7px; }
      .lab-main { padding: 18px 12px; }
      .lab-shell[data-layout="focus"] .lab-main { padding-inline: 12px; }
      .lab-intro { display: block; margin-bottom: 16px; }
      .lab-intro h1, .lab-intro h2 { font-size: 25px; }
      .lab-intro p { font-size: 12px; line-height: 1.7; }
      .lab-intro-actions { margin-top: 12px; }
      .lab-toolbar { gap: 9px; align-items: flex-start; }
      .lab-toolbar-group { gap: 5px; }
      .lab-toolbar select { width: 100%; }
      .lab-sidebar .lab-nav-group { grid-template-columns: repeat(2,minmax(0,1fr)); }
      .lab-stage { border-radius: 4px; min-width: 0; }
      .lab-stage-caption { flex-direction: column; gap: 5px; font-size: 11px; }
      .lab-footer { padding: 14px 12px; flex-direction: column; gap: 8px; }
    }
    @media (prefers-reduced-motion:reduce) {
      .lab-shell *, .lab-shell *::before, .lab-shell *::after { animation: none !important; transition: none !important; scroll-behavior: auto !important; }
    }
  `;
}
