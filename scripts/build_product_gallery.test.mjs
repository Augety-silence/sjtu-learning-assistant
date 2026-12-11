import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync,writeFileSync,mkdtempSync,mkdirSync,readdirSync,statSync,rmSync,lstatSync,realpathSync,symlinkSync } from "node:fs";
import { dirname,join,relative,extname,isAbsolute } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { createHash } from "node:crypto";
import { spawnSync } from "node:child_process";
import { build } from "../dashboard-web/node_modules/vite/dist/node/index.js";
import { JSDOM } from "../dashboard-web/node_modules/jsdom/lib/api.js";
import { parse } from "../dashboard-web/node_modules/@babel/parser/lib/index.js";
import ts from "../dashboard-web/node_modules/typescript/lib/typescript.js";
const repo=dirname(dirname(fileURLToPath(import.meta.url)));
const script=readFileSync(join(repo,"scripts/build_product_gallery.mjs"),"utf8");
const runtimeSource=script.slice(script.indexOf("function runtime(resources,"),script.indexOf("\nconst excerptIndex="));
const moduleStrings=vm.runInNewContext(script.slice(script.indexOf("function moduleStrings(code){"),script.indexOf("\nconst resources="))+"\nmoduleStrings",{parse});
const walk=directory=>readdirSync(directory).flatMap(name=>{const path=join(directory,name);return statSync(path).isDirectory()?walk(path):[path];});

test("内嵌动态CSS被实际Vite helper识别并加载，computed style生效",async()=>{
 const temporary=mkdtempSync("/private/tmp/sjtu-gallery-css-");
 let dom;
 try{
  const envDir=join(temporary,"empty-env");mkdirSync(envDir);
  writeFileSync(join(temporary,"index.html"),'<html><head></head><body><div id="probe">样式加载验收</div><script type="module" src="./entry.js"></script></body></html>');
  writeFileSync(join(temporary,"entry.js"),"import('./feature.js').then(module=>module.default());");
  writeFileSync(join(temporary,"feature.js"),'import "./feature.css";export default function(){return "合成模块";}');
  writeFileSync(join(temporary,"feature.css"),"#probe { color: rgb(9, 18, 27); width: 173px; padding-left: 7px; }");
  const outDir=join(temporary,"built");
  await build({root:temporary,envDir,configFile:false,base:"./",logLevel:"silent",build:{outDir,minify:false}});
  const resources=Object.fromEntries(walk(outDir).map(file=>{
   const name=relative(outDir,file).replaceAll("\\","/");
   return [name,{mime:name.endsWith(".css")?"text/css":"text/javascript",data:readFileSync(file).toString("base64"),...(name.endsWith(".js")?{strings:moduleStrings(readFileSync(file,"utf8"))}:{})}];
  }));
  resources["tests/fixtures/product-gallery.html"]={mime:"text/html",data:Buffer.from("<html><head></head><body></body></html>").toString("base64")};
  const blobs=[];
  class RuntimeURL extends URL{static createObjectURL(blob){blobs.push(blob);return "blob:https://gallery.invalid/"+blobs.length;}}
  const context={URL:RuntimeURL,Blob,TextDecoder,Uint8Array,atob,window:{},document:{open(){},write(){},close(){}}};
  vm.runInNewContext(runtimeSource+"\nruntime(resources);",{...context,resources});
  const modules=await Promise.all(blobs.map(blob=>blob.text()));
  const entry=modules.find(code=>code.includes("__vitePreload")&&code.includes("data:text/css"));
  assert.ok(entry,"实际构建块中应存在内嵌动态CSS依赖");
  const cssURL=entry.match(/["'](data:text\/css[^"']+)["']/)?.[1];
  assert.ok(cssURL?.endsWith("#sjtu.css"),"保持Vite helper的stylesheet分类");
  const invocation=entry.lastIndexOf("__vitePreload(() => import");
  assert.ok(invocation>0,"应使用实际Vite生成的preload helper");
  dom=new JSDOM('<html><head></head><body><div id="probe">样式加载验收</div></body></html>',{url:"https://gallery.invalid/",runScripts:"outside-only",resources:"usable"});
  dom.window.eval(entry.slice(0,invocation)+"\nwindow.__preload = __vitePreload;");
  await Promise.race([
   dom.window.__preload(()=>Promise.resolve("ready"),[cssURL],dom.window.location.href),
   new Promise((_,reject)=>{const timer=setTimeout(()=>reject(Error("动态CSS加载超时")),2000);timer.unref();}),
  ]);
  const link=dom.window.document.querySelector('link[rel="stylesheet"]');
  assert.ok(link,"CSS依赖应创建真实stylesheet link");
  const style=dom.window.getComputedStyle(dom.window.document.getElementById("probe"));
  assert.equal(style.color,"rgb(9, 18, 27)");
  assert.equal(style.width,"173px");
  assert.equal(style.paddingLeft,"7px");
 }finally{dom?.window.close();rmSync(temporary,{recursive:true,force:true});}
});

