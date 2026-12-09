import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync,writeFileSync,mkdtempSync,mkdirSync,readdirSync,statSync,rmSync } from "node:fs";
import { dirname,join,relative } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { spawnSync } from "node:child_process";
import { build } from "../dashboard-web/node_modules/vite/dist/node/index.js";
import { JSDOM } from "../dashboard-web/node_modules/jsdom/lib/api.js";
import { parse } from "../dashboard-web/node_modules/@babel/parser/lib/index.js";
const repo=dirname(dirname(fileURLToPath(import.meta.url)));
const script=readFileSync(join(repo,"scripts/build_product_gallery.mjs"),"utf8");
const runtimeSource=script.slice(script.indexOf("function runtime(resources){"),script.indexOf("\nconst payload="));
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
  const guard=dom.window.document.querySelector("script").textContent;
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
  vm.runInNewContext(dom.window.document.querySelector("script").textContent,{window:child,URL:RuntimeURL,Blob,TextDecoder,Uint8Array,atob});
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
  const childSource=`import vm from "node:vm";import assert from "node:assert/strict";let input="";for await(const chunk of process.stdin)input+=chunk;const {modules,entryURL}=JSON.parse(input);const imports=[];const context=vm.createContext({document:{createElement(){return {relList:{supports(){return true;}}};},querySelector(){return null;},getElementsByTagName(){return [];},head:{appendChild(){}}},window:{}});const cache=new Map();function get(url){assert.ok(modules[url],"真实blob地址必须存在："+url);if(!cache.has(url))cache.set(url,new vm.SourceTextModule(modules[url],{context,identifier:url,importModuleDynamically:async(specifier)=>{assert.ok(specifier.startsWith("blob:"),"必须执行改写后的blob import");imports.push(specifier);const module=get(specifier);if(module.status==="unlinked")await module.link(spec=>get(spec));if(module.status==="linked")await module.evaluate();return module;}}));return cache.get(url);}const entry=get(entryURL);await entry.link(spec=>get(spec));await entry.evaluate();const result=await context.galleryProbe();assert.deepEqual(Array.from(result),[1,2,3,4]);assert.equal(imports.length,4);process.stdout.write(JSON.stringify({executed:imports.length,result:Array.from(result)}));`;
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
  const childSource=`import vm from "node:vm";import assert from "node:assert/strict";let input="";for await(const chunk of process.stdin)input+=chunk;const {code,entryURL}=JSON.parse(input);const context=vm.createContext({URL,document:{createElement(){return {relList:{supports(){return true;}}};},querySelectorAll(){return [];}}});const module=new vm.SourceTextModule(code,{context,identifier:entryURL,initializeImportMeta(meta){meta.url=entryURL;}});await module.link(()=>{throw Error("不应有外部依赖");});await module.evaluate();assert.ok(context.assetProbe.startsWith("data:video/mp4;base64,"));assert.deepEqual(Array.from(Buffer.from(context.assetProbe.split(",")[1],"base64")),[1,2,3,4,5,6,7,8]);process.stdout.write(JSON.stringify({urlExecuted:true,dataURL:true}));`;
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
 class RuntimeURL extends URL{static createObjectURL(blob){const key="blob:https://gallery.invalid/"+blobs.size;blobs.set(key,blob);return key;}static revokeObjectURL(url){revoked.push(url);}}
 const host={};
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
   dom.window.eval(dom.window.document.querySelector("script").textContent);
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
