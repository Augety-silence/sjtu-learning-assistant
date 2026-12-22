import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { enhanceSkillMarket } from './enhance-skill-market.mjs';
const root = path.resolve(import.meta.dirname, '../..');
const publicDir = path.join(root, 'website/public');
const market = path.join(publicDir, 'skill-market');
const read = (name) => JSON.parse(fs.readFileSync(path.join(market, 'data', name), 'utf8'));
const catalogue = read('catalogue.json'), curated = read('curated.json'), manifest = read('manifest.json');
const hash = (bytes) => createHash('sha256').update(bytes).digest('hex');
assert.equal(catalogue.length, manifest.total);
assert.equal(curated.length, manifest.curated);
assert.ok(manifest.total > 0);
assert.equal(manifest.total, Object.values(manifest.types).reduce((sum, count) => sum + count, 0));
assert.ok(manifest.curated > 0 && manifest.curated <= manifest.total);
assert.equal(manifest.schemaVersion, 4);
assert.ok(curated.every((row) => catalogue.some((item) => item.id === row.id)));
assert.ok(catalogue.every((row) => ['Skill','MCP'].includes(row.type) && ['GitHub','第三方分享'].includes(row.source)));
for (const item of catalogue.filter((row) => row.type === 'Skill' && row.source === 'GitHub')) {
  const source = item.repositoryVerification;
  assert.equal(source?.status, 'accessible');
  assert.ok(['skill-source','related-project'].includes(source.kind));
  assert.equal(new URL(source.repository).hostname, 'github.com');
  if (source.kind === 'skill-source') {
    assert.equal(new URL(source.skillUrl).hostname, 'github.com');
    assert.ok(source.upstreamEntrySha256 && source.contentSimilarity > 0);
  }
}
assert.equal(new Set(catalogue.map((item) => item.id)).size, catalogue.length);
assert.equal(catalogue.filter((item) => item.download).length, catalogue.length);
assert.equal(curated.filter((item) => item.download).length, curated.length);
assert.equal(manifest.downloads.length, catalogue.length);
assert.equal(catalogue.filter((item) => item.type === 'Skill').length, manifest.downloadableSkills);
assert.equal(catalogue.filter((item) => item.type === 'MCP').length, manifest.types.MCP);
assert.equal(manifest.downloadableMCPs, manifest.types.MCP);
assert.equal(manifest.downloadableSkills, manifest.types.Skill);
for (const item of catalogue.filter((row) => row.type === 'MCP')) {
  assert.ok(['stdio','sse','streamable-http'].includes(item.connection.transport));
  assert.ok(['oauth','api-key','none','local'].includes(item.auth.method));
  assert.ok(item.documentation.startsWith('https://') && item.verification.evidenceUrls.length);
}
const downloadEntries = new Map(manifest.downloads.map((item) => [item.filename,item]));
const cache = process.env.SKILL_DOWNLOADS_CACHE;
for (const item of catalogue.filter((row) => row.download)) {
  const download = new URL(item.download);
  assert.equal(download.hostname, 'github.com');
  assert.ok(download.pathname.startsWith('/Augety-silence/sjtu-learning-assistant/releases/download/'));
  const filename = decodeURIComponent(path.basename(download.pathname));
  const entry = downloadEntries.get(filename);
  assert.ok(entry, '下载必须在 manifest 登记');
  const bytes = fs.readFileSync(cache ? path.join(cache,entry.tag,filename) : path.join(market,'downloads',filename));
  assert.equal(bytes.length, entry.bytes);
  assert.equal(hash(bytes), entry.sha256);
  assert.equal(hash(bytes), item.downloadInfo.sha256);
  const candidate = curated.find((row) => row.id === item.id);
  if (candidate) assert.equal(candidate.downloadInfo.sha256, entry.sha256);
}
for (const item of manifest.excludedResources || []) assert.ok(!catalogue.some((row) => row.id === item.id), '已剔除资源不可继续提供下载');
for (const item of manifest.excludedResources || []) assert.ok(!manifest.downloads.some((row) => row.id === item.id), '已剔除资源不可继续登记下载');
for (const type of ['Skill', 'MCP']) assert.ok(marketHtmlCount(type) === manifest.types[type], '页面类型数量必须与目录一致');
function marketHtmlCount(type) { const html = fs.readFileSync(path.join(market, 'index.html'), 'utf8'); const label = html.split('data-resource-type="' + type + '"')[1]?.split('</button>')[0]; return Number(label?.match(/<span>([\d,]+)<\/span>/)?.[1].replaceAll(',', '')); }

