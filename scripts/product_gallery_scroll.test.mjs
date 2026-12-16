import test from "node:test";
import assert from "node:assert/strict";
import {JSDOM} from "jsdom";
import {getScrollModules, mountScrollShowcase} from "./product_gallery_scroll.mjs";
import {getScrollPlaybackPlan} from "./product_gallery_scroll_content.mjs";
import {getScrollShowcaseStyle} from "./product_gallery_scroll_style.mjs";
import {readFileSync} from "node:fs";
import vm from "node:vm";
import {getDownloadContent} from "./product_gallery_download.mjs";

const ids = ["product-overview","product-calendar-connect","product-materials","resource-real-ppt","resource-real-doc","product-knowledge","fixture-content-search","system-assignment-file","system-mail-send","workflow-cloud-share","workflow-cloud-backup","workflow-media-results","system-ai-artworks","system-ai-community-sidebar","system-ai-mcp","system-settings-general","fixture-ui-hardening","fixture-v2-matrix"];
const scenes = ids.map(id => ({id,name:id,steps:[{label:"展示结果"}]}));
test("滚动宿主内生产组件自主滚动和聚焦也不穿透iframe，普通演示不改",()=>{
 const script=readFileSync(new URL('./build_product_gallery.mjs',import.meta.url),'utf8');
 const guard=script.slice(script.indexOf('function pageGuard(){'),script.indexOf('\n function hostStartupGuard'));
 for(const enabled of [true,false]){
  const calls=[];
  class Element {scrollIntoView(options){calls.push({kind:'scroll',options});}}
  class HTMLElement extends Element {focus(options){calls.push({kind:'focus',options});}}
  const child={Element,HTMLElement,top:{__SJTU_SCROLL_SHOWCASE_ENABLED__:enabled}};
  vm.runInNewContext(guard+';pageGuard();',{window:child});
  const target=new HTMLElement();target.scrollIntoView({block:'end',behavior:'smooth'});target.focus();
  assert.equal(calls[0].options.container,enabled?'nearest':undefined);
  assert.equal(calls[1].options?.preventScroll,enabled?true:undefined);
 }
});
test("全部入口按模块唯一归属，六件本机文件可复用同一资源入口", () => {
  const modules = getScrollModules(scenes);
  assert.equal(modules.length,13);
  const assigned = modules.flatMap(module=>module.scenes.map(scene=>scene.id));
  assert.equal(assigned.length,ids.length);
  assert.deepEqual(new Set(assigned),new Set(ids));
  assert.equal(new Set(assigned).size,assigned.length);
  assert.equal(modules.find(module=>module.id==="calendar").scene,"product-calendar-connect");
  assert.equal(modules.find(module=>module.id==="assistant").scene,"system-ai-artworks");
  assert.equal(modules.find(module=>module.id==="resources").scenes.length,2);
});