test("离线HTML具有合法base，PDF依赖从内嵌字节读取且阻止真实网络", async()=>{
 let written="";
 let networkCalls=0;
 const resources={
  "tests/fixtures/product-gallery.html":{mime:"text/html",data:Buffer.from("<html><head></head><body></body></html>").toString("base64")},
  "pdf-assets/cmaps/UniGB-UCS2-H.bcmap":{mime:"application/octet-stream",data:Buffer.from([9,18,27,36]).toString("base64")},
 };
 const host={fetch:async()=>{networkCalls++;throw new Error("不允许真实网络");}};
 const context={window:host,document:{open(){},write(html){written=html;},close(){}},resources,URL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob};
 vm.runInNewContext(runtimeSource+"\nruntime(resources);",context);
 const dom=new JSDOM(written,{url:"file:///private/tmp/sjtu-gallery/result.html"});
 try{
  assert.equal(dom.window.document.baseURI,"https://sjtu-gallery.invalid/");
  const guard=Array.from(dom.window.document.querySelectorAll("script")).find(node=>node.textContent.includes("function pageGuard")).textContent;
  const child={top:host};
  vm.runInNewContext(guard,{window:child,URL,Blob,Uint8Array,atob});
  const url=new URL("pdf-assets/cmaps/UniGB-UCS2-H.bcmap",dom.window.document.baseURI).href;
  const response=await child.fetch(url);
  assert.deepEqual(Array.from(new Uint8Array(await response.arrayBuffer())),[9,18,27,36]);
  assert.equal(response.headers.get("Content-Type"),"application/octet-stream");
  await assert.rejects(child.fetch("https://real.example/private"),/离线演示没有该资源/);
  const cancelled=new AbortController();cancelled.abort();
  await assert.rejects(child.fetch(url,{signal:cancelled.signal}),{name:"AbortError"});
  assert.equal(networkCalls,0);
 }finally{dom.window.close();}
});

