import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from '../dashboard-web/node_modules/jsdom/lib/api.js';
import {mountExperienceShowcase} from './product_gallery_experience.mjs';
import {getScrollModules,getScrollPlaybackPlan,getExperienceJourneys,getExperienceMetadata} from './product_gallery_scroll_content.mjs';
import {getScrollShowcaseStyle} from './product_gallery_scroll_style.mjs';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ids=['product-overview','product-loading','system-settings-ai','product-calendar-connect','product-materials','resource-real-file','product-knowledge','system-assignment-file','system-mail-send','workflow-cloud-share','workflow-media-results','system-ai-artworks','system-ai-community-sidebar','system-ai-mcp'];
async function fixture({loading=false,hold=false,reuseInitial=false}={}){
 const dom=new JSDOM('<html><head></head><body><div id="root"><div class="gallery-stage"><iframe class="gallery-frame" data-ready="true"></iframe></div></div></body></html>',{url:'https://local.test/experience',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window;w.ResizeObserver=class{observe(){}disconnect(){}};w.matchMedia=()=>({matches:false});
 let selected=reuseInitial?'product-overview':null,ready=!loading,selectCalls=0,runCalls=0,resolve,paused=0;
 const scenes=ids.map(id=>({id,name:id==='product-materials'?'打开课程讲义':id,description:'可亲自操作',steps:[{kind:'observe',label:'完成任务',text:'结果'}]}));
 w.__SJTU_GALLERY__={scenes,select:id=>{selected=id;selectCalls++;},pause:()=>{paused++;},snapshot:()=>({id:selected,ready,steps:[]}),run:()=>{runCalls++;return hold?new Promise(r=>resolve=r):Promise.resolve([{status:'passed',label:'完成任务'}]);}};
 w.eval(`(${mountExperienceShowcase.toString()})(${getScrollModules.toString()},${getScrollPlaybackPlan.toString()},${getScrollShowcaseStyle.toString()},${getExperienceJourneys.toString()},${getExperienceMetadata.toString()})`);
 await sleep(100);
 return {w,dom,api:w.__SJTU_EXPERIENCE__,calls:()=>({selectCalls,runCalls,paused}),ready:()=>ready=true,resolve:rows=>resolve(rows),cleanup:()=>{w.__SJTU_EXPERIENCE__.cleanup();dom.window.close();}};
}
test('初次即为自由探索，全部入口可选，无自动点击，生产窗口仅一个',async()=>{
 const f=await fixture();try{assert.equal(f.api.snapshot().status,'ready');assert.equal(f.calls().runCalls,0);assert.equal(f.api.modules.flatMap(m=>m.scenes).length,ids.length);assert.equal(f.api.snapshot().instances,1);assert.equal(f.w.document.querySelector('.lab-live').inert,false);}finally{f.cleanup();}
});
test('搜索全部子流程和空结果恢复，选择非默认入口真实调用生产select',async()=>{
 const f=await fixture();try{
  const input=f.w.document.querySelector('.lab-search input');input.value='讲义';input.dispatchEvent(new f.w.Event('input'));assert.equal(f.w.document.querySelectorAll('.lab-directory-content [data-scene]').length,1);
  f.w.document.querySelector('.lab-directory-content [data-scene]').click();await sleep(100);assert.equal(f.api.snapshot().scene,'product-materials');
  input.value='不存在';input.dispatchEvent(new f.w.Event('input'));assert.match(f.w.document.querySelector('.lab-directory-content').textContent,/没有匹配入口/);f.w.document.querySelector('.lab-directory-content button').click();assert.equal(input.value,'');
 }finally{f.cleanup();}
});
test('切换模式、外观和布局保留iframe与场景，不重置用户操作',async()=>{
 const f=await fixture();try{
  const frame=f.w.document.querySelector('iframe'),calls=f.calls().selectCalls;
  f.w.document.querySelector('[data-mode="journeys"]').click();f.w.document.querySelector('[data-action="theme"]').click();f.w.document.querySelector('[data-action="layout"]').click();
  assert.equal(f.calls().selectCalls,calls);assert.equal(f.w.document.querySelector('iframe'),frame);assert.equal(f.api.snapshot().theme,'dark');assert.equal(f.api.snapshot().expanded,true);
 }finally{f.cleanup();}
});
test('当前流程再次选择保留，明确重置才重新挂载；未就绪不点击',async()=>{
 const f=await fixture({loading:true});try{
  f.w.document.querySelector('[data-action="play"]').click();assert.equal(f.calls().runCalls,0);assert.equal(f.w.document.querySelector('.lab-live').inert,true);assert.equal(f.w.document.querySelector('.lab-live').hidden,false,'准备阶段必须参与布局，生产App以实际宽度核验就绪');
  f.api.select('overview');assert.equal(f.calls().selectCalls,1);f.ready();await sleep(200);assert.equal(f.api.snapshot().status,'ready');
  f.w.document.querySelector('[data-action="reset"]').click();await sleep(100);assert.equal(f.calls().selectCalls,2);
 }finally{f.cleanup();}
});
test('手动接管停止自动流程，旧异步结果不能覆盖新场景',async()=>{
 const f=await fixture({hold:true});try{
  f.w.document.querySelector('[data-action="play"]').click();await sleep(20);assert.equal(f.api.snapshot().status,'playing');
  f.w.document.querySelector('[data-action="manual"]').click();assert.equal(f.api.snapshot().status,'paused');f.api.select('materials');await sleep(100);
  f.resolve([{label:'旧任务',status:'failed'}]);await sleep(20);assert.equal(f.api.snapshot().active,'materials');assert.equal(f.api.snapshot().status,'ready');
 }finally{f.cleanup();}
});
test('收藏与自定义路线可改写、排序和移除，不影响预览实例',async()=>{
 const f=await fixture();try{
  f.w.document.querySelector('[data-action="favorite"]').click();assert.deepEqual(Array.from(f.api.snapshot().favorites),['product-overview']);
  f.w.document.querySelector('[data-action="add-route"]').click();assert.equal(f.api.snapshot().route.length,1);f.api.select('materials');await sleep(100);f.w.document.querySelector('[data-action="add-route"]').click();
  const input=f.w.document.querySelector('[aria-label="任务说明 2"]');input.value='整理三个问题';input.dispatchEvent(new f.w.Event('change'));assert.equal(f.api.snapshot().route[1].task,'整理三个问题');
  f.w.document.querySelectorAll('.lab-route-row')[1].querySelectorAll('button')[1].click();assert.equal(f.api.snapshot().route[0].task,'整理三个问题');
  f.w.document.querySelectorAll('.lab-route-row')[0].querySelectorAll('button')[2].click();assert.equal(f.api.snapshot().route.length,1);assert.equal(f.api.snapshot().instances,1);
 }finally{f.cleanup();}
});
test('学习场景任务可手动标记，失败保留真实原因与可重试入口',async()=>{
 const f=await fixture({hold:true});try{
  f.api.setMode('journeys');assert.equal(f.w.document.querySelectorAll('.lab-directory-content .lab-scene-item').length,5);f.w.document.querySelector('.lab-directory-content .lab-scene-item').click();await sleep(100);
  const task=f.w.document.querySelector('[data-task-key]');task.focus();task.click();assert.equal(f.w.document.activeElement.dataset.taskKey,task.dataset.taskKey,'任务导航后焦点留在对应任务');
  const mark=f.w.document.querySelector('.lab-journey-task').querySelectorAll('button')[1];mark.click();assert.equal(f.w.document.querySelector('.lab-journey-task').querySelectorAll('button')[1].textContent,'已体验');
  f.w.document.querySelector('[data-action="play"]').click();await sleep(20);f.resolve([{label:'打开文件',status:'failed',detail:'资料不可读取'}]);await sleep(30);assert.equal(f.api.snapshot().status,'failed');assert.match(f.w.document.querySelector('.lab-records').textContent,/资料不可读取/);assert.equal(f.w.document.querySelector('[data-action="reset"]').disabled,false);
 }finally{f.cleanup();}
});
test('卸载清理计时与监听，不再执行新播放或替换场景',async()=>{
 const f=await fixture();try{f.api.cleanup();const calls=f.calls();assert.equal(f.api.select('materials'),false);await f.api.play();assert.equal(f.calls().runCalls,calls.runCalls);}finally{f.cleanup();}
});

test('首开复用生产Gallery已选场景，不取消其正在加载的资源',async()=>{const f=await fixture({reuseInitial:true});try{assert.equal(f.calls().selectCalls,0);assert.equal(f.api.snapshot().previewDocumentReady,true);}finally{f.cleanup();}});

test('路线完成标记跟随稳定任务身份，排序和删除后焦点留在对应任务',async()=>{
 const f=await fixture();try{
  f.w.document.querySelector('[data-action="add-route"]').click();f.api.select('materials');await sleep(100);f.w.document.querySelector('[data-action="add-route"]').click();
  const tasks=()=>f.w.document.querySelectorAll('.lab-journey-task');
  tasks()[0].querySelectorAll('button')[1].click();assert.equal(tasks()[0].querySelectorAll('button')[1].textContent,'已体验');
  const up=f.w.document.querySelectorAll('.lab-route-row')[1].querySelector('[data-route-action="up"]');up.focus();up.click();
  assert.equal(tasks()[0].querySelectorAll('button')[1].textContent,'标记已体验');assert.equal(tasks()[1].querySelectorAll('button')[1].textContent,'已体验');
  assert.notEqual(f.w.document.activeElement,f.w.document.body);assert.equal(f.w.document.activeElement.closest('.lab-route-row').dataset.routeId,f.api.snapshot().route[0].id);
  const edit=f.w.document.querySelector('[aria-label="任务说明 1"]');edit.value='三项复习问题';edit.dispatchEvent(new f.w.Event('change'));assert.match(f.w.document.querySelector('.lab-route-row').textContent,/三项复习问题/);
  f.w.document.querySelector('.lab-route-row [data-route-action="remove"]').click();assert.equal(f.api.snapshot().route.length,1);assert.equal(f.w.document.activeElement.dataset.routeAction,'open');
 }finally{f.cleanup();}
});

test('桌面与窄窗始终原尺寸操作，不保留右栏或等比预览入口',async()=>{
 const f=await fixture();try{
  const selectCalls=f.calls().selectCalls;f.w.innerWidth=390;f.w.dispatchEvent(new f.w.Event('resize'));assert.equal(f.api.snapshot().nativeSize,true);assert.equal(f.w.document.querySelector('#root').style.transform,'none');
    assert.match(f.w.document.querySelector('iframe').contentDocument.querySelector('[data-experience-compat]').textContent,/max-width:600px/);
  f.w.innerWidth=1280;f.w.dispatchEvent(new f.w.Event('resize'));assert.equal(f.api.snapshot().nativeSize,true);assert.equal(f.w.document.querySelector('#lab-display'),null);assert.equal(f.w.document.querySelector('.lab-panel'),null);assert.equal(f.calls().selectCalls,selectCalls);
 }finally{f.cleanup();}
});