const sleep = ms => new Promise(resolve=>setTimeout(resolve,ms));
async function fixture({reduce=false,holdRun=false,loading=false,startupDelayed=false,landing=false}={}) {
  const dom = new JSDOM('<html><head></head><body><div id="root"><div class="gallery-stage"><iframe class="gallery-frame" data-ready="true"></iframe></div></div></body></html>', {url:"file:///private/tmp/test.html",runScripts:"outside-only",pretendToBeVisual:true});
  const w=dom.window;
  w.innerHeight=1000;
  w.matchMedia=()=>({matches:reduce});
  const listeners=new Map(), addListener=w.addEventListener.bind(w), removeListener=w.removeEventListener.bind(w);
  w.addEventListener=(name,listener,options)=>{if(!listeners.has(name))listeners.set(name,new Set());listeners.get(name).add(listener);addListener(name,listener,options);};
  w.removeEventListener=(name,listener,options)=>{listeners.get(name)?.delete(listener);removeListener(name,listener,options);};
  let resizeObserved;
  w.ResizeObserver=class{constructor(callback){resizeObserved=callback;}observe(){}disconnect(){this.disconnected=true;}};
  let io, selected=ids[0], ready=!loading, runResolve, runCalls=0, paused=0;
  const selectedCalls=[],scrolled=[];
  let visible=landing?"welcome":"overview",positionShift=0;
  w.IntersectionObserver=class{constructor(callback){io=callback;}observe(){}disconnect(){}};
  w.Element.prototype.getBoundingClientRect=function(){if(this.classList.contains("story-header"))return {height:72};if(this.classList.contains("story-landing"))return {top:visible==="welcome"?72:-10000,bottom:visible==="welcome"?1000:-9000};if(this.classList.contains("story-footer"))return {top:visible==="story-end"?72:10000};const id=this.closest(".story-page")?.id;const top=id===visible?120+positionShift:10000;return {left:420,top,right:1060,bottom:top+396,width:640,height:396};};
  w.Element.prototype.scrollTo=function(options){this.scrollTop=options.top||0;this.scrollLeft=options.left||0;};
  w.Element.prototype.scrollIntoView=function(options){scrolled.push({id:this.id,options});};
  w.__SJTU_LOCAL_EXCERPTS__={courses:[{name:"真实课程名"}],assignments:[],files:[],capturedAt:"2026-12-09"};
  const galleryApi={scenes,select:(id,options)=>{selected=id;selectedCalls.push({id,options});},pause:()=>{paused++;},snapshot:()=>({id:selected,ready,steps:[],host:{errors:[]}}),run:()=>{runCalls++;return holdRun?new Promise(resolve=>{runResolve=resolve;}):Promise.resolve([{label:"展示结果",status:"passed",after:"新增结果"}]);}};
  if (!startupDelayed) w.__SJTU_GALLERY__=galleryApi;
  w.eval("("+mountScrollShowcase.toString()+")("+getScrollModules.toString()+","+getScrollPlaybackPlan.toString()+","+getScrollShowcaseStyle.toString()+(landing?",("+getDownloadContent.toString()+")":"")+")");
  const notify=id=>{visible=id;io([]);};
  await sleep(100);
  return {start:()=>{w.__SJTU_GALLERY__=galleryApi;},shift:value=>{positionShift=value;},geometry:id=>{visible=id;},resizeObserved:()=>resizeObserved?.([]),listeners:name=>listeners.get(name)?.size||0,w,dom,notify,selectedCalls,scrolled,ready:()=>{ready=true;},resolve:rows=>runResolve(rows),calls:()=>({runCalls,paused}),cleanup:()=>{w.__SJTU_SCROLL_SHOWCASE__?.cleanup();dom.window.close();}};
}
test("进入模块只挂载一个生产预览，等比640×396且不抢用户滚动", async()=>{
  const f=await fixture({reduce:true});
  try {
    assert.equal(f.w.document.querySelectorAll("iframe.gallery-frame").length,1);
    assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,"overview");
    assert.equal(f.w.document.querySelector(".story-live").style.width,"640px");
    assert.equal(f.w.document.querySelector("#root").style.transform,"scale(0.5)");
    assert.deepEqual(JSON.parse(JSON.stringify(f.selectedCalls[0])),{id:"product-overview",options:{reveal:false}});
    assert.equal(f.scrolled.length,0);
    assert.equal(f.w.document.querySelector(".story-local"),null);
    assert.equal(f.w.getComputedStyle(f.w.document.querySelector("#root")).height,"792px");
    assert.equal(f.w.document.querySelector(".story-menu").open,false);
  } finally {f.cleanup();}
});
test("页面未就绪时没有自动点击，就绪后才开始",async()=>{
  const f=await fixture({loading:true});
  try {
    await sleep(700);assert.equal(f.calls().runCalls,0);
    assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().status,"loading");
    f.ready();await sleep(750);
    assert.equal(f.calls().runCalls,1);
    assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().status,"complete");
    assert.equal(f.w.document.querySelector("#overview .story-flow"),null);
  } finally {f.cleanup();}
});
test("快速经过多个模块后只有最后一页播放，离开取消未到点击",async()=>{
  const f=await fixture();
  try {
    f.notify("calendar");f.notify("materials");f.notify("calendar");
    await sleep(750);
    assert.equal(f.calls().runCalls,1);
    assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,"calendar");
    f.notify("none");await sleep(700);
    assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,null);
    assert.equal(f.calls().runCalls,1);
    assert.equal(f.w.document.querySelector(".story-live").hidden,true);
  } finally {f.cleanup();}
});
test("旧播放返回结果不会覆盖新模块，失败按步骤显示",async()=>{
  const f=await fixture({holdRun:true});
  try {
    await sleep(700);assert.equal(f.calls().runCalls,1);
    f.notify("calendar");
    f.resolve([{label:"旧失败",status:"failed"}]);await sleep(100);
    assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,"calendar");
    assert.notEqual(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().status,"failed");
    await sleep(650);
    f.resolve([{label:"当前失败",status:"failed",detail:"资源未加载"}]);await sleep(30);
    assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().status,"failed");
    assert.ok(f.w.document.querySelector("#calendar [role=alert]").textContent.includes("资源未加载"));
  } finally {f.cleanup();}
});