test("Worker realm安装同一离线PDF资源读取，不依赖window或真实网络", async()=>{
 let written="",workerURL;
 const blobs=new Map();
 class RuntimeURL extends URL {static createObjectURL(blob){const key="blob:https://gallery.invalid/"+blobs.size;blobs.set(key,blob);return key;}}
 const resources={
  "tests/fixtures/product-gallery.html":{mime:"text/html",data:Buffer.from("<html><head></head><body></body></html>").toString("base64")},
  "pdf-assets/wasm/test.wasm":{mime:"application/wasm",data:Buffer.from([0,97,115,109]).toString("base64")},
 };
 const host={fetch:async()=>{throw new Error("不可请求网络");}};
 vm.runInNewContext(runtimeSource+"\nruntime(resources);",{window:host,document:{open(){},write(html){written=html;},close(){}},resources,URL:RuntimeURL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
 const dom=new JSDOM(written,{url:"file:///private/tmp/sjtu-gallery/result.html"});
 try{
  const child={top:host,Worker:class {constructor(url){workerURL=url;}}};
  vm.runInNewContext(Array.from(dom.window.document.querySelectorAll("script")).find(node=>node.textContent.includes("function pageGuard")).textContent,{window:child,URL:RuntimeURL,Blob,TextDecoder,Uint8Array,atob});
  const source='globalThis.readTestPDF=()=>fetch("https://sjtu-gallery.invalid/pdf-assets/wasm/test.wasm");';
  new child.Worker("data:text/javascript;base64,"+Buffer.from(source).toString("base64"),{type:"module"});
  const code=await blobs.get(workerURL).text();
  let networkCalls=0;
  const worker={fetch:async()=>{networkCalls++;throw new Error("不可请求网络");},URL,Response,DOMException,Uint8Array,atob};
  vm.runInNewContext(code,worker);
  const response=await worker.readTestPDF();
  assert.deepEqual(Array.from(new Uint8Array(await response.arrayBuffer())),[0,97,115,109]);
  assert.equal(response.headers.get("Content-Type"),"application/wasm");
  assert.equal(networkCalls,0);
 }finally{dom.window.close();}
});


test("实际Vite四种动态import经语法位置改为blob并执行，正则引号不破坏解析",async()=>{
 const temporary=mkdtempSync("/private/tmp/sjtu-gallery-modules-");
 try {
  const envDir=join(temporary,"empty-env");mkdirSync(envDir);
  writeFileSync(join(temporary,"index.html"),'<html><head></head><body><script type="module" src="./entry.js"></script></body></html>');
  writeFileSync(join(temporary,"entry.js"),`globalThis.quoteProbe="one \\"two's";globalThis.galleryProbe=()=>Promise.all([import("./docx-preview.js"),import("./pptx-preview.es.js"),import("./pdf.js"),import("./pdf.worker.js")]).then(items=>items.map(item=>item.default));`);
  for(const [index,name] of ["docx-preview","pptx-preview.es","pdf","pdf.worker"].entries())writeFileSync(join(temporary,name+".js"),"export default "+(index+1)+";");
  const outDir=join(temporary,"built");
  await build({root:temporary,envDir,configFile:false,base:"./",logLevel:"silent",build:{outDir,minify:true,rollupOptions:{output:{entryFileNames:"entry.js",chunkFileNames:"[name].js"}}}});
  const resources=Object.fromEntries(walk(outDir).map(file=>{const name=relative(outDir,file).replaceAll("\\","/");const code=readFileSync(file);return [name,{mime:"text/javascript",data:code.toString("base64"),...(name.endsWith(".js")?{strings:moduleStrings(code.toString("utf8"))}:{})}];}));
  resources["tests/fixtures/product-gallery.html"]={mime:"text/html",data:Buffer.from('<html><head></head><body><script type="module" src="../../entry.js"></script></body></html>').toString("base64")};
  const blobs=new Map();
  class RuntimeURL extends URL {static createObjectURL(blob){const key="blob:https://gallery.invalid/"+blobs.size;blobs.set(key,blob);return key;}}
  let documentText="";
  vm.runInNewContext(runtimeSource+"\nruntime(resources);",{window:{},document:{open(){},write(text){documentText=text;},close(){}},resources,URL:RuntimeURL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
  const entryURL=documentText.match(/src="([^"]+)"/)[1];
  const modules=Object.fromEntries(await Promise.all(Array.from(blobs,async([url,blob])=>[url,await blob.text()])));
  const childSource=`import vm from "node:vm";
import { createHash } from "node:crypto";import assert from "node:assert/strict";let input="";for await(const chunk of process.stdin)input+=chunk;const {modules,entryURL}=JSON.parse(input);const imports=[];const context=vm.createContext({document:{createElement(){return {relList:{supports(){return true;}}};},querySelector(){return null;},getElementsByTagName(){return [];},head:{appendChild(){}}},window:{}});const cache=new Map();function get(url){assert.ok(modules[url],"真实blob地址必须存在："+url);if(!cache.has(url))cache.set(url,new vm.SourceTextModule(modules[url],{context,identifier:url,importModuleDynamically:async(specifier)=>{assert.ok(specifier.startsWith("blob:"),"必须执行改写后的blob import");imports.push(specifier);const module=get(specifier);if(module.status==="unlinked")await module.link(spec=>get(spec));if(module.status==="linked")await module.evaluate();return module;}}));return cache.get(url);}const entry=get(entryURL);await entry.link(spec=>get(spec));await entry.evaluate();const result=await context.galleryProbe();assert.deepEqual(Array.from(result),[1,2,3,4]);assert.equal(imports.length,4);process.stdout.write(JSON.stringify({executed:imports.length,result:Array.from(result)}));`;
  const child=spawnSync(process.execPath,["--experimental-vm-modules","--input-type=module","-e",childSource],{input:JSON.stringify({modules,entryURL}),encoding:"utf8",timeout:10000});
  assert.equal(child.status,0,child.stderr);
  assert.deepEqual(JSON.parse(child.stdout),{executed:4,result:[1,2,3,4]});
 }finally{rmSync(temporary,{recursive:true,force:true});}
});


test("实际Vite生成的裸视频资源名改为data URL，blob模块内new URL实际执行成功",async()=>{
 const temporary=mkdtempSync("/private/tmp/sjtu-gallery-asset-url-");
 try{
  const envDir=join(temporary,"empty-env");mkdirSync(envDir);
  writeFileSync(join(temporary,"index.html"),'<html><head></head><body><script type="module" src="./entry.js"></script></body></html>');
  writeFileSync(join(temporary,"entry.js"),'globalThis.assetProbe=new URL("./fixture.mp4",import.meta.url).href;');
  writeFileSync(join(temporary,"fixture.mp4"),Buffer.from([1,2,3,4,5,6,7,8]));
  const outDir=join(temporary,"built");
  await build({root:temporary,envDir,configFile:false,base:"./",logLevel:"silent",build:{outDir,assetsInlineLimit:0,minify:true}});
  const resources=Object.fromEntries(walk(outDir).map(file=>{const name=relative(outDir,file).replaceAll("\\","/");const code=readFileSync(file);return [name,{mime:name.endsWith(".mp4")?"video/mp4":"text/javascript",data:code.toString("base64"),...(name.endsWith(".js")?{strings:moduleStrings(code.toString("utf8"))}:{})}];}));
  const entry=Object.keys(resources).find(name=>name.endsWith(".js"));
  const original=Buffer.from(resources[entry].data,"base64").toString("utf8");
  const ast=parse(original,{sourceType:"module"});const nodes=[];
  const visit=node=>{if(!node||typeof node!=="object")return;if(node.type==="NewExpression"&&node.callee.name==="URL")nodes.push(node);for(const value of Object.values(node)){if(Array.isArray(value))value.forEach(visit);else if(value&&typeof value==="object")visit(value);}};
  visit(ast);
  const assetURL=nodes.find(node=>node.arguments[0]?.type==="StringLiteral"&&node.arguments[0].value.endsWith(".mp4"));
  assert.ok(assetURL,original);
  const filename=assetURL.arguments[0].value;
  assert.ok(filename.endsWith(".mp4")&&!filename.startsWith(".")&&!filename.startsWith("/"),"Vite应实际生成裸资源名");
  resources["tests/fixtures/product-gallery.html"]={mime:"text/html",data:Buffer.from('<html><head></head><body><script type="module" src="../../'+entry+'"></script></body></html>').toString("base64")};
  const blobs=new Map();let documentText="";
  class RuntimeURL extends URL{static createObjectURL(blob){const key="blob:https://gallery.invalid/"+blobs.size;blobs.set(key,blob);return key;}}
  vm.runInNewContext(runtimeSource+"\nruntime(resources);",{window:{},document:{open(){},write(text){documentText=text;},close(){}},resources,URL:RuntimeURL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
  const entryURL=documentText.match(/src="([^"]+)"/)[1];const code=await blobs.get(entryURL).text();
  const childSource=`import vm from "node:vm";
import { createHash } from "node:crypto";import assert from "node:assert/strict";let input="";for await(const chunk of process.stdin)input+=chunk;const {code,entryURL}=JSON.parse(input);const context=vm.createContext({URL,document:{createElement(){return {relList:{supports(){return true;}}};},querySelectorAll(){return [];}}});const module=new vm.SourceTextModule(code,{context,identifier:entryURL,initializeImportMeta(meta){meta.url=entryURL;}});await module.link(()=>{throw Error("不应有外部依赖");});await module.evaluate();assert.ok(context.assetProbe.startsWith("data:video/mp4;base64,"));assert.deepEqual(Array.from(Buffer.from(context.assetProbe.split(",")[1],"base64")),[1,2,3,4,5,6,7,8]);process.stdout.write(JSON.stringify({urlExecuted:true,dataURL:true}));`;
  const child=spawnSync(process.execPath,["--experimental-vm-modules","--input-type=module","-e",childSource],{input:JSON.stringify({code,entryURL}),encoding:"utf8",timeout:10000});
  assert.equal(child.status,0,child.stderr);assert.deepEqual(JSON.parse(child.stdout),{urlExecuted:true,dataURL:true});
 }finally{rmSync(temporary,{recursive:true,force:true});}
});


test("嵌套iframe从内嵌HTML生成同源Blob，保留hash且父卸载释放，重开分配新URL",async()=>{
 const resources={
  "tests/fixtures/product-gallery.html":{mime:"text/html",data:Buffer.from('<html><head></head><body><iframe title="子页面" src="../../child.html#/overview"></iframe></body></html>').toString("base64")},
  "child.html":{mime:"text/html",data:Buffer.from("<html><head></head><body>真实合成子页面</body></html>").toString("base64")},
 };
 let main="";const blobs=new Map(),revoked=[];
 class RuntimeURL extends URL{static createObjectURL(blob){const key="blob:https://gallery.invalid/"+blobs.size;blobs.set(key,blob);return key;}static revokeObjectURL(url){revoked.push(url);}}const host={};
 vm.runInNewContext(runtimeSource+"\nruntime(resources);",{window:host,document:{open(){},write(text){main=text;},close(){}},resources,URL:RuntimeURL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
 const instances=[];
 try{
  for(let i=0;i<2;i++){
   const dom=new JSDOM(main,{url:"https://gallery.invalid/",runScripts:"outside-only"});instances.push(dom);
   const frame=dom.window.document.querySelector("iframe");
   assert.equal(frame.hasAttribute("src"),false,"初始化不能误发HTTP请求");
   assert.equal(frame.hasAttribute("srcdoc"),false);
   dom.window.__SJTU_GALLERY_DOCUMENTS__=host.__SJTU_GALLERY_DOCUMENTS__;
   dom.window.__SJTU_GALLERY_RESOURCE_FETCH__=host.__SJTU_GALLERY_RESOURCE_FETCH__;
   dom.window.Blob=Blob;
   dom.window.URL.createObjectURL=RuntimeURL.createObjectURL;
   dom.window.URL.revokeObjectURL=RuntimeURL.revokeObjectURL;
   dom.window.eval(Array.from(dom.window.document.querySelectorAll("script")).find(node=>node.textContent.includes("function pageGuard")).textContent);
   dom.window.document.dispatchEvent(new dom.window.Event("DOMContentLoaded"));
   assert.ok(frame.src.startsWith("blob:https://gallery.invalid/"));
   assert.ok(frame.src.endsWith("#/overview"));
   const url=frame.src.split("#")[0];
   const html=await blobs.get(url).text();
   const child=new JSDOM(html,{url:frame.src});
   assert.equal(child.window.location.hash,"#/overview");
   assert.ok(child.window.document.body.textContent.includes("真实合成子页面"));
   child.window.close();
   dom.window.dispatchEvent(new dom.window.Event("unload"));
   assert.ok(revoked.includes(url));
   if(i===1)assert.notEqual(url,revoked[0],"重开不会复用已释放的URL");
  }
 }finally{for(const dom of instances)dom.window.close();}
});

test("真实Gallery导出模块在根属性丢失时恢复CSS，子页按可见内容与样式启动",async()=>{
 const temporary=mkdtempSync("/private/tmp/sjtu-gallery-host-");
 try{
  const root=join(repo,"dashboard-web");
  const envDir=join(temporary,"empty-env");mkdirSync(envDir);
  const probe=join(temporary,"probe.html");
  writeFileSync(probe,'<!doctype html><html><head></head><body><main class="probe-content">邮件正文与课程功能</main><script type="module" src="./probe.ts"></script></body></html>');
  writeFileSync(join(temporary,"probe.ts"),'import {galleryFrameEvidence} from '+JSON.stringify(join(root,"src/ui/product/ProductGallery.tsx"))+';import "./probe.css";window.__frameProbe=galleryFrameEvidence;');
  writeFileSync(join(temporary,"probe.css"),".probe-content{display:block;padding:12px}");
  const legacy=join(temporary,"legacy.html");
  writeFileSync(legacy,'<!doctype html><html><head></head><body><main class="probe-content">旧专项夹具的实际组件正文</main><script type="module" src="./legacy.ts"></script></body></html>');
  writeFileSync(join(temporary,"legacy.ts"),'import "./probe.css";window.__legacyBoot=true;');
  const fixtureDir=join(temporary,"tests/fixtures");mkdirSync(fixtureDir,{recursive:true});
  const fixture=join(fixtureDir,"product-gallery.html");
  writeFileSync(fixture,readFileSync(join(root,"tests/fixtures/product-gallery.html"),"utf8").replace("../../src/ui/product/ProductGallery.tsx","./gallery.ts"));
  writeFileSync(join(fixtureDir,"gallery.ts"),"import "+JSON.stringify(join(root,"src/ui/product/ProductGallery.tsx"))+";");
  const {default:postcss}=await import(join(root,"postcss.config.js"));
  const outDir=join(temporary,"built");
  await build({root:temporary,envDir,configFile:false,base:"./",logLevel:"silent",css:{postcss},esbuild:{jsx:"automatic"},build:{outDir,rollupOptions:{input:{gallery:fixture,probe,legacy}}}});
  const resources=Object.fromEntries(walk(outDir).map(file=>{
   const name=relative(outDir,file).replaceAll("\\","/");
   const bytes=readFileSync(file);
   return [name,{mime:name.endsWith(".css")?"text/css":name.endsWith(".html")?"text/html":"text/javascript",data:bytes.toString("base64"),...(name.endsWith(".js")?{strings:moduleStrings(bytes.toString("utf8"))}:{})}];
  }));
  const probePath=Object.keys(resources).find(path=>path.endsWith("probe.html"));
  assert.ok(probePath,"实际Vite应产出子页入口");
  const legacyPath=Object.keys(resources).find(path=>path.endsWith("legacy.html"));
  assert.ok(legacyPath);
  const blobs=new Map();let main="";
  class RuntimeURL extends URL{static createObjectURL(blob){const key="blob:null/"+blobs.size;blobs.set(key,blob);return key;}}
  const host={};
  vm.runInNewContext(runtimeSource+"\nruntime(resources);",{window:host,document:{open(){},write(html){main=html;},close(){}},resources,URL:RuntimeURL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
  const modules=Object.fromEntries(await Promise.all(Array.from(blobs,async([url,blob])=>[url,await blob.text()])));
  const childSource=`import vm from "node:vm";
import { createHash } from "node:crypto";import assert from "node:assert/strict";import {JSDOM} from ${JSON.stringify(join(root,"node_modules/jsdom/lib/api.js"))};let input="";for await(const chunk of process.stdin)input+=chunk;const {modules,main,probe,legacy,documents}=JSON.parse(input);const doms=[];
   async function start(html,offline){
    const dom=new JSDOM(html,{url:"file:///Users/bytedance/Downloads/gallery.html",runScripts:"outside-only"});doms.push(dom);
    const w=dom.window;delete w.document.documentElement.dataset.uiRelease;
    w.ResizeObserver=class{observe(){}disconnect(){}};
    if(offline)w.__SJTU_GALLERY_DOCUMENTS__=documents;
    const entries=Array.from(w.document.querySelectorAll('script[type="module"][src]'),node=>node.src);
    const cache=new Map(),context=dom.getInternalVMContext();
    function get(url){assert.ok(modules[url],"必须从真实Blob模块读取："+url);if(!cache.has(url))cache.set(url,new vm.SourceTextModule(modules[url],{context,identifier:url,initializeImportMeta(meta){meta.url=url;}}));return cache.get(url);}
    for(const entry of entries){const module=get(entry);if(module.status==="unlinked")await module.link(url=>get(url));if(module.status==="linked")await module.evaluate();}
    await new Promise(resolve=>setTimeout(resolve,80));return dom;
   }
   try{
    // root属性明确移除，必须实际执行生成模块才能恢复，避免仅断言HTML字符串。
    const gallery=await start(main,true),w=gallery.window,d=w.document;
    assert.equal(d.documentElement.dataset.uiRelease,"2");
    assert.equal(w.getComputedStyle(d.querySelector(".gallery-layout")).display,"grid");
    assert.equal(w.getComputedStyle(d.querySelector(".gallery")).padding,"25px 32px");
    assert.equal(w.getComputedStyle(d.querySelector(".gallery-toolbar h2")).fontSize,"18px");
    assert.ok(d.querySelector(".gallery-header h1").textContent.includes("上海交通大学学习助手"));
    assert.ok(d.querySelector(".gallery-directory button"));
    assert.ok(w.__SJTU_GALLERY__.snapshot().host.layoutDisplay==="grid");
    const scene=await start(probe,false),sw=scene.window,sd=sw.document,node=sd.querySelector(".probe-content");
    node.getBoundingClientRect=()=>({width:600,height:400});
    assert.equal(sd.documentElement.dataset.uiRelease,"2");
    assert.equal(sw.getComputedStyle(node).padding,"12px");
    assert.equal(sw.__frameProbe(sd).ready,true);
    node.style.display="none";assert.equal(sw.__frameProbe(sd).ready,false);
    node.style.display="block";node.textContent="";assert.equal(sw.__frameProbe(sd).ready,false);
    const old=await start(legacy,false),ow=old.window,od=ow.document,oldNode=od.querySelector(".probe-content");
    oldNode.getBoundingClientRect=()=>({width:600,height:400});
    assert.equal(ow.__legacyBoot,true);
    assert.equal(od.documentElement.dataset.uiRelease,undefined,"旧组件入口不经过App样式标记");
    assert.equal(sw.__frameProbe(od).ready,false);
    ow.__SJTU_GALLERY_RESOURCE_FETCH__=()=>{throw Error("禁止网络");};
    ow.__SJTU_GALLERY_DOCUMENTS__=documents;
    const guard=Array.from(od.querySelectorAll("script")).find(node=>node.textContent.includes("function pageGuard"));
    ow.eval(guard.textContent);
    assert.equal(od.documentElement.dataset.uiRelease,"2","离线guard为旧夹具启用样式作用域");
    assert.equal(ow.getComputedStyle(oldNode).padding,"12px","旧夹具真实scoped CSS必须生效");
    assert.equal(sw.__frameProbe(od).ready,true,"不放宽可见性，按实际启动结果通过");
    process.stdout.write(JSON.stringify({hostBootstrap:true,hostCSS:true,childVisible:true,childBlankRejected:true}));
   }finally{for(const dom of doms)dom.window.close();}`;
  const child=spawnSync(process.execPath,["--experimental-vm-modules","--input-type=module","-e",childSource],{input:JSON.stringify({modules,main,probe:host.__SJTU_GALLERY_DOCUMENTS__[probePath],legacy:host.__SJTU_GALLERY_DOCUMENTS__[legacyPath],documents:host.__SJTU_GALLERY_DOCUMENTS__}),encoding:"utf8",timeout:10000});
  assert.equal(child.status,0,child.stderr);
  assert.deepEqual(JSON.parse(child.stdout),{hostBootstrap:true,hostCSS:true,childVisible:true,childBlankRejected:true});
 }finally{rmSync(temporary,{recursive:true,force:true});}
});

test("宿主模块未启动时保留状态，错误与缺失根容器均给出可见失败",()=>{
 const resources={"tests/fixtures/product-gallery.html":{mime:"text/html",data:Buffer.from('<html><head></head><body><div id="root"></div></body></html>').toString("base64")}};
 let main="";
 vm.runInNewContext(runtimeSource+"\nruntime(resources);",{window:{},document:{open(){},write(html){main=html;},close(){}},resources,URL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
 const dom=new JSDOM(main,{url:"file:///Users/bytedance/Downloads/gallery.html",runScripts:"outside-only"});
 try{
  const d=dom.window.document,w=dom.window;
  assert.ok(d.querySelector('[role="status"]').textContent.includes("正在打开"));
  let timeout,cleared=false;
  w.setTimeout=callback=>{timeout=callback;return 1;};w.clearTimeout=()=>{cleared=true;};
  const bootstrap=Array.from(d.querySelectorAll("script")).find(node=>node.textContent.includes("function hostStartupGuard"));
  delete d.documentElement.dataset.uiRelease;
  w.eval(bootstrap.textContent);
  assert.equal(d.documentElement.dataset.uiRelease,"2");
  w.dispatchEvent(new w.ErrorEvent("error",{message:"模块加载失败"}));
  assert.ok(d.querySelector('[role="alert"]').textContent.includes("模块加载失败"));
  assert.ok(w.__SJTU_GALLERY_ERRORS__.includes("模块加载失败"));
  d.getElementById("root").remove();
  timeout();
  assert.ok(d.querySelector('[role="alert"]').textContent.includes("页面启动超时"));
  assert.ok(d.querySelector('[role="alert"]').textContent.includes("tests/fixtures/product-gallery.html"));
  assert.equal(cleared,true);
 }finally{dom.window.close();}
});
test("宿主成功启动后watchdog不覆盖真实界面，卸载释放监听与计时器",()=>{
 const resources={"tests/fixtures/product-gallery.html":{mime:"text/html",data:Buffer.from('<html><head></head><body><div id="root"></div></body></html>').toString("base64")}};
 let main="";
 vm.runInNewContext(runtimeSource+"\nruntime(resources);",{window:{},document:{open(){},write(html){main=html;},close(){}},resources,URL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
 const dom=new JSDOM(main,{runScripts:"outside-only"});
 try{
  const w=dom.window,d=w.document;let timeout,cleared=0;
  w.setTimeout=callback=>{timeout=callback;return 1;};w.clearTimeout=()=>{cleared++;};
  const bootstrap=Array.from(d.querySelectorAll("script")).find(node=>node.textContent.includes("function hostStartupGuard"));
  w.eval(bootstrap.textContent);
  w.__SJTU_GALLERY__={};d.getElementById("root").textContent="实际课程页面";
  timeout();
  assert.equal(d.getElementById("root").textContent,"实际课程页面");
  assert.equal(d.querySelector('[role="alert"]'),null);
  w.dispatchEvent(new w.Event("unload"));
  assert.ok(cleared>=1);
 }finally{dom.window.close();}
});

test("全部真实HTML入口都由离线guard启用当前样式作用域，旧夹具无需App入口",()=>{
 const source=script.slice(script.indexOf("const rootPages="),script.indexOf("\nconst envDir="));
 const pages=vm.runInNewContext(source+"\npages;");
 assert.equal(pages.length,26);
 const resources=Object.fromEntries(pages.map(path=>[path,{mime:"text/html",data:Buffer.from(readFileSync(join(repo,"dashboard-web",path),"utf8").replace(/<head(?:\\s[^>]*)?>/,'$&<style>:root[data-ui-release="2"] .old-fixture-probe{padding:7px;display:grid}</style>').replace(/<body(?:\\s[^>]*)?>/,'$&<p class="old-fixture-probe">旧夹具样式检查</p>')).toString("base64")}]));
 const host={};let main="";
 vm.runInNewContext(runtimeSource+"\nruntime(resources);",{window:host,document:{open(){},write(html){main=html;},close(){}},resources,URL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
 for(const path of pages){
  const dom=new JSDOM(host.__SJTU_GALLERY_DOCUMENTS__[path],{url:"file:///Users/bytedance/Downloads/gallery.html",runScripts:"outside-only"});
  try{
   const w=dom.window,d=w.document;
   w.__SJTU_GALLERY_DOCUMENTS__=host.__SJTU_GALLERY_DOCUMENTS__;
   w.__SJTU_GALLERY_RESOURCE_FETCH__=()=>{throw Error("禁止网络");};
   w.URL.createObjectURL=()=> "blob:null/test";w.URL.revokeObjectURL=()=>{};
   delete d.documentElement.dataset.uiRelease;
   const guard=Array.from(d.querySelectorAll("script")).find(node=>node.textContent.includes("function pageGuard"));
   assert.ok(guard,path+"必须包含离线启动guard");
   w.eval(guard.textContent);
   assert.equal(d.documentElement.dataset.uiRelease,"2",path);
   assert.equal(w.getComputedStyle(d.querySelector(".old-fixture-probe")).padding,"7px",path);
   assert.equal(w.getComputedStyle(d.querySelector(".old-fixture-probe")).display,"grid",path);
  }finally{dom.window.close();}
 }});

test("file嵌套文档使用srcdoc继承宿主访问、保留hash，重开/卸载不分配opaque Blob",async()=>{
 const resources={
  "tests/fixtures/product-gallery.html":{mime:"text/html",data:Buffer.from('<html><head></head><body><iframe title="子页面" src="../../child.html#/overview"></iframe></body></html>').toString("base64")},
  "child.html":{mime:"text/html",data:Buffer.from('<html><head></head><body><main>合成实际子页</main></body></html>').toString("base64")},
  "pdf-assets/cmaps/test.bcmap":{mime:"application/octet-stream",data:Buffer.from([9,18,27]).toString("base64")},
 };
 let main="";const created=[],revoked=[];
 class RuntimeURL extends URL{static createObjectURL(blob){created.push(blob);return "blob:null/"+created.length;}static revokeObjectURL(url){revoked.push(url);}}
 const host={};
 vm.runInNewContext(runtimeSource+"\nruntime(resources);",{window:host,document:{open(){},write(text){main=text;},close(){}},resources,URL:RuntimeURL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
 const instances=[];
 try{
  for(let i=0;i<2;i++){
   const dom=new JSDOM(main,{url:"file:///Users/bytedance/Downloads/gallery.html",runScripts:"outside-only"});instances.push(dom);
   const w=dom.window,d=w.document;
   w.__SJTU_GALLERY_DOCUMENTS__=host.__SJTU_GALLERY_DOCUMENTS__;
   w.__SJTU_GALLERY_RESOURCE_FETCH__=host.__SJTU_GALLERY_RESOURCE_FETCH__;
   w.URL.createObjectURL=RuntimeURL.createObjectURL;w.URL.revokeObjectURL=RuntimeURL.revokeObjectURL;
   const guard=Array.from(d.querySelectorAll("script")).find(node=>node.textContent.includes("function pageGuard"));
   w.eval(guard.textContent);d.dispatchEvent(new w.Event("DOMContentLoaded"));
   const frame=d.querySelector("iframe");
   assert.equal(frame.hasAttribute("src"),false);
   assert.ok(frame.srcdoc.includes("合成实际子页"));
   assert.ok(frame.srcdoc.includes('location.hash="#/overview"'));
   const child=new JSDOM(frame.srcdoc,{url:"about:srcdoc",runScripts:"outside-only"});instances.push(child);
   const hash=Array.from(child.window.document.querySelectorAll("script")).find(node=>node.textContent.includes("location.hash="));
   child.window.eval(hash.textContent);
   assert.equal(child.window.location.hash,"#/overview");
   const childGuard=Array.from(child.window.document.querySelectorAll("script")).find(node=>node.textContent.includes("function pageGuard"));
   const childWindow={top:w,addEventListener(){}};
   vm.runInNewContext(childGuard.textContent,{window:childWindow,document:child.window.document,URL:RuntimeURL,Blob,TextDecoder,Uint8Array,atob});
   const response=await childWindow.fetch("https://sjtu-gallery.invalid/pdf-assets/cmaps/test.bcmap");
   assert.deepEqual(Array.from(new Uint8Array(await response.arrayBuffer())),[9,18,27]);
   w.dispatchEvent(new w.Event("unload"));
  }
  assert.equal(created.length,0);assert.equal(revoked.length,0);
 }finally{for(const dom of instances)dom.window.close();}
});


test("本机节选由宿主传到离线子页，不需要文件权限或网络",()=>{
 let written=""; const host={};
 const resources={"tests/fixtures/product-gallery.html":{mime:"text/html",data:Buffer.from("<html><head></head><body></body></html>").toString("base64")}};
 const excerpts={source:"本机元数据节选",courses:[{name:"独立行为测试课程"}]};
 vm.runInNewContext(runtimeSource+"\nruntime(resources,excerpts);",{window:host,document:{open(){},write(html){written=html;},close(){}},resources,excerpts,URL,Blob,Response,DOMException,TextDecoder,Uint8Array,atob});
 assert.equal(host.__SJTU_LOCAL_EXCERPTS__,excerpts);
 const dom=new JSDOM(written,{url:"file:///private/tmp/explicit-gallery.html"});
 try { const guard=Array.from(dom.window.document.querySelectorAll("script")).find(node=>node.textContent.includes("function pageGuard")).textContent; const child={top:host}; vm.runInNewContext(guard,{window:child,URL,Blob,Uint8Array,atob}); assert.equal(child.__SJTU_LOCAL_EXCERPTS__,excerpts); }finally{dom.window.close();}
});

const loadLocalResources=vm.runInNewContext(script.slice(script.indexOf("function loadLocalResources(manifest){"),script.indexOf("\nfunction runtime(resources,"))+"\nloadLocalResources",{readFileSync,statSync,lstatSync,realpathSync,join,extname,isAbsolute,createHash,Buffer});

test("本机资源从实际文件读取原字节、SHA、正文和预览数据，绝对根路径不进入HTML契约",()=>{
 const temporary=mkdtempSync("/private/tmp/sjtu-gallery-local-");
 try{
  mkdirSync(join(temporary,"课程"));
  const bytes=Buffer.from("# 课程笔记\n\n原问题与对偶问题\n");
  writeFileSync(join(temporary,"课程/笔记.md"),bytes);
  const result=loadLocalResources({capturedAt:"2026-12-09",source:"本机课程归档",roots:{course:temporary},resources:[{id:"local-note",root:"course",relativePath:"课程/笔记.md",course:"建模与优化"}]});
  assert.equal(result.errors.length,0);
  const resource=result.resources[0];
  assert.equal(resource.bytes,bytes.length);
  assert.equal(resource.sha256,createHash("sha256").update(bytes).digest("hex"));
  assert.deepEqual(Buffer.from(resource.dataUrl.split(",")[1],"base64"),bytes);
  assert.equal(resource.text,bytes.toString());
  assert.equal(resource.relativePath,"课程/笔记.md");
  assert.equal(JSON.stringify(result).includes(temporary),false);
 }finally{rmSync(temporary,{recursive:true,force:true});}
});

test("资源失败在产物保留可显示原因，不把缺失PDF或不匹配摘录替换为合成预览",()=>{
 const temporary=mkdtempSync("/private/tmp/sjtu-gallery-local-error-");
 try{
  writeFileSync(join(temporary,"课件.pdf"),"%PDF-1.7\nactual bytes");
  writeFileSync(join(temporary,"损坏.pdf"),"not a PDF");
  const resources=[
   {id:"missing",root:"course",relativePath:"已移走.pdf"},
   {id:"mismatch",root:"course",relativePath:"课件.pdf",text:"其他文件正文",textSourceSha256:"wrong"},
   {id:"corrupt",root:"course",relativePath:"损坏.pdf"},
  ];
  const result=loadLocalResources({roots:{course:temporary},resources});
  assert.equal(result.resources.length,0);
  assert.equal(result.errors.length,3);
  assert.match(result.errors[0].message,/不存在或已移走/);
  assert.match(result.errors[1].message,/校验值不一致/);
  assert.match(result.errors[2].message,/PDF文件头无效/);
  assert.equal(JSON.stringify(result).includes(temporary),false);
 }finally{rmSync(temporary,{recursive:true,force:true});}
});

test("本机资源限制授权目录、符号链接、文件体积和重复id",()=>{
 const temporary=mkdtempSync("/private/tmp/sjtu-gallery-local-bound-");
 try{
  writeFileSync(join(temporary,"正文.txt"),"实际正文");
  symlinkSync(join(temporary,"正文.txt"),join(temporary,"链接.txt"));
  writeFileSync(join(temporary,"过大.txt"),Buffer.alloc(8*1024*1024+1));
  const one=(relativePath)=>({roots:{course:temporary},resources:[{id:"local",root:"course",relativePath}]});
  for(const path of ["../正文.txt","/正文.txt",".env.txt"])assert.throws(()=>loadLocalResources(one(path)),/授权目录/);
  assert.match(loadLocalResources(one("链接.txt")).errors[0].message,/符号链接/);
  assert.match(loadLocalResources(one("过大.txt")).errors[0].message,/超过8MB/);
  assert.throws(()=>loadLocalResources({roots:{course:temporary},resources:[...one("正文.txt").resources,...one("正文.txt").resources]}),/id重复/);
 }finally{rmSync(temporary,{recursive:true,force:true});}
});

test("本机资源在file宿主与嵌套iframe继承，实际图片data URL可读取且不访问网络",async()=>{
 let written="",networkCalls=0;
 const resources={"tests/fixtures/product-gallery.html":{mime:"text/html",data:Buffer.from("<html><head></head><body></body></html>").toString("base64")}};
 const local={capturedAt:"2026-12-09",source:"本机课程",resources:[{id:"image",kind:"image",name:"schema.png",dataUrl:"data:image/png;base64,iVBORw0KGgo="}],errors:[]};
 const host={fetch:async(input)=>{networkCalls++;return fetch(input);}};
 vm.runInNewContext(runtimeSource+"\nruntime(resources,null,local);",{window:host,document:{open(){},write(html){written=html;},close(){}},resources,local,URL,Response,DOMException,Blob,TextDecoder,Uint8Array,atob});
 const dom=new JSDOM(written,{url:"file:///private/tmp/sjtu-gallery/result.html"});
 try{
  const guard=Array.from(dom.window.document.querySelectorAll("script")).find(node=>node.textContent.includes("function pageGuard")).textContent;
  const child={top:host};
  vm.runInNewContext(guard,{window:child,URL,Blob,Uint8Array,atob});
  assert.equal(child.__SJTU_LOCAL_RESOURCES__,local);
  const response=await child.fetch(local.resources[0].dataUrl);
  assert.deepEqual(Array.from(new Uint8Array(await response.arrayBuffer())),[137,80,78,71,13,10,26,10]);
  assert.equal(networkCalls,1,"只有实际本机data URL经过原生fetch");
  await assert.rejects(child.fetch("https://real.example/course"),/离线演示没有该资源/);
  assert.equal(networkCalls,1);
 }finally{dom.window.close();}
});


test("本机正文包含HTML结束标记时序列化仍保留单个宿主script",()=>{
 const line=script.split("\n").find(line=>line.startsWith("const localResourcePayload="));
 const localResources={resources:[{text:"</script><script>unsafe()</script>",name:"课程.md"}],errors:[]};
 const escaped=vm.runInNewContext(line+"\nlocalResourcePayload",{localResources});
 assert.equal(escaped.includes("<"),false);
 const dom=new JSDOM('<script>window.local='+escaped+';<'+"/script>");
 try{assert.equal(dom.window.document.querySelectorAll("script").length,1);assert.equal(JSON.parse(escaped).resources[0].text,localResources.resources[0].text);}finally{dom.window.close();}
});

test("导出目录计数来自实际场景模型，新增原文件与作业入口不漏项",()=>{
 const start=script.indexOf("function galleryInventory(");
 const end=script.indexOf("const excerptIndex=",start);
 const inventory=vm.runInNewContext(script.slice(start,end)+"\ngalleryInventory",{root:join(repo,"dashboard-web"),join,readFileSync,ts,vm});
 const empty=inventory(null,null);
 assert.ok(empty.length>=38);
 assert.equal(new Set(empty.map(scene=>scene.id)).size,empty.length);
 assert.ok(empty.some(scene=>scene.id==="system-ai-artworks"));
 const local={capturedAt:"2026-12-09",source:"合成测试",errors:[],resources:[{id:"local-a",name:"笔记.md",course:"合成课程",kind:"text",bytes:3},{id:"local-b",name:"说明.md",course:"合成课程",kind:"text",bytes:5}]};
 const filled=inventory(null,local);
 assert.equal(filled.length,empty.length+3);
 assert.ok(filled.some(scene=>scene.id==="resource-local-a"));
 assert.ok(filled.some(scene=>scene.id==="system-assignment-file"));
 assert.ok(filled.every(scene=>scene.steps>0));
});
test("本机水源节选传给主窗口和子页面，缺省参数兼容旧导出",()=>{
 const data={ok:true,capturedAt:'2026-12-11',query:'高数复习',topics:[{id:264946}],reads:[{topic:{id:264946},posts:[{topicId:264946,raw:'真实节选'}]}]};
 const resources={'tests/fixtures/product-gallery.html':{mime:'text/html',data:Buffer.from('<html><head></head><body></body></html>').toString('base64')}};
 let written='';const host={};
 vm.runInNewContext(runtimeSource+';runtime(resources,null,null,null,null,null,null,data);',{window:host,resources,data,document:{open(){},write(text){written=text;},close(){}},URL,Blob,TextDecoder,Uint8Array,atob});
 assert.equal(host.__SJTU_SHUIYUAN_EXCERPTS__,data);
 const dom=new JSDOM(written);
 try{
  const child={top:host};const guard=Array.from(dom.window.document.querySelectorAll('script')).find(node=>node.textContent.includes('function pageGuard')).textContent;
  vm.runInNewContext(guard,{window:child});
  assert.equal(child.__SJTU_SHUIYUAN_EXCERPTS__,data);
 }finally{dom.window.close();}
});
