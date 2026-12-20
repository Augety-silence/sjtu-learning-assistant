/** 字体写为静态二进制；Gallery 保留资源键，由 CSS 按需请求同站字体。 */
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';

const fontExtension = /\.(?:ttf|otf|woff2?)$/i;
// PDF Worker 的标准字体沿用离线 data 协议，CSS 字体交给浏览器按需加载。
const externalFont = name => fontExtension.test(name) && !name.startsWith('pdf-assets/');
const legacyBinary = 'const binary=path=>"data:"+resources[path].mime+";base64,"+resources[path].data+(path.endsWith(".css")?"#sjtu.css":"");';
const previousStaticBinary = '/* sjtu-static-fonts */ const binary=path=>resources[path].url?new URL(resources[path].url+"?sha="+resources[path].sha256,location.href).href:"data:"+resources[path].mime+";base64,"+resources[path].data+(path.endsWith(".css")?"#sjtu.css":"");';
const staticBinary = '/* sjtu-static-fonts */ const binary=path=>resources[path].url?new URL(resources[path].url+"?sha="+resources[path].sha256,location.href).href:"data:"+resources[path].mime+";base64,"+(typeof resources[path].text==="string"?btoa(Array.from(new TextEncoder().encode(path.endsWith(".css")?style(path):resources[path].text),c=>String.fromCharCode(c)).join("")):resources[path].data)+(path.endsWith(".css")?"#sjtu.css":"");';
const digest = bytes => createHash('sha256').update(bytes).digest('hex');

function atomicWrite(filename, contents) {
  const temporary = filename + '.font-split-' + process.pid + '.tmp';
  try {
    fs.writeFileSync(temporary, contents);
    fs.renameSync(temporary, filename);
  } finally {
    if (fs.existsSync(temporary)) fs.unlinkSync(temporary);
  }
}

function validateFont(bytes, extension) {
  const signature = bytes.subarray(0, 4).toString('hex');
  const permitted = extension === '.woff2' ? ['774f4632'] : extension === '.woff' ? ['774f4646'] : ['00010000', '4f54544f'];
  if (!permitted.includes(signature) || bytes.length < 44) throw new Error('字体格式或长度无效');
  if (extension === '.ttf' || extension === '.otf') {
    const count = bytes.readUInt16BE(4);
    if (!count || count > 100 || 12 + count * 16 > bytes.length) throw new Error('SFNT 表目录无效');
    for (let index = 0; index < count; index++) {
      const offset = 12 + index * 16;
      if (bytes.readUInt32BE(offset + 8) + bytes.readUInt32BE(offset + 12) > bytes.length) throw new Error('SFNT 表越界');
    }
  }
}

export function fontFiles(resources, directory) {
  const names = new Set();
  for (const [name, resource] of Object.entries(resources)) {
    if (!externalFont(name)) continue;
    const expected = 'story-fonts/' + path.posix.basename(name);
    if (resource.url !== expected || typeof resource.data !== 'undefined') throw new Error('字体静态引用无效');
    const bytes = fs.readFileSync(path.join(directory, expected));
    validateFont(bytes, path.extname(name).toLowerCase());
    if (bytes.length !== resource.bytes || digest(bytes) !== resource.sha256) throw new Error('字体静态文件与资源清单不一致');
    names.add(expected);
  }
  return [...names];
}

export function splitFontResources(directory) {
  const filename = path.join(directory, 'story-resources.json');
  const original = fs.readFileSync(filename, 'utf8');
  const resources = JSON.parse(original);
  let externalized = 0;
  for (const [name, resource] of Object.entries(resources)) {
    if (!externalFont(name)) continue;
    if (typeof resource.data !== 'string') continue;
    const bytes = Buffer.from(resource.data, 'base64');
    if (bytes.toString('base64') !== resource.data) throw new Error('字体 Base64 无效');
    validateFont(bytes, path.extname(name).toLowerCase());
    const basename = path.posix.basename(name);
    if (!/^[A-Za-z0-9._-]+$/.test(basename)) throw new Error('字体文件名称无效');
    const url = 'story-fonts/' + basename;
    fs.mkdirSync(path.join(directory, 'story-fonts'), { recursive: true });
    const target = path.join(directory, url);
    if (fs.existsSync(target) && digest(fs.readFileSync(target)) !== digest(bytes)) throw new Error('字体静态文件名发生碰撞');
    atomicWrite(target, bytes);
    resources[name] = { ...resource, url, sha256: digest(bytes), bytes: bytes.length };
    delete resources[name].data;
    externalized++;
  }
  const files = fontFiles(resources, directory);
  const serialized = externalized ? JSON.stringify(resources) : original;
  const runtimeFile = path.join(directory, 'story-runtime.js');
  const originalRuntime = fs.readFileSync(runtimeFile, 'utf8');
  let runtime = originalRuntime;
  if (runtime.includes(previousStaticBinary)) runtime = runtime.replace(previousStaticBinary, staticBinary);
  if (files.length && !runtime.includes('/* sjtu-static-fonts */')) {
    if (!runtime.includes(legacyBinary)) throw new Error('Gallery 字体资源入口缺失');
    runtime = runtime.replace(legacyBinary, staticBinary);
  }
  const htmlFile = path.join(directory, 'index.html');
  const originalHtml = fs.readFileSync(htmlFile, 'utf8');
  if (!originalHtml.includes('data-resources-sha="') || !originalHtml.includes('data-runtime-sha="')) throw new Error('首页资源校验入口缺失');
  const resourcesSha256 = digest(serialized), runtimeSha256 = digest(runtime);
  const html = originalHtml.replace(/data-resources-sha="[^"]*"/, 'data-resources-sha="' + resourcesSha256 + '"')
    .replace(/data-runtime-sha="[^"]*"/, 'data-runtime-sha="' + runtimeSha256 + '"');
  if (serialized !== original) atomicWrite(filename, serialized);
  if (runtime !== originalRuntime) atomicWrite(runtimeFile, runtime);
  if (html !== originalHtml) atomicWrite(htmlFile, html);
  return { externalized, files, resources: Object.keys(resources).length, resourcesSha256, runtimeSha256 };
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  console.log(JSON.stringify(splitFontResources(path.resolve(process.argv[2] || 'website/public'))));
}
