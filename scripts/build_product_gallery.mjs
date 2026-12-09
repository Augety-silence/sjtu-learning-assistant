/** 本机逐页仿真导出。仅构建既有固定仓库，不部署、不替换生产 dist。 */
import {build} from "../dashboard-web/node_modules/vite/dist/node/index.js";
import {parse} from "../dashboard-web/node_modules/@babel/parser/lib/index.js";
import {readFileSync,writeFileSync,mkdirSync,readdirSync,statSync,mkdtempSync,rmSync} from "node:fs";
import {dirname,resolve,relative,join} from "node:path";
import {fileURLToPath} from "node:url";
import {createHash} from "node:crypto";
const repo=resolve(dirname(fileURLToPath(import.meta.url)),"..");
const root=join(repo,"dashboard-web");
process.chdir(root);
const output=resolve(process.argv[2]||"/private/tmp/sjtu-ui-gallery-20261209");
if(output===repo||output.startsWith(repo+"/"))throw new Error("产物必须留在仓库外，保留生产dist");
mkdirSync(output,{recursive:true});
const built=join(output,"build");
const rootPages=["bugfix-native-check","control-audit-check","form-audit-check","knowledge-reader-audit","knowledge-results-smoke","preview-native-check","refinement-check","scroll-motion-check","slide-search-check","transcript-reader-audit","v2-matrix","v2-visual-audit"].map(s=>s+".html");
const fixtures=["ai-execution","aime-execution","chat-steering","content-search","current-term-md","financial-excel","markdown-progress","mcp-config","message-center","office-output","subtitle-player","ui-hardening","product-page","product-gallery"].map(s=>"tests/fixtures/"+s+".html");
const pages=[...rootPages,...fixtures];
const envDir=mkdtempSync(join(output,"synthetic-env-"));
try { await build({root,envDir,configFile:join(root,"vite.config.ts"),build:{outDir:built,rollupOptions:{input:pages.map(s=>join(root,s))}}}); }
finally {rmSync(envDir,{recursive:true,force:true});}
function walk(path){return readdirSync(path).flatMap(name=>{const full=join(path,name);return statSync(full).isDirectory()?walk(full):[full];});}
const mime=(path)=>path.endsWith(".js")?"text/javascript":path.endsWith(".css")?"text/css":path.endsWith(".mp4")?"video/mp4":path.endsWith(".svg")?"image/svg+xml":path.endsWith(".png")?"image/png":path.endsWith(".woff2")?"font/woff2":path.endsWith(".wasm")?"application/wasm":"application/octet-stream";
function moduleStrings(code){
 const ast=parse(code,{sourceType:"module"});
 const values=[];
 const visit=node=>{
  if(!node||typeof node!=="object")return;
  if(node.type==="StringLiteral")values.push({start:node.start,end:node.end,value:node.value});
  for(const [key,value] of Object.entries(node)){
   if(key==="loc"||key==="extra"||key==="comments")continue;
   if(Array.isArray(value))value.forEach(visit);else if(value&&typeof value==="object")visit(value);
  }
 };
 visit(ast);return values;
}
const resources=Object.fromEntries(walk(built).map(file=>{const name=relative(built,file).replaceAll("\\","/");const bytes=readFileSync(file);return [name,{mime:mime(name),data:bytes.toString("base64"),...(name.endsWith(".js")?{strings:moduleStrings(bytes.toString("utf8"))}:{})}];}));
function runtime(resources,excerpts=null){
 window.__SJTU_LOCAL_EXCERPTS__=excerpts;
 const decoded=new Map(),urls=new Map(),working=new Set();
 function offlineFetch(assets,nativeFetch){
  return async(input,init)=>{
   const signal=init?.signal||(typeof input==="object"?input.signal:undefined);
   if(signal?.aborted)throw new DOMException("读取已取消","AbortError");
   const value=typeof input==="string"?input:input.url||String(input);
   if(value.startsWith("data:")||value.startsWith("blob:")){
    if(!nativeFetch)throw new Error("当前环境没有本地数据读取能力");
    return nativeFetch(input,init);
   }
   const url=new URL(value,"https://sjtu-gallery.invalid/");
   const path=url.pathname.replace(/^\//,"");
   const asset=assets[path];
   if(!path.startsWith("pdf-assets/")||!asset)throw new Error("离线演示没有该资源："+path);
   const bytes=Uint8Array.from(atob(asset.data),c=>c.charCodeAt(0));
   return new Response(bytes,{status:200,headers:{"Content-Type":asset.mime}});
  };
 }
 const pdfAssets=Object.fromEntries(Object.entries(resources).filter(([path])=>path.startsWith("pdf-assets/")));
 window.__SJTU_GALLERY_RESOURCE_FETCH__=offlineFetch(pdfAssets,window.fetch?.bind(window));
 window.__SJTU_GALLERY_WORKER_ASSETS__=pdfAssets;
 window.__SJTU_GALLERY_FETCH_FACTORY__=offlineFetch.toString();
 window.__SJTU_GALLERY_MODULE_TEXT__={};

 const decode=path=>{if(!decoded.has(path)){const raw=atob(resources[path].data);const bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));decoded.set(path,new TextDecoder().decode(bytes));}return decoded.get(path);};
 const normalize=(from,to)=>{if(to.startsWith("data:")||to.startsWith("blob:")||to.startsWith("http"))return null;const parts=(to.startsWith("/")?to.slice(1):from.slice(0,from.lastIndexOf("/")+1)+to).split("/"),out=[];for(const p of parts){if(p==="..")out.pop();else if(p&&p!==".")out.push(p);}return out.join("/").split(/[?#]/)[0];};
 const binary=path=>"data:"+resources[path].mime+";base64,"+resources[path].data+(path.endsWith(".css")?"#sjtu.css":"");
 function resourceUrl(path){
  if(urls.has(path))return urls.get(path);
  if(!resources[path])return path;
  if(!path.endsWith(".js"))return binary(path);
  if(working.has(path))throw new Error("模块循环依赖无法离线导出："+path);
  working.add(path);
  let code=decode(path);
  if(!resources[path].strings)throw new Error("模块缺少语法解析位置："+path);
  for(const literal of [...resources[path].strings].sort((a,b)=>b.start-a.start)){
   const target=normalize(path,literal.value);
   if(!target||!resources[target])continue;
   code=code.slice(0,literal.start)+JSON.stringify(resourceUrl(target))+code.slice(literal.end);
  }
  const url=URL.createObjectURL(new Blob([code],{type:"text/javascript"}));
  window.__SJTU_GALLERY_MODULE_TEXT__[url]=code;
  urls.set(path,url);working.delete(path);return url;
 }
 function style(path){return decode(path).replace(/url\((["']?)([^)'"\s]+)\1\)/g,(full,_quote,value)=>{const target=normalize(path,value);return target&&resources[target]?"url("+binary(target)+")":full;});}
 function pageGuard(){
  window.__SJTU_LOCAL_EXCERPTS__=window.top.__SJTU_LOCAL_EXCERPTS__||null;
  window.open=()=>null;
  window.fetch=(input,init)=>window.top.__SJTU_GALLERY_RESOURCE_FETCH__(input,init);
  const W=window.Worker;
  if(W)window.Worker=class extends W{
   constructor(url,options){
    let source=window.top.__SJTU_GALLERY_MODULE_TEXT__[String(url)];
    if(String(url).startsWith("data:"))source=new TextDecoder().decode(Uint8Array.from(atob(String(url).split(",")[1]),c=>c.charCodeAt(0)));
    if(source){
     const prefix="globalThis.fetch=("+window.top.__SJTU_GALLERY_FETCH_FACTORY__+")("+JSON.stringify(window.top.__SJTU_GALLERY_WORKER_ASSETS__)+",globalThis.fetch.bind(globalThis));\n";
     url=URL.createObjectURL(new Blob([prefix,source],{type:"text/javascript"}));
    }
    super(url,options);
   }
  };
  const children=[];
  const initializeFrames=()=>{
   for(const frame of document.querySelectorAll("iframe[data-gallery-document]")){
    let html=window.top.__SJTU_GALLERY_DOCUMENTS__[frame.dataset.galleryDocument];
    if(!html)throw new Error("离线子页面缺失："+frame.dataset.galleryDocument);
    const hash=frame.dataset.galleryHash||"";
    if(window.top.location?.protocol==="file:"){
     // about:srcdoc 继承本地宿主来源；路由在模块启动前保留，不新建 opaque Blob 文档。
     if(hash){
      const setup="<script>location.hash="+JSON.stringify(hash)+";<"+"/script>";
      html=html.replace(/<head(?:\s[^>]*)?>/,"$&"+setup);
     }
     frame.removeAttribute("src");
     frame.srcdoc=html;
    }else{
     const url=URL.createObjectURL(new Blob([html],{type:"text/html;charset=utf-8"}));
     children.push(url);
     frame.src=url+hash;
    }
   }
  };
  window.addEventListener?.("unload",()=>{for(const url of children)URL.revokeObjectURL(url);children.length=0;},{once:true});
  if(typeof document!=="undefined"){
   // 旧专项仅挂载组件，不经过App入口；所有离线页面在模块执行前启用同一CSS作用域。
   document.documentElement.dataset.uiRelease="2";
   if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",initializeFrames,{once:true});
   else initializeFrames();
  }
 }
 function hostStartupGuard(){
  document.documentElement.dataset.uiRelease="2";
  const fail=message=>{
   if(window.__SJTU_GALLERY__)return;
   let root=document.getElementById("root");
   if(!root){root=document.createElement("div");root.id="root";document.body.append(root);}
   const alert=document.createElement("p");
   alert.setAttribute("role","alert");
   alert.style.cssText="margin:24px;padding:16px;border:1px solid #d8b8ad;border-radius:6px;background:#fff5f1;color:#754839;font:14px system-ui;line-height:1.8;overflow-wrap:anywhere";
   alert.textContent="学习助手演示页面未能启动："+message+"。来源：tests/fixtures/product-gallery.html。请重新打开本文件，或重新导出。";
   root.replaceChildren(alert);
  };
  const error=event=>{
   if(window.__SJTU_GALLERY__)return;
   const message=event.message||"模块资源加载失败";
   (window.__SJTU_GALLERY_ERRORS__??=[]).push(message);
   fail(message);
  };
  const cleanup=()=>{
   clearTimeout(timer);
   window.removeEventListener("error",error,true);
   window.removeEventListener("unhandledrejection",rejection);
  };
  const rejection=event=>error({message:String(event.reason)});
  window.addEventListener("error",error,true);
  window.addEventListener("unhandledrejection",rejection);
  const timer=setTimeout(()=>{fail("页面启动超时");cleanup();},10000);
  window.addEventListener("unload",cleanup,{once:true});
 }
 const documents={},building=new Set();
 function documentFor(path){
  if(documents[path])return documents[path];
  if(building.has(path))throw new Error("嵌套页面循环："+path);
  building.add(path);
  let html=decode(path).replace(/<base\b[^>]*>/g,"");
  html=html.replace(/<link\b[^>]*>/g,tag=>{const href=tag.match(/href=["']([^"']+)/)?.[1];const target=href?normalize(path,href):null;if(tag.includes('rel="modulepreload"'))return "";if(target&&resources[target]&&target.endsWith(".css"))return "<style>"+style(target)+"</style>";return tag;});
  html=html.replace(/(<script\b[^>]*src=)(["'])([^"']+)\2/g,(full,prefix,quote,value)=>{const target=normalize(path,value);return target&&resources[target]?prefix+quote+resourceUrl(target)+quote:full;});
  html=html.replace(/<iframe\b([^>]*?)src=["']([^"']+)["']([^>]*)>/g,(full,first,value,last)=>{
   const target=normalize(path,value);
   if(!target||!resources[target])return full;
   documentFor(target);
   const hash=value.includes("#")?value.slice(value.indexOf("#")):"";
   return '<iframe '+first+' data-gallery-document="'+target+'" data-gallery-hash="'+hash+'" '+last+'>';
  });
  const guard='<base href="https://sjtu-gallery.invalid/"><script>('+pageGuard.toString()+')();<'+"/script>";
  html=html.replace(/<head(?:\s[^>]*)?>/,"$&"+guard);
  if(path==="tests/fixtures/product-gallery.html"){
   html=html.replace("<head>","<head><script>("+hostStartupGuard.toString()+")();<"+"/script>");
   html=html.replace('<div id="root"></div>','<div id="root"><p role="status" style="margin:24px;font:14px system-ui">正在打开学习助手逐页演示…</p></div>');
  }
  documents[path]=html;building.delete(path);return html;
 }
 for(const path of Object.keys(resources))if(path.endsWith(".html"))documentFor(path);
 window.__SJTU_GALLERY_DOCUMENTS__=documents;
 const main=documents["tests/fixtures/product-gallery.html"];
 document.open();document.write(main);document.close();
}
const excerptIndex=process.argv.indexOf("--local-excerpts");
const excerpts=excerptIndex>=0?JSON.parse(readFileSync(resolve(process.argv[excerptIndex+1]),"utf8")):null;
if(excerpts){
 const allowed=["capturedAt","source","profile","scope","counts","courses","assignments","files","announcements"];
 if(Object.keys(excerpts).some(key=>!allowed.includes(key)))throw new Error("节选只允许课程与资料元数据");
 for(const key of ["courses","assignments","files","announcements"])if(!Array.isArray(excerpts[key])||excerpts[key].length>24)throw new Error("节选数组超出边界："+key);
}
const excerptPayload=JSON.stringify(excerpts).replaceAll("<","\\u003c");
const payload=JSON.stringify(resources).replaceAll("<","\\u003c");
const html='<!doctype html><html lang="zh-CN" data-ui-release="2"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>学习助手 · 38页实际交互演示</title></head><body><script>('+runtime.toString()+')('+payload+','+excerptPayload+');<'+"/script></body></html>";
const target=join(output,"SJTU-页面交互与动效验收.html");
writeFileSync(target,html);
const receipt={html:target,bytes:Buffer.byteLength(html),sha256:createHash("sha256").update(html).digest("hex"),htmlEntries:pages.length,galleryEntries:38,resourceCount:Object.keys(resources).length,sourceRoot:repo,offline:true,localExcerptCounts:excerpts?Object.fromEntries(["courses","assignments","files","announcements"].map(key=>[key,excerpts[key].length])):null};
writeFileSync(join(output,"export-receipt.json"),JSON.stringify(receipt,null,2));
console.log(JSON.stringify(receipt));