test("初始手动激活未就绪时旧页面不能点击",async()=>{
  const f=await fixture({reduce:true,loading:true});
  try {
    assert.equal(f.w.document.querySelector(".story-live").inert,true);
    f.ready();await sleep(200);
    assert.equal(f.w.document.querySelector(".story-live").inert,false);
    assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().previewDocumentReady,true);
  } finally {f.cleanup();}
});


test("首屏讲清产品定位并保留开始/末尾体验入口，标题显式换行且没有装饰纹理",async()=>{
 const f=await fixture({reduce:true});
 try {
  const first=f.w.document.querySelector("#overview h1");
  assert.equal(first.getAttribute("aria-label"),"上海交通大学\n学习助手");
  assert.equal(first.querySelectorAll("br").length,1);
  assert.equal(first.textContent,"上海交通大学学习助手");
  assert.ok(f.w.document.querySelector("#overview .story-next").textContent.includes("开始体验"));
  assert.equal(f.w.document.querySelector("canvas.story-texture"),null);
  f.w.document.querySelector(".story-end-action").click();
  assert.equal(f.scrolled.at(-1).id,"overview");
 }finally{f.cleanup();}
});


test("最新交互要求：删除播放控件，保留页码定位和预览内失败原因",async()=>{
 const f=await fixture({reduce:true});
 try{
  assert.equal(f.w.document.querySelectorAll('.story-controls,.story-progress,.story-flow,.story-close').length,0);
  assert.equal(f.w.document.querySelector('.story-position').textContent,'01 / 13');
  f.w.document.querySelector('.story-page-next').click();
  assert.equal(f.scrolled.at(-1).id,'settings');
  assert.equal(f.scrolled.at(-1).options.behavior,'instant');
 }finally{f.cleanup();}
});


test("暂停与卸载取消未来播放，减少动态效果保持直接可操作",async()=>{
 const f=await fixture({reduce:true});
 try{
  for(let i=0;i<10;i++)f.notify("overview");
  assert.equal(f.selectedCalls.length,1);
  assert.equal(f.w.document.querySelector('.story-live').inert,false);
  assert.equal(f.w.document.querySelector('.story-live').dataset.manual,'true');
  f.w.__SJTU_SCROLL_SHOWCASE__.pause();await sleep(700);
  assert.equal(f.calls().runCalls,0);
  f.w.__SJTU_SCROLL_SHOWCASE__.select('calendar','product-calendar-connect');
  f.w.__SJTU_SCROLL_SHOWCASE__.cleanup();await sleep(750);
  assert.equal(f.calls().runCalls,0);
 }finally{f.cleanup();}
});

test("键盘翻页有定位，输入区域按键不触发外层导航",async()=>{
 const f=await fixture();
 try{
  f.w.document.body.dispatchEvent(new f.w.KeyboardEvent('keydown',{key:'PageDown',bubbles:true}));
  assert.equal(f.scrolled.at(-1).id,'settings');
  assert.equal(f.scrolled.at(-1).options.behavior,'smooth');
  const input=f.w.document.createElement('input');f.w.document.body.append(input);
  const count=f.scrolled.length;input.dispatchEvent(new f.w.KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}));
  assert.equal(f.scrolled.length,count);
 }finally{f.cleanup();}
});