assert.ok(!catalogue.some((row) => row.name === 'deep-reader'));
assert.ok(curated.every((row) => row.importStatus === '导入通过'));
assert.equal(manifest.importPassed, curated.filter((row) => row.importStatus === '导入通过').length);
assert.equal(manifest.downloadBytes, manifest.downloads.reduce((sum, row) => sum + row.bytes, 0));
for (const name of ['codex-work-memory', 'opportunity-commercial-research', 'user-research-cowork', 'personal-memory', 'figma-design-restore-skill', 'prd-to-figma-design', 'time-insight', 'offboarding-audit-report', 'build-dashboard']) assert.ok(!catalogue.some((row) => row.name === name), '内部及强工作资源不可回流');
for (const id of ['mcp/linear', 'mcp/atlassian', 'mcp/asana', 'mcp/tapd']) assert.ok(!catalogue.some((row) => row.id === id), '企业项目管理MCP不可回流');
for (const id of ["skills/motor-plots", "skills/qiusuo", "skills/paper-wordcloud-portrait", "skills/md-to-immersive-html", "skills/ui-ux-pro-max", "skills/desktop-automation", "skills/choice-question-analysis", "skills/ppt-image-to-editable-ppt", "mcp/posthog", "mcp/sequential-thinking", "skills/local-agent-memory", "skills/x-wiki-lint", "skills/training-card", "skills/long-horizon-developer-tutorial-evaluator", "skills/code-for-humans", "skills/frontend-dev-taste", "skills/lark-send-as-user", "skills/larkdoc-fetch", "skills/large-scale-ai-interview-analysis", "skills/code-to-doc-backend-service-guide"]) assert.ok(!catalogue.some((row) => row.id === id), '精简资源不得重新进入下载或应用目录');
assert.equal(manifest.downloadable, catalogue.length);
assert.deepEqual(manifest.sources, Object.fromEntries(Object.keys(manifest.sources).map((source) => [source, catalogue.filter((row) => row.source === source).length])));
assert.deepEqual(manifest.mcpAuth, Object.fromEntries(Object.keys(manifest.mcpAuth).map((method) => [method, catalogue.filter((row) => row.type === 'MCP' && row.auth.method === method).length])));
const html = fs.readFileSync(path.join(publicDir, 'index.html'), 'utf8');
assert.equal(enhanceSkillMarket(html), html, '入口增强必须幂等');
const restored = html.replace('boot.js?v=20261219-nav-2','boot.js?v=20261217-12').replace('<link rel="stylesheet" href="market-entry.css?v=20261219-nav-1">','').replace('<script src="market-entry.js?v=20261219-nav-1" defer></script>','').replace(/<nav class="sjtu-site-nav"[\s\S]*?<\/nav>/,'').replace(/<a href="\.\/skill-market\/" data-market-download-link>[\s\S]*?<\/a>/,'');
assert.equal(hash(restored), 'f49fc8c40d34bd1e6126bd01ab9191fb7b943e03e454a2202f950afdb37a13dd', '原介绍源码只允许新增市场入口');
const raw = ['catalogue.json','curated.json','manifest.json'].map((name) => fs.readFileSync(path.join(market, 'data', name), 'utf8')).join('\n');
assert.ok(!raw.includes('内场'), '市场来源统一命名');
assert.ok(!/https?:\/\/[^\s"\\]*(?:bytedance\.net|byted\.org|larkoffice\.com)/i.test(raw), '前端索引不可出现专用环境链接');
for (const name of ['index.html','market.js','market.css','market-background.css','market-downloads.css','market-connect.js','oauth-client.json','data/curated.json','data/catalogue.json','data/manifest.json']) assert.ok(fs.existsSync(path.join(market,name)));
const marketHtml = fs.readFileSync(path.join(market,'index.html'),'utf8');
assert.ok(marketHtml.includes('../particles.js'), '复用原介绍页黑色墨流');
assert.ok(!marketHtml.includes('agentbuddy.css') && !marketHtml.includes('agentbuddy.js'), '恢复首版市场风格');
assert.ok(fs.readFileSync(path.join(publicDir, 'boot.js'), 'utf8').includes("marketScript.src = new URL('market-entry.js"), '文档重建后必须重新接入市场资源');
console.log(`PASS：${catalogue.length} 项资源、${curated.length} 项候选、${manifest.downloadableSkills} 个 Skill 均有独立下载，全部包体字节和 SHA-256 一致，剔除规则、原墨流与首页保留验证通过。`);
