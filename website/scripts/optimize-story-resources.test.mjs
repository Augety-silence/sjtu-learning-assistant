import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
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
