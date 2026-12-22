/** 校验静态字体逐字还原、生成幂等、按需 URL 与版本指纹。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { pathToFileURL } from 'node:url';
import { spawnSync } from 'node:child_process';
import { gunzipSync } from 'node:zlib';
import test from 'node:test';
import { splitFontResources, fontFiles } from './split-font-resources.mjs';
import { enhanceSiteNavigation } from './enhance-skill-market.mjs';

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const fontName = 'KaTeX_AMS-Regular-DRggAlZN.ttf';
const actualFont = fs.readFileSync(path.join(repo, 'website/public/story-fonts', fontName));
const legacy = 'const binary=path=>"data:"+resources[path].mime+";base64,"+resources[path].data+(path.endsWith(".css")?"#sjtu.css":"");';
const hash = value => createHash('sha256').update(value).digest('hex');

function fixture() {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'sjtu-font-test-'));
  const fontKey = 'assets/' + fontName;
  const other = { mime: 'text/javascript', data: Buffer.from('export default "original resource"').toString('base64'), strings: [] };
  const resources = { [fontKey]: { mime: 'application/octet-stream', data: actualFont.toString('base64') }, 'assets/original.js': other };
  fs.writeFileSync(path.join(directory, 'story-resources.json'), JSON.stringify(resources));
  fs.writeFileSync(path.join(directory, 'story-runtime.js'), legacy + '\n');
  fs.writeFileSync(path.join(directory, 'index.html'), '<script src="boot.js" data-resources-sha="old" data-runtime-sha="old"></script>');
  return { directory, fontKey, other };
}

test('字体二进制与原资源完全相同，JSON 不再包含偶然 AWS 样式', () => {
  const { directory, fontKey, other } = fixture();
  try {
    assert.match(fs.readFileSync(path.join(directory, 'story-resources.json'), 'utf8'), /AKIA[0-9A-Z]{16}/);
    const result = splitFontResources(directory);
    const resources = JSON.parse(fs.readFileSync(path.join(directory, 'story-resources.json'), 'utf8'));
    assert.equal(result.externalized, 1);
    assert.equal(result.resources, 2);
    assert.deepEqual(resources['assets/original.js'], other);
    assert.deepEqual(fs.readFileSync(path.join(directory, resources[fontKey].url)), actualFont);
    assert.equal(resources[fontKey].data, undefined);
    assert.equal(resources[fontKey].sha256, hash(actualFont));
    assert.doesNotMatch(JSON.stringify(resources), /AKIA[0-9A-Z]{16}/);
  } finally { fs.rmSync(directory, { recursive: true }); }
});

test('首页指纹同步，重复生成保持所有文件不变', () => {
  const { directory } = fixture();
  try {
    splitFontResources(directory);
    const names = ['index.html', 'story-resources.json', 'story-runtime.js', 'story-fonts/' + fontName];
    const before = names.map(name => fs.readFileSync(path.join(directory, name)));
    const result = splitFontResources(directory);
    assert.equal(result.externalized, 0);
    assert.deepEqual(names.map(name => fs.readFileSync(path.join(directory, name))), before);
    const html = fs.readFileSync(path.join(directory, 'index.html'), 'utf8');
    assert.ok(html.includes('data-resources-sha="' + hash(before[1]) + '"'));
    assert.ok(html.includes('data-runtime-sha="' + hash(before[2]) + '"'));
  } finally { fs.rmSync(directory, { recursive: true }); }
});

test('Gallery 返回字体同站 URL，不在资源准备时抓取字体', () => {
  const { directory, fontKey } = fixture();
  try {
    splitFontResources(directory);
    const resources = JSON.parse(fs.readFileSync(path.join(directory, 'story-resources.json'), 'utf8'));
    const source = fs.readFileSync(path.join(directory, 'story-runtime.js'), 'utf8');
    const context = { resources, URL, location: { href: 'https://example.test/project/index.html#overview' }, fetch: () => { throw new Error('不应提前抓取字体'); } };
    vm.createContext(context);
    vm.runInContext(source, context);
    const url = vm.runInContext('binary(' + JSON.stringify(fontKey) + ')', context);
    assert.equal(url, 'https://example.test/project/story-fonts/' + fontName + '?sha=' + hash(actualFont));
    assert.equal(vm.runInContext('binary("assets/original.js")', context), 'data:text/javascript;base64,' + resources['assets/original.js'].data);
  } finally { fs.rmSync(directory, { recursive: true }); }
});

test('损坏或越界字体静态引用不能装配发布', () => {
  const { directory, fontKey } = fixture();
  try {
    splitFontResources(directory);
    const resources = JSON.parse(fs.readFileSync(path.join(directory, 'story-resources.json'), 'utf8'));
    resources[fontKey].url = '../outside.ttf';
    assert.throws(() => fontFiles(resources, directory), /静态引用无效/);
    resources[fontKey].url = 'story-fonts/' + fontName;
    fs.writeFileSync(path.join(directory, resources[fontKey].url), Buffer.alloc(100));
    assert.throws(() => fontFiles(resources, directory), /字体格式或长度无效/);
  } finally { fs.rmSync(directory, { recursive: true }); }
});

test('实际装配脚本复制字体并记录指纹，同时保留组件库首页', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'sjtu-font-assembly-'));
  try {
    const components = '<!doctype html><title>原组件库</title>';
    fs.writeFileSync(path.join(directory, 'index.html'), components);
    fs.writeFileSync(path.join(directory, 'iframe.html'), '<html><head></head></html>');
    let source = fs.readFileSync(path.join(repo, 'website/scripts/assemble-site.mjs'), 'utf8');
    source = source.replace("const repo = path.resolve(import.meta.dirname, '../..');", 'const repo = ' + JSON.stringify(repo) + ';')
      .replace("const dist = path.join(repo, 'dashboard-web/storybook-static');", 'const dist = ' + JSON.stringify(directory) + ';')
      .replace("'./split-font-resources.mjs'", JSON.stringify(pathToFileURL(path.join(repo, 'website/scripts/split-font-resources.mjs')).href))
      .replace("'./enhance-skill-market.mjs'", JSON.stringify(pathToFileURL(path.join(repo, 'website/scripts/enhance-skill-market.mjs')).href));
    const result = spawnSync(process.execPath, ['--input-type=module'], { input: source, encoding: 'utf8', cwd: path.join(repo, 'website/scripts') });
    assert.equal(result.status, 0, result.stdout + result.stderr);
    assert.equal(fs.readFileSync(path.join(directory, 'components.html'), 'utf8'), enhanceSiteNavigation(components));
    const resources = JSON.parse(fs.readFileSync(path.join(directory, 'story-resources.json'), 'utf8'));
    const version = JSON.parse(fs.readFileSync(path.join(directory, 'site-version.json'), 'utf8'));
    const resourceBytes = fs.readFileSync(path.join(directory, 'story-resources.json'));
    assert.deepEqual(gunzipSync(fs.readFileSync(path.join(directory, 'story-resources.json.gz'))), resourceBytes);
    assert.ok(fs.readFileSync(path.join(directory, 'index.html'), 'utf8').includes('data-resources-sha="' + hash(resourceBytes) + '"'));
    const files = fontFiles(resources, directory);
    assert.equal(files.length, 59);
    for (const filename of files) assert.equal(version.effects[filename], hash(fs.readFileSync(path.join(directory, filename))));
  } finally { fs.rmSync(directory, { recursive: true }); }
});

test('四个PDF标准字体按需读取，Worker仍能使用同站素材和取消信号', async () => {
  const directory = path.join(repo, 'website/public');
  const resources = JSON.parse(fs.readFileSync(path.join(directory, 'story-resources.json'), 'utf8'));
  const fonts = Object.fromEntries(Object.entries(resources).filter(([name]) => name.startsWith('pdf-assets/') && name.endsWith('.ttf')));
  assert.equal(Object.keys(fonts).length, 4);
  const runtime = fs.readFileSync(path.join(directory, 'story-runtime.js'), 'utf8');
  const start = runtime.indexOf('function offlineFetch('), end = runtime.indexOf('\n const pdfAssets=', start);
  assert.ok(start >= 0 && end > start);
  const calls = [];
  const nativeFetch = async (url, init) => {
    calls.push([url, init.signal]);
    return new Response(fs.readFileSync(path.join(directory, url)), { status: 200 });
  };
  const context = { resources: fonts, nativeFetch, URL, Response, Uint8Array, atob, DOMException };
  vm.createContext(context);
  const fetchFont = vm.runInContext(runtime.slice(start, end) + '\nofflineFetch(resources, nativeFetch)', context);
  const controller = new AbortController();
  for (const [name, resource] of Object.entries(fonts)) {
    assert.equal(resource.data, undefined);
    assert.ok(resource.url.startsWith('story-static/'));
    const response = await fetchFont('https://sjtu-gallery.invalid/' + name, { signal: controller.signal });
    assert.equal(response.status, 200);
    assert.deepEqual(Buffer.from(await response.arrayBuffer()), fs.readFileSync(path.join(directory, resource.url)));
  }
  assert.equal(calls.length, 4);
  assert.ok(calls.every(([, signal]) => signal === controller.signal));
  controller.abort();
  await assert.rejects(fetchFont('https://sjtu-gallery.invalid/' + Object.keys(fonts)[0], { signal: controller.signal }), { name: 'AbortError' });
  assert.equal(calls.length, 4);
});