test("减少动态效果下直接到页尾仍能上一页返回MCP",async()=>{
 const f=await fixture({reduce:true});
 try{
  assert.equal(f.w.document.querySelector('.story-page-prev').disabled,true);
  f.notify('story-end');
  assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,null);
  assert.equal(f.w.document.querySelector('.story-page-prev').disabled,false);
  f.w.document.querySelector('.story-page-prev').click();
  assert.equal(f.scrolled.at(-1).id,'mcp');
 }finally{f.cleanup();}
});


test("窗口只改变高度时预览重新贴齐槽位，连续翻页沿目标递进",async()=>{
 const f=await fixture();
 try{
  f.shift(40);f.w.dispatchEvent(new f.w.Event('resize'));await sleep(60);
  assert.equal(f.w.document.querySelector('.story-live').style.top,'160px');
  f.w.document.querySelector('.story-page-next').click();
  f.w.document.querySelector('.story-page-next').click();
  assert.deepEqual(f.scrolled.slice(-2).map(row=>row.id),['settings','calendar']);
 }finally{f.cleanup();}
});


test("功能目录Escape关闭并把键盘焦点归还入口，后续翻页仍可用",async()=>{
 const f=await fixture({reduce:true});
 try {
  const menu=f.w.document.querySelector('.story-menu'), summary=menu.querySelector('summary');
  menu.open=true;const link=menu.querySelector('a');link.focus();
  link.dispatchEvent(new f.w.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));
  assert.equal(menu.open,false);
  assert.equal(f.w.document.activeElement,summary);
  f.w.document.querySelector('.story-page-next').click();
  assert.equal(f.scrolled.at(-1).id,'settings');
 }finally{f.cleanup();}
});
test("目录外点击关闭，内部点击仍导航且焦点归还，无滚动抢占",async()=>{
 const f=await fixture({reduce:true});
 try {
  const menu=f.w.document.querySelector('.story-menu');menu.open=true;
  f.w.document.querySelector('#overview h1').dispatchEvent(new f.w.MouseEvent('pointerdown',{bubbles:true}));
  assert.equal(menu.open,false);
  menu.open=true;const link=menu.querySelector('a[href="#calendar"]');
  link.dispatchEvent(new f.w.MouseEvent('pointerdown',{bubbles:true}));assert.equal(menu.open,true);
  link.click();assert.equal(menu.open,false);assert.equal(f.scrolled.at(-1).id,'calendar');
  assert.equal(f.w.document.activeElement,menu.querySelector('summary'));
 }finally{f.cleanup();}
});
test("卸载后不再拦截目录外点击或Escape",async()=>{
 const f=await fixture({reduce:true});
 try {
  const menu=f.w.document.querySelector('.story-menu');f.w.__SJTU_SCROLL_SHOWCASE__.cleanup();menu.open=true;
  f.w.document.body.dispatchEvent(new f.w.MouseEvent('pointerdown',{bubbles:true}));
  f.w.document.body.dispatchEvent(new f.w.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));
  assert.equal(menu.open,true);
 }finally{f.cleanup();}
});


test("API未就绪的空内容不参与吸附，完整模块创建后才启用整页定位",async()=>{
 const f=await fixture({reduce:true,startupDelayed:true});
 try {
  const html=f.w.document.documentElement;
  assert.equal(f.w.document.querySelectorAll('.story-page').length,0);
  assert.notEqual(f.w.getComputedStyle(html).scrollSnapType,'y mandatory');
  f.start();await sleep(200);
  assert.equal(f.w.document.querySelectorAll('.story-page').length,13);
  assert.equal(f.w.getComputedStyle(html).scrollSnapType,'y mandatory');
  assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,'overview');
 }finally{f.cleanup();}
});


