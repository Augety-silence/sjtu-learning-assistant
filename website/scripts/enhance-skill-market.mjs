import fs from 'node:fs';
import path from 'node:path';

export function enhanceSiteNavigation(html) {
  let result = html;
  if (!result.includes('market-entry.css')) result = result.replace('</head>', '<link rel="stylesheet" href="market-entry.css?v=20261219-nav-1"></head>');
  if (!result.includes('market-entry.js')) result = result.replace('</head>', '<script src="market-entry.js?v=20261219-nav-1" defer></script></head>');
  return result.replace(/market-entry\.(css|js)\?v=[^"']+/g, 'market-entry.$1?v=20261219-nav-1');
}

/** 静态首页与演示共用三项导航，保留原章节菜单与下载内容。幂等。 */
export function enhanceSkillMarket(html) {
  let result = enhanceSiteNavigation(html);
  result = result.replace(/<a class="skill-market-entry"[\s\S]*?<\/a>/, '');
  if (!result.includes('class="sjtu-site-nav"')) {
    const nav = '<nav class="sjtu-site-nav" aria-label="网站导航"><a href="./" aria-current="page">产品介绍</a><a href="./skill-market/">Skill 市场</a><a href="https://github.com/Augety-silence/sjtu-learning-assistant/blob/v2.1.5/docs/user-guide/README.md" target="_blank" rel="noopener noreferrer">使用指南 ↗</a></nav>';
    result = result.replace(/(<header class="story-header">[\s\S]*?)(<\/header>)/, '$1' + nav + '$2');
  }
  if (!result.includes('data-market-download-link')) result = result.replace('<div class="download-resources">', '<div class="download-resources"><a href="./skill-market/" data-market-download-link>探索 Skill 市场<span aria-hidden="true"> →</span></a>');
  if (!result.includes('class="sjtu-site-nav"')) throw new Error('找不到原介绍页头部，未改写首页');
  return result;
}

if (process.argv[1] && path.resolve(process.argv[1]) === import.meta.filename) {
  const homepage = path.resolve(import.meta.dirname, '../public/index.html');
  const original = fs.readFileSync(homepage, 'utf8');
  const next = enhanceSkillMarket(original);
  if (next !== original) fs.writeFileSync(homepage, next);
  console.log('介绍页统一导航已接入');
}
