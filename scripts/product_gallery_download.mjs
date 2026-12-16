/** 可序列化的首尾介绍页，链接来自官方 v2.1.4 发行附件。 */
export function getDownloadContent() {
  const repository = 'https://github.com/Augety-silence/sjtu-learning-assistant';
  const release = repository + '/releases/tag/v2.1.4';
  const asset = name => repository + '/releases/download/v2.1.4/SJTU-Learning-Assistant-2.1.4-' + name;
  const link = (href, text, className = '') => `<a class="${className}" href="${href}" target="_blank" rel="noopener noreferrer">${text}<span aria-hidden="true"> ↗</span></a>`;
  const channels = `<div class="download-channels" aria-label="下载渠道"><div class="download-heading"><span>下载桌面应用</span><span>v2.1.4</span></div><article class="download-platform"><div><h3>macOS</h3><p>Apple Silicon · DMG 安装包</p></div>${link(asset('macOS-arm64.dmg'), '下载 Mac 版', 'download-primary')}</article><article class="download-platform"><div><h3>Windows</h3><p>Windows 10 / 11 · x64</p></div>${link(asset('Windows-x64-Setup.exe'), '下载 Windows 版', 'download-primary')}</article><div class="download-alternatives">${link(asset('Windows-x64-portable.zip'), 'Windows 便携版')}${link(asset('macOS-arm64.zip'), 'Mac ZIP 版')}</div><p class="download-compatibility">Mac 版适用于 M 系列芯片，暂不提供 Intel 安装包。</p><div class="download-resources">${link(release, '全部下载与发行说明')}${link(repository + '/blob/v2.1.4/docs/user-guide/README.md', '安装与使用指南')}${link(repository, '开源项目')}</div></div>`;
  return {
    welcomeHtml: `<div class="download-layout"><div class="download-copy"><p class="download-eyebrow">上海交通大学学习助手</p><h1 id="welcome-title">把学习安排，<br>放在一起。</h1><p class="download-description">课程、资料、作业和消息，集中在你的桌面。需要时，再用 AI 继续阅读、整理和创作。</p><a class="download-explore" href="#overview">向下了解功能 <span aria-hidden="true">↓</span></a></div>${channels}</div><div class="download-bottom"><span>为交大学生的日常学习而做</span><span>13 项功能 · 向下探索</span></div>`,
    closingHtml: `<div class="download-layout"><div class="download-copy"><p class="download-eyebrow">开始你的学习流程</p><h2 id="download-title">下一次学习，<br>从这里开始。</h2><p class="download-description">选择适合电脑的版本。安装后连接课程与资料，按自己的节奏开始使用。</p><a class="download-explore" href="#welcome">返回首页 <span aria-hidden="true">↑</span></a></div>${channels}</div><div class="download-bottom"><span>网页功能展示使用演示数据</span><a href="#overview">重新浏览功能</a></div>`,
    style: `
      .story-landing, .story-footer.story-download { position:relative; display:flex; flex-direction:column; justify-content:center; min-height:calc(100svh - var(--story-header)); padding:52px 5vw; box-sizing:border-box; scroll-snap-align:start; text-align:left; color:var(--story-ink); background:#fff; }
      .story-landing { border-bottom:1px solid var(--story-line); }
      .download-layout { display:grid; grid-template-columns:minmax(0,1fr) minmax(360px,.9fr); align-items:center; gap:clamp(40px,7vw,120px); width:100%; max-width:1380px; margin:auto; }
      .download-eyebrow { margin:0 0 28px; color:var(--story-muted); font-size:14px; letter-spacing:.02em; }
      .download-copy h1, .download-copy h2 { margin:0 0 26px; font-size:clamp(38px,4.8vw,68px); font-weight:550; line-height:1.16; letter-spacing:-.04em; }
      .download-description { margin:0; max-width:430px; color:var(--story-muted); font-size:16px; line-height:1.85; }
      .download-explore { display:inline-flex; align-items:center; gap:22px; margin-top:36px; min-height:44px; font-size:15px; text-decoration:none; color:var(--story-ink); }
      .download-channels { min-width:0; width:100%; }
      .download-heading { display:flex; justify-content:space-between; gap:16px; color:var(--story-muted); font-size:13px; padding-bottom:20px; border-bottom:1px solid var(--story-line); }
      .download-heading span:last-child { font-family:Menlo,monospace; }
      .download-platform { display:flex; align-items:center; justify-content:space-between; gap:20px; padding:26px 0; border-bottom:1px solid var(--story-line); }
      .download-platform h3 { margin:0 0 8px; font-size:22px; font-weight:550; letter-spacing:-.02em; }
      .download-platform p { margin:0; color:var(--story-muted); font-size:13px; line-height:1.6; }
      .download-primary { display:inline-flex; flex-shrink:0; justify-content:center; align-items:center; gap:8px; min-height:46px; padding:0 18px; background:var(--story-ink); color:#fff; border-radius:6px; font-size:14px; text-decoration:none; }
      .download-alternatives, .download-resources { display:flex; flex-wrap:wrap; column-gap:24px; row-gap:8px; font-size:13px; }
      .download-alternatives { margin-top:20px; }
      .download-alternatives a, .download-resources a, .download-bottom a { color:var(--story-ink); text-underline-offset:4px; text-decoration-color:#aaa; line-height:1.9; }
      .download-compatibility { margin:16px 0 24px; font-size:12px; line-height:1.7; color:var(--story-muted); }
      .download-resources { padding-top:20px; border-top:1px solid var(--story-line); }
      .download-bottom { display:flex; justify-content:space-between; gap:20px; width:100%; max-width:1380px; margin:40px auto 0; font-size:12px; line-height:1.8; color:var(--story-muted); }
      .download-primary:hover { background:#373737; }
      @media(max-width:760px) { .story-landing, .story-footer.story-download { padding:32px 24px 24px; } .download-layout { grid-template-columns:minmax(0,1fr); gap:32px; } .download-eyebrow { margin-bottom:18px; } .download-copy h1, .download-copy h2 { font-size:38px; margin-bottom:18px; } .download-description { font-size:14px; line-height:1.7; } .download-explore { margin-top:16px; } .download-heading { padding-bottom:14px; } .download-platform { padding:18px 0; } .download-bottom { margin-top:28px; } }
      @media(max-width:420px) { .story-landing, .story-footer.story-download { padding:28px 18px 20px; } .download-platform { align-items:flex-start; flex-direction:column; gap:12px; } .download-primary { width:100%; box-sizing:border-box; } .download-copy h1, .download-copy h2 { font-size:34px; } .download-bottom { flex-direction:column; gap:6px; } }
      @media(max-height:660px) { .story-landing, .story-footer.story-download { padding-top:28px; padding-bottom:24px; } html.story-ready:has(.story-landing) { scroll-snap-type:y proximity; } }
    `
  };
}
