/** 发布介绍与粒子增强，保留原组件库及旧链接。 */
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { gzipSync } from 'node:zlib';
import { splitFontResources } from './split-font-resources.mjs';
import { optimizeStoryResources } from './optimize-story-resources.mjs';
import { enhanceSkillMarket, enhanceSiteNavigation } from './enhance-skill-market.mjs';
import { enhanceLearningScenes } from './enhance-learning-scenes.mjs';

const repo = path.resolve(import.meta.dirname, '../..');
const dist = path.join(repo, 'dashboard-web/storybook-static');
const publicDir = path.join(repo, 'website/public');
const homepage = path.join(publicDir, 'index.html');
const fonts = splitFontResources(publicDir);
const optimized = optimizeStoryResources(publicDir);
const resourceBytes = fs.readFileSync(path.join(publicDir, 'story-resources.json'));
const compressedResources = gzipSync(resourceBytes, { level: 9 });
fs.writeFileSync(path.join(publicDir, 'story-resources.json.gz'), compressedResources);
const loadingHtml = enhanceLearningScenes(fs.readFileSync(homepage, 'utf8'), publicDir)
  .replace(/ data-resources-(?:gzip-)?bytes="[^"]*"/g, '')
  .replace(/data-resources-sha="[^"]*"/, '$& data-resources-bytes="' + resourceBytes.length + '" data-resources-gzip-bytes="' + compressedResources.length + '"');
fs.writeFileSync(homepage, loadingHtml);
const html = enhanceSkillMarket(loadingHtml);
const release = html.match(/data-site-release="([^"]+)"/)?.[1];
const assets = ['particles.js', 'motion.js', 'motion.css', 'survey-data.js', 'survey-preview.js', 'survey-preview.css', 'survey-story.js', 'survey-story.css', 'product-theme.css', 'flow.js', 'flow.css', 'identity.js', 'identity.css', 'explore.js', 'explore.css', 'chapter-motion.js', 'chapter-motion.css', 'responsive.css', 'boot.js', 'story-runtime.js', 'story-resources.json', ...new Set([...fonts.files, ...optimized.files])];
if (release !== '20261217-12' || !html.includes('data-sjtu-progressive') || !fs.readFileSync(path.join(publicDir, 'story-runtime.js'), 'utf8').includes('sjtu-survey-animation-adapter')) throw new Error('缺少当前 AI 网页动画与渐进首页');
if (!fs.existsSync(path.join(dist, 'iframe.html'))) throw new Error('原组件展示未构建');
const assetHashes = {};
assets.push('market-entry.css', 'market-entry.js', 'story-resources.json.gz', 'learning-scenes.css', 'learning-scenes.js');
for (const filename of assets) {
  const bytes = fs.readFileSync(path.join(publicDir, filename));
  assetHashes[filename] = createHash('sha256').update(bytes).digest('hex');
}
const currentIndex = fs.readFileSync(path.join(dist, 'index.html'), 'utf8');
if (!currentIndex.includes('data-sjtu-progressive')) fs.copyFileSync(path.join(dist, 'index.html'), path.join(dist, 'components.html'));
else if (!fs.existsSync(path.join(dist, 'components.html'))) throw new Error('缺少原组件库首页');
const preview = path.join(dist, 'iframe.html');
const redirect = '<script>if(new URLSearchParams(location.search).get("id")==="产品展示-产品与组件--showcase")location.replace("./index.html");</script>';
const previewHtml = fs.readFileSync(preview, 'utf8');
if (!previewHtml.includes(redirect)) fs.writeFileSync(preview, previewHtml.replace('<head>', '<head>' + redirect));
fs.writeFileSync(path.join(dist, 'components.html'), enhanceSiteNavigation(fs.readFileSync(path.join(dist, 'components.html'), 'utf8')));
fs.writeFileSync(preview, enhanceSiteNavigation(fs.readFileSync(preview, 'utf8')));
fs.writeFileSync(path.join(dist, 'index.html'), html);
fs.writeFileSync(path.join(dist, 'brief.html'), html);
for (const filename of assets) {
  fs.mkdirSync(path.dirname(path.join(dist, filename)), { recursive: true });
  fs.copyFileSync(path.join(publicDir, filename), path.join(dist, filename));
}
fs.cpSync(path.join(publicDir, 'skill-market'), path.join(dist, 'skill-market'), { recursive: true, filter: (file) => {
  const relative = path.relative(path.join(publicDir, 'skill-market'), file).split(path.sep).join('/');
  return relative !== 'downloads' && relative !== 'assets' && !['agentbuddy.css','agentbuddy.js'].includes(relative);
}});
const slidesDir = path.join(publicDir, 'slides');
if (fs.existsSync(slidesDir)) {
  fs.cpSync(slidesDir, path.join(dist, 'slides'), { recursive: true });
}
for (const filename of ['local-file-preview.js','local-file-preview.css','recording-demo.js','recording-demo.css','recording-flow.mp4','recording-poster.webp','brand-mark.svg','product-brand.css']) fs.rmSync(path.join(dist, filename), { force: true });
fs.writeFileSync(path.join(dist, 'site-version.json'), JSON.stringify({ release, sha256: createHash('sha256').update(html).digest('hex'), pages: 14, modules: 12, source: '公开演示与实际问卷流程还原', effects: assetHashes, routes: ['./', 'brief.html', 'components.html', 'iframe.html', 'skill-market/'] }));
console.log('14页介绍、粒子互动、组件库与旧入口均已准备');
