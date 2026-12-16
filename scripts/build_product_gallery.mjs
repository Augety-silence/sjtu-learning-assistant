/** 本机逐页仿真导出。仅构建既有固定仓库，不部署、不替换生产 dist。 */
import {mountScrollShowcase} from "./product_gallery_scroll.mjs";
import {getDownloadContent} from "./product_gallery_download.mjs";
import {getBriefModules,getBriefStyle} from "./product_gallery_brief.mjs";
import {getScrollPlaybackPlan,prepareExperienceScenes} from "./product_gallery_scroll_content.mjs";
import {build} from "../dashboard-web/node_modules/vite/dist/node/index.js";
import {parse} from "../dashboard-web/node_modules/@babel/parser/lib/index.js";
import {readFileSync,writeFileSync,mkdirSync,readdirSync,statSync,mkdtempSync,rmSync,lstatSync,realpathSync} from "node:fs";
import {dirname,resolve,relative,join,extname,isAbsolute} from "node:path";
import {fileURLToPath} from "node:url";
import {createHash} from "node:crypto";
import ts from "../dashboard-web/node_modules/typescript/lib/typescript.js";
import vm from "node:vm";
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
function loadLocalResources(manifest){
 if(!manifest||!manifest.roots||typeof manifest.roots!=="object"||Array.isArray(manifest.roots)||!Array.isArray(manifest.resources)||manifest.resources.length>16)throw new Error("本机资源清单无效或超过16件");
 const extensions={
  ".pdf":["pdf","application/pdf"],
  ".docx":["office","application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
  ".pptx":["office","application/vnd.openxmlformats-officedocument.presentationml.presentation"],
  ".xlsx":["spreadsheet","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
  ".png":["image","image/png"],".jpg":["image","image/jpeg"],".jpeg":["image","image/jpeg"],
  ".md":["text","text/markdown;charset=utf-8"],".txt":["text","text/plain;charset=utf-8"],
 };
 const result={capturedAt:String(manifest.capturedAt||""),source:String(manifest.source||"本机实际文件"),resources:[],errors:[]};
 let total=0;
 const ids=new Set();
 const short=(value,label,limit=240)=>{if(typeof value!=="string"||!value.trim()||value.length>limit)throw new Error("资源字段无效："+label);return value;};
 for(const item of manifest.resources){
  const id=short(item.id,"id",80);
  if(ids.has(id))throw new Error("本机资源id重复："+id);
  ids.add(id);
  const path=short(item.relativePath,"relativePath",1000);
  const parts=path.split(/[\\/]/);
  if(isAbsolute(path)||parts.some(part=>!part||part===".."||part.startsWith(".")||part.startsWith("~$")||/^(?:id_rsa|id_ed25519|credentials|keychain)$/i.test(part)))throw new Error("本机资源路径必须位于授权目录内");
  const extension=extname(path).toLowerCase();
  if(!extensions[extension])throw new Error("不支持本机资源类型："+extension);
  const rootPath=manifest.roots[item.root];
  if(typeof rootPath!=="string"||!isAbsolute(rootPath))throw new Error("资源未指定授权根目录："+id);
  const name=short(item.name||parts.at(-1),"name");
  const course=short(item.course||"本机资料","course");
  try{
   const canonicalRoot=realpathSync(rootPath);
   let file=canonicalRoot;
   for(const part of parts){file=join(file,part);if(lstatSync(file).isSymbolicLink())throw new Error("资源路径含符号链接");}
   const info=statSync(file);
   if(!info.isFile())throw new Error("资源不是普通文件");
   if(info.size>8*1024*1024)throw new Error("单件资源超过8MB");
   if(total+info.size>24*1024*1024)throw new Error("资源总量超过24MB");
   const bytes=readFileSync(file);
   if(bytes.length!==info.size)throw new Error("资源读取时发生变化，请重试导出");
   if(extension===".pdf"&&!bytes.subarray(0,5).equals(Buffer.from("%PDF-")))throw new Error("PDF文件头无效");
   if([".docx",".pptx",".xlsx"].includes(extension)&&bytes.subarray(0,2).toString()!=="PK")throw new Error("Office文件头无效");
   const sha256=createHash("sha256").update(bytes).digest("hex");
   const [kind,mime]=extensions[extension];
   const resource={id,name,course,relativePath:path,kind,mime,bytes:bytes.length,sha256,modifiedAt:info.mtime.toISOString(),dataUrl:"data:"+mime+";base64,"+bytes.toString("base64")};
   const derived=item.text!==undefined||item.searchPages!==undefined||item.sheets!==undefined;
   if(derived&&item.textSourceSha256!==sha256)throw new Error("正文或表格摘录与实际文件校验值不一致，请重新提取");
   if(kind==="text")resource.text=bytes.toString("utf8").slice(0,200000);
   else if(item.text!==undefined){if(typeof item.text!=="string"||item.text.length>24000)throw new Error("资源正文摘录超出边界");resource.text=item.text;}
   if(item.pageCount!==undefined){if(!Number.isInteger(item.pageCount)||item.pageCount<1||item.pageCount>10000)throw new Error("资源页数无效");resource.pageCount=item.pageCount;}
   if(item.searchPages!==undefined){
    if(!Array.isArray(item.searchPages)||item.searchPages.length>64||item.searchPages.some(page=>!Number.isInteger(page.page)||page.page<1||typeof page.text!=="string"||page.text.length>24000))throw new Error("资源搜索页无效");
    resource.searchPages=item.searchPages.map(page=>({page:page.page,text:page.text}));
   }
   if(item.sheets!==undefined){
    if(kind!=="spreadsheet"||!Array.isArray(item.sheets)||item.sheets.length>6||item.sheets.some(sheet=>typeof sheet.name!=="string"||!Array.isArray(sheet.rows)||sheet.rows.length>60||sheet.rows.some(row=>!Array.isArray(row)||row.length>20||row.some(cell=>typeof cell!=="string"||cell.length>2000))))throw new Error("本机工作表摘录超出边界");
    resource.sheets=item.sheets;
   }
   total+=bytes.length;
   result.resources.push(resource);
  }catch(error){
   // 路径不写进产物错误；宿主在预览区域展示资源名称与可重试原因。
   const message=error?.code==="ENOENT"?"本机文件不存在或已移走，请重新选择资源后导出":error?.code==="EACCES"?"本机文件无法读取，请确认文件可访问后重试":String(error.message||"本机资源读取失败");
   result.errors.push({id,name,message});
  }
 }
 return result;
}

function runtime(resources,excerpts=null,localResources=null,scrollMount=null,scrollModules=null,scrollPlan=null,scrollStyle=null,shuiyuanExcerpts=null){
 window.__SJTU_SCROLL_SHOWCASE_ENABLED__=Boolean(scrollMount);
 window.__SJTU_LOCAL_EXCERPTS__=excerpts;
 window.__SJTU_LOCAL_RESOURCES__=localResources;
 window.__SJTU_SHUIYUAN_EXCERPTS__=shuiyuanExcerpts;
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
  // 演示壳按屏滚动；生产组件的自主滚动只留在各自iframe内部。
  if(window.top.__SJTU_SCROLL_SHOWCASE_ENABLED__){
   const scroll=window.Element?.prototype.scrollIntoView;
   if(scroll)window.Element.prototype.scrollIntoView=function(options){
    const settings=options&&typeof options==="object"?options:{block:options===false?"end":"start"};
    return scroll.call(this,{...settings,container:"nearest"});
   };
   const focus=window.HTMLElement?.prototype.focus;
   if(focus)window.HTMLElement.prototype.focus=function(options){return focus.call(this,{...options,preventScroll:true});};
  }
  window.__SJTU_LOCAL_EXCERPTS__=window.top.__SJTU_LOCAL_EXCERPTS__||null;
  window.__SJTU_LOCAL_RESOURCES__=window.top.__SJTU_LOCAL_RESOURCES__||null;
  window.__SJTU_SHUIYUAN_EXCERPTS__=window.top.__SJTU_SHUIYUAN_EXCERPTS__||null;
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
 if(scrollMount)scrollMount(scrollModules,scrollPlan,scrollStyle);
}
function galleryInventory(excerpts, localResources,shuiyuanExcerpts=null){
 const directory=join(root,"src/ui/product");
 const allowed=new Set(["productGalleryScenes.ts","systemGalleryScenes.ts","workflowGalleryScenes.ts","galleryResourceScenes.ts","academicGalleryScenes.ts","galleryLocalResources.ts","localExcerptPreview.ts","communityPreview.ts"]);
 const previewWindow={__SJTU_LOCAL_EXCERPTS__:excerpts,__SJTU_LOCAL_RESOURCES__:localResources,__SJTU_SHUIYUAN_EXCERPTS__:shuiyuanExcerpts};
 previewWindow.top=previewWindow;
 const cache=new Map();
 function load(name){
  const filename=name.replace(/^\.\//,"")+".ts";
  if(!allowed.has(filename))throw new Error("目录模型包含非展示模块："+name);
  if(cache.has(filename))return cache.get(filename).exports;
  const module={exports:{}};cache.set(filename,module);
  const source=readFileSync(join(directory,filename),"utf8");
  const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
  vm.runInNewContext(code,{module,exports:module.exports,require:load,window:previewWindow},{timeout:1000});
  return module.exports;
 }
 return load("./productGalleryScenes").galleryScenes.map(scene=>({id:scene.id,steps:scene.steps.length}));
}
const excerptIndex=process.argv.indexOf("--local-excerpts");
const excerpts=excerptIndex>=0?JSON.parse(readFileSync(resolve(process.argv[excerptIndex+1]),"utf8")):null;
if(excerpts){
 const allowed=["capturedAt","source","profile","scope","counts","courses","assignments","files","announcements"];
 if(Object.keys(excerpts).some(key=>!allowed.includes(key)))throw new Error("节选只允许课程与资料元数据");
 for(const key of ["courses","assignments","files","announcements"])if(!Array.isArray(excerpts[key])||excerpts[key].length>24)throw new Error("节选数组超出边界："+key);
}
function loadShuiyuanExcerpts(path){
 const bytes=readFileSync(path);
 if(bytes.length>128*1024)throw new Error("水源节选超过128KB");
 const data=JSON.parse(bytes.toString("utf8"));
 if(data?.ok!==true||typeof data.capturedAt!=="string"||typeof data.query!=="string"||!Array.isArray(data.topics)||data.topics.length>12||!Array.isArray(data.reads)||data.reads.length>12)throw new Error("水源节选结构无效");
 for(const read of data.reads)if(!Number.isInteger(read?.topic?.topic_id)||!Array.isArray(read.posts)||read.posts.length>24||read.posts.some(post=>!Number.isInteger(post.post_number)||typeof post.text!=="string"||post.text.length>24000))throw new Error("水源帖子节选与主题不匹配或超出边界");
 return data;
}
const shuiyuanIndex=process.argv.indexOf("--shuiyuan-excerpts");
if(shuiyuanIndex>=0&&!process.argv[shuiyuanIndex+1])throw new Error("--shuiyuan-excerpts需要节选路径");
const shuiyuanExcerpts=shuiyuanIndex>=0?loadShuiyuanExcerpts(resolve(process.argv[shuiyuanIndex+1])):null;
const localResourcesIndex=process.argv.indexOf("--local-resources");
if(localResourcesIndex>=0&&!process.argv[localResourcesIndex+1])throw new Error("--local-resources需要清单路径");
const localResources=localResourcesIndex>=0?loadLocalResources(JSON.parse(readFileSync(resolve(process.argv[localResourcesIndex+1]),"utf8"))):null;
const inventory=galleryInventory(excerpts,localResources,shuiyuanExcerpts);
const localResourcePayload=JSON.stringify(localResources).replaceAll("<","\\u003c");
const excerptPayload=JSON.stringify(excerpts).replaceAll("<","\\u003c");
const payload=JSON.stringify(resources).replaceAll("<","\\u003c");
const scrollMode=process.argv.includes("--scroll");
const briefModules="(function(scenes){("+prepareExperienceScenes.toString()+")(scenes);return ("+getBriefModules.toString()+")(scenes);})";
const scrollMount="(function(modules,plan,style){return ("+mountScrollShowcase.toString()+")(modules,plan,style,("+getDownloadContent.toString()+"));})";
const scrollArguments=scrollMode?","+scrollMount+","+briefModules+",("+getScrollPlaybackPlan.toString()+"),("+getBriefStyle.toString()+")":",null,null,null,null";
const html='<!doctype html><html lang="zh-CN" data-ui-release="2"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>学习助手 · 全功能交互演示</title></head><body><script>('+runtime.toString()+')('+payload+','+excerptPayload+','+localResourcePayload+scrollArguments+","+JSON.stringify(shuiyuanExcerpts).replaceAll("<","\\u003c")+');<'+"/script></body></html>";
const target=join(output,scrollMode?"SJTU-纵向功能演示.html":"SJTU-页面交互与动效验收.html");
writeFileSync(target,html);
const receipt={shuiyuanExcerpt:shuiyuanExcerpts?{capturedAt:shuiyuanExcerpts.capturedAt,query:shuiyuanExcerpts.query,topics:shuiyuanExcerpts.topics.length,posts:shuiyuanExcerpts.reads.reduce((sum,read)=>sum+read.posts.length,0)}:null,mode:scrollMode?"scroll":"gallery",html:target,bytes:Buffer.byteLength(html),sha256:createHash("sha256").update(html).digest("hex"),htmlEntries:pages.length,galleryEntries:inventory.length,gallerySteps:inventory.reduce((sum,scene)=>sum+scene.steps,0),galleryIds:inventory.map(scene=>scene.id),resourceCount:Object.keys(resources).length,sourceRoot:repo,offline:true,localResourceCount:localResources?.resources.length||0,localResourceBytes:localResources?.resources.reduce((sum,item)=>sum+item.bytes,0)||0,localResourceErrors:localResources?.errors||[],localExcerptCounts:excerpts?Object.fromEntries(["courses","assignments","files","announcements"].map(key=>[key,excerpts[key].length])):null};
writeFileSync(join(output,"export-receipt.json"),JSON.stringify(receipt,null,2));
console.log(JSON.stringify(receipt));
