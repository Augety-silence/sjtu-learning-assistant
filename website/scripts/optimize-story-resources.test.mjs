import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';
import { optimizeStoryResources } from './optimize-story-resources.mjs';

test('代码与素材逐字还原，字符串位置保留，重复优化不改版本', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'sjtu-story-'));
  try {
    const code = 'const label="中文😀";import "./pdf-test.js";';
    const literal = '"./pdf-test.js"', start = code.indexOf(literal);
    const image = Buffer.from([137, 80, 78, 71, 0, 255]);
    const resources = {
      'assets/main.js': { mime: 'text/javascript', data: Buffer.from(code).toString('base64'), strings: [{ start, end: start + literal.length, value: './pdf-test.js' }, { start: 12, end: 18, value: '中文😀' }] },
      'assets/pdf-test.js': { mime: 'text/javascript', data: Buffer.from('export const original=42').toString('base64'), strings: [] },
      'assets/example.png': { mime: 'image/png', data: image.toString('base64') },
    };
    fs.writeFileSync(path.join(directory, 'story-resources.json'), JSON.stringify(resources));
    fs.writeFileSync(path.join(directory, 'story-runtime.js'), 'runtime');
    fs.writeFileSync(path.join(directory, 'index.html'), '<script data-resources-sha="old" data-runtime-sha="old"></script>');
    optimizeStoryResources(directory);
    const result = JSON.parse(fs.readFileSync(path.join(directory, 'story-resources.json')));
    assert.equal(result['assets/main.js'].text, code);
    assert.deepEqual(result['assets/main.js'].strings, [resources['assets/main.js'].strings[0]]);
    assert.equal(code.slice(start, start + literal.length), literal);
    assert.equal(fs.readFileSync(path.join(directory, result['assets/pdf-test.js'].url), 'utf8'), 'export const original=42');
    assert.deepEqual(fs.readFileSync(path.join(directory, result['assets/example.png'].url)), image);
    const before = ['story-resources.json', 'index.html'].map(name => fs.readFileSync(path.join(directory, name)));
    optimizeStoryResources(directory);
    assert.deepEqual(['story-resources.json', 'index.html'].map(name => fs.readFileSync(path.join(directory, name))), before);
    fs.writeFileSync(path.join(directory, result['assets/example.png'].url), Buffer.from([0]));
    assert.throws(() => optimizeStoryResources(directory), /静态素材校验失败/);
  } finally { fs.rmSync(directory, { recursive: true, force: true }); }
});

test('压缩后的懒加载CSS使用真实文本，保留中文和同站字体引用', () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'sjtu-lazy-css-'));
  try {
    const css = '@font-face{src:url("./font.woff2")} .title::after{content:"课程😀"}';
    const resources = {
      'assets/lazy.css': { mime: 'text/css', data: Buffer.from(css).toString('base64') },
      'assets/font.woff2': { mime: 'font/woff2', data: Buffer.from('sample-font-bytes').toString('base64') }
    };
    const actualRuntime = fs.readFileSync(new URL('../public/story-runtime.js', import.meta.url), 'utf8');
    fs.writeFileSync(path.join(directory, 'story-resources.json'), JSON.stringify(resources));
    fs.writeFileSync(path.join(directory, 'story-runtime.js'), actualRuntime);
    fs.writeFileSync(path.join(directory, 'index.html'), '<script data-resources-sha="old" data-runtime-sha="old"></script>');
    optimizeStoryResources(directory);
    const optimized = JSON.parse(fs.readFileSync(path.join(directory, 'story-resources.json')));
    assert.equal(optimized['assets/lazy.css'].text, css);
    assert.equal(optimized['assets/lazy.css'].data, undefined);
    const lines = actualRuntime.split('\n');
    const code = ['const decoded=new Map();',
      lines.find(line => line.trim().startsWith('const decode=path=>')),
      lines.find(line => line.trim().startsWith('const normalize=(from,to)=>')),
      lines.find(line => line.includes('/* sjtu-static-fonts */ const binary=')),
      lines.find(line => line.trim().startsWith('function style(path)')),
      'globalThis.cssURL=binary("assets/lazy.css");'
    ];
    assert.ok(code.every(Boolean), '实际运行时的解码和样式函数存在');
    const context = { resources: optimized, URL, TextEncoder, TextDecoder, atob, btoa, location: { href: 'https://example.test/site/' } };
    vm.runInNewContext(code.join('\n'), context);
    assert.match(context.cssURL, /^data:text\/css;base64,/);
    assert.ok(context.cssURL.endsWith('#sjtu.css'));
    assert.ok(!context.cssURL.includes('undefined'));
    const decoded = Buffer.from(context.cssURL.split(',')[1].split('#')[0], 'base64').toString('utf8');
    assert.ok(decoded.includes('课程😀'));
    assert.ok(decoded.includes('https://example.test/site/story-static/assets/font.woff2?sha='));
  } finally { fs.rmSync(directory, { recursive: true, force: true }); }
});