test("窗口缩窄后保留当前设置模块，滚轮意图仍允许切页且卸载解除监听",async()=>{
 const f=await fixture({reduce:true});
 try{
  f.notify("settings");
  assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,"settings");
  const selections=f.selectedCalls.length;
  f.geometry("mcp");f.w.innerWidth=600;f.w.innerHeight=760;
  f.w.dispatchEvent(new f.w.Event("resize"));
  await sleep(60);f.resizeObserved();
  assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,"settings");
  assert.equal(f.selectedCalls.length,selections);
  assert.equal(f.scrolled.at(-1).id,"settings");
  f.notify("mcp");
  assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,"settings");
  f.w.dispatchEvent(new f.w.WheelEvent("wheel",{deltaY:160}));
  f.notify("mcp");
  assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,"mcp");
  assert.equal(f.listeners("resize"),1);
  f.w.__SJTU_SCROLL_SHOWCASE__.cleanup();
  for(const name of ["scroll","resize","wheel","touchstart","pagehide"])assert.equal(f.listeners(name),0,name);
 }finally{f.cleanup();}
});

test("ResizeObserver先报告窗口几何变化时也先锁当前模块，首次观察不抢滚动",async()=>{
 const f=await fixture({reduce:true});
 try{
  f.resizeObserved();
  assert.equal(f.scrolled.length,0);
  f.notify("settings");
  const selections=f.selectedCalls.length;
  f.geometry("mcp");f.w.innerWidth=600;f.w.innerHeight=760;
  f.resizeObserved();
  await sleep(60);
  assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,"settings");
  assert.equal(f.selectedCalls.length,selections);
  assert.equal(f.scrolled.at(-1).id,"settings");
 }finally{f.cleanup();}
});

test("首屏为介绍和真实下载渠道，未进入功能时不播放", async()=>{
 const f=await fixture({landing:true});try {
  const s=f.w.__SJTU_SCROLL_SHOWCASE__.snapshot();assert.equal(s.page,"welcome");assert.equal(s.active,null);assert.equal(s.totalPages,15);assert.equal(f.selectedCalls.length,0);
  assert.equal(f.w.document.querySelector(".story-live").hidden,true);
  assert.equal(f.w.document.querySelector(".story-position").textContent,"01 / 15");
  for(const id of ["welcome","story-end"]){const node=f.w.document.getElementById(id);assert.equal(node.querySelectorAll(".download-primary").length,2);assert.equal(node.querySelectorAll('.download-primary[href*="/releases/download/v2.1.4/"]').length,2);}
  assert.equal(f.w.document.querySelectorAll("h1").length,1);await sleep(700);assert.equal(f.calls().runCalls,0);
 }finally {f.cleanup();}
});
test("首尾页参与上下翻页，进入功能和退出时暂停单实例", async()=>{
 const f=await fixture({landing:true,reduce:true});try {
  f.w.document.querySelector(".story-page-next").click();assert.equal(f.scrolled.at(-1).id,"overview");
  f.shift(-48);f.geometry("overview");f.notify("overview");await sleep(150);assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,"overview");assert.equal(f.w.document.querySelector(".story-position").textContent,"02 / 15");
  f.w.document.querySelector(".story-page-prev").click();assert.equal(f.scrolled.at(-1).id,"welcome");f.notify("welcome");assert.equal(f.w.__SJTU_SCROLL_SHOWCASE__.snapshot().active,null);assert.equal(f.w.document.querySelector(".story-live").hidden,true);
  f.w.__SJTU_SCROLL_SHOWCASE__.navigate("story-end");f.notify("story-end");assert.equal(f.w.document.querySelector(".story-position").textContent,"15 / 15");f.w.document.querySelector(".story-page-prev").click();assert.equal(f.scrolled.at(-1).id,"mcp");
 }finally {f.cleanup();}
});
test("下载页无需等待应用预览启动，目录可直达首尾", async()=>{
 const f=await fixture({landing:true,startupDelayed:true});try {
  assert.equal(f.w.document.querySelectorAll("#welcome .download-primary").length,2);assert.equal(f.w.document.querySelector(".story-live").hidden,true);
  f.start();await sleep(150);
  const links=f.w.document.querySelectorAll('.story-nav a[href="#welcome"],.story-nav a[href="#story-end"]');assert.equal(links.length,2);links[1].click();assert.equal(f.scrolled.at(-1).id,"story-end");
 }finally {f.cleanup();}
});
