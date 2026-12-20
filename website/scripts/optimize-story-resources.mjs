/** 演示代码保留原文；媒体和 PDF 引擎按需读取，首屏不下载整套素材。 */
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';

const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const textFile = /\.(?:js|css|html)$/;
const deferredScript = /^(?:pdf-assets\/wasm\/.*\.js|assets\/pdf(?:\.worker)?-[^/]+\.js)$/;

function normalize(from, to) {
  if (to.startsWith('data:') || to.startsWith('blob:') || to.startsWith('http')) return null;
  const parts = (to.startsWith('/') ? to.slice(1) : from.slice(0, from.lastIndexOf('/') + 1) + to).split('/');
  const out = [];
  for (const part of parts) {
    if (part === '..') out.pop();
    else if (part && part !== '.') out.push(part);
  }
  return out.join('/').split(/[?#]/)[0];
}

export function optimizeStoryResources(directory) {
  const filename = path.join(directory, 'story-resources.json');
  const original = fs.readFileSync(filename, 'utf8');
  const resources = JSON.parse(original);
  const deferred = new Set(Object.keys(resources).filter(name => deferredScript.test(name)));
  // 外置模块的静态依赖保持同一目录结构，例如 PDF Worker 的 preload helper。
  for (const name of deferred) {
    for (const literal of resources[name].strings || []) {
      const target = normalize(name, literal.value);
      if (target && resources[target] && target.endsWith('.js')) deferred.add(target);
    }
  }
  const files = new Set();
  for (const [name, resource] of Object.entries(resources)) {
    // 原清单记录了所有字符串；运行时只重写指向本清单资源的字面量。
    if (resource.strings) resource.strings = resource.strings.filter(literal => resources[normalize(name, literal.value)]);
    const external = deferred.has(name) || !textFile.test(name);
    if (external && typeof resource.data === 'string') {
      if (name.split('/').some(part => !part || part === '..') || !/^[A-Za-z0-9_./-]+$/.test(name)) throw new Error('静态素材路径无效：' + name);
      const bytes = Buffer.from(resource.data, 'base64');
      if (bytes.toString('base64') !== resource.data) throw new Error('素材 Base64 无效：' + name);
      const url = 'story-static/' + name;
      fs.mkdirSync(path.dirname(path.join(directory, url)), { recursive: true });
      fs.writeFileSync(path.join(directory, url), bytes);
      Object.assign(resource, { url, bytes: bytes.length, sha256: digest(bytes) });
      delete resource.data;
    } else if (!external && typeof resource.data === 'string') {
      const bytes = Buffer.from(resource.data, 'base64');
      const text = bytes.toString('utf8');
      if (!Buffer.from(text).equals(bytes)) throw new Error('演示代码不是有效 UTF-8：' + name);
      resource.text = text;
      delete resource.data;
    }
    if (resource.url) {
      const bytes = fs.readFileSync(path.join(directory, resource.url));
      if (bytes.length !== resource.bytes || digest(bytes) !== resource.sha256) throw new Error('静态素材校验失败：' + name);
      files.add(resource.url);
    }
  }
  const serialized = JSON.stringify(resources);
  if (serialized !== original) fs.writeFileSync(filename, serialized);
  const runtime = fs.readFileSync(path.join(directory, 'story-runtime.js'));
  const homepage = path.join(directory, 'index.html');
  const html = fs.readFileSync(homepage, 'utf8')
    .replace(/data-resources-sha="[^"]*"/, 'data-resources-sha="' + digest(serialized) + '"')
    .replace(/data-runtime-sha="[^"]*"/, 'data-runtime-sha="' + digest(runtime) + '"');
  fs.writeFileSync(homepage, html);
  return { files: [...files], resources: Object.keys(resources).length, originalBytes: Buffer.byteLength(original), bytes: Buffer.byteLength(serialized) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  console.log(JSON.stringify(optimizeStoryResources(path.resolve(process.argv[2] || 'website/public'))));
}
