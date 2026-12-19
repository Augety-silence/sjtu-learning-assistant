import fs from 'node:fs';
import path from 'node:path';

/** 保留原介绍页与演示载荷，仅接入独立市场入口。幂等。 */
export function enhanceSkillMarket(html) {
  let result = html;
  if (!result.includes('market-entry.css')) result = result.replace('</head>', '<link rel="stylesheet" href="market-entry.css?v=20261219-1"></head>');
  if (!result.includes('market-entry.js')) result = result.replace('</head>', '<script src="market-entry.js?v=20261219-2" defer></script></head>');
  if (!result.includes('class="skill-market-entry"')) {
    result = result.replace(/(<header class="story-header">[\s\S]*?)(<\/header>)/, '$1<a class="skill-market-entry" href="./skill-market/">Skill 市场<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6"/></svg></a>$2');
  }
  if (!result.includes('data-market-download-link')) result = result.replace('<div class="download-resources">', '<div class="download-resources"><a href="./skill-market/" data-market-download-link>探索 Skill 市场<span aria-hidden="true"> →</span></a>');
  if (!result.includes('class="skill-market-entry"')) throw new Error('找不到原介绍页头部，未改写首页');
  return result;
}

if (process.argv[1] && path.resolve(process.argv[1]) === import.meta.filename) {
  const homepage = path.resolve(import.meta.dirname, '../public/index.html');
  const original = fs.readFileSync(homepage, 'utf8');
  const next = enhanceSkillMarket(original);
  if (next !== original) fs.writeFileSync(homepage, next);
  console.log('Skill 市场入口已接入，原介绍页和演示载荷保留');
}
