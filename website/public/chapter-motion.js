/* 章节中的资料线索：两条淡线只留在文案与窗口间，不循环游动。 */
(function () {
 'use strict';
 window.__SJTU_CHAPTER_MOTION__?.cleanup();
 var reduced=matchMedia('(prefers-reduced-motion: reduce)'), narrow=matchMedia('(max-width:760px)');
 var fields=[], seen=new Set(), stopped=false, changes=0, timer=0;
 var observer=null, resize=null, mutation=null, shell=null;
 var svgNS='http://www.w3.org/2000/svg';
 function geometry(field){
  var page=field.page.getBoundingClientRect(),copy=field.copy.getBoundingClientRect(),demo=field.demo.getBoundingClientRect();
  if(!page.width||!demo.width){field.svg.style.visibility='hidden';return;}
  field.svg.setAttribute('viewBox','0 0 '+page.width+' '+page.height);
  // 所有端点与控制点均在横向留白内；窄缝与上下排列时不绘制。
  var left=copy.right-page.left+16,right=demo.left-page.left-16,gap=right-left;
  if(narrow.matches||gap<24||page.height<72){field.svg.style.visibility='hidden';return;}
  var span=Math.min(gap,110),x0=left+(gap-span)/2,x1=x0+span;
  var middle=(copy.top+copy.height*.7+demo.top+demo.height*.6)/2-page.top;
  middle=Math.max(36,Math.min(page.height-36,middle));
  field.svg.style.visibility='visible';
  field.lines.forEach(function(path,i){
   var shift=(i-.5)*7,y0=middle+18+shift,y1=middle-18+shift;
   path.setAttribute('d','M '+x0+' '+y0+' C '+(x0+span*.33)+' '+y0+' '+(x0+span*.65)+' '+y1+' '+x1+' '+y1);
  });
  changes++;
 }
 function add(page){
  if(seen.has(page))return;seen.add(page);
  var copy=page.querySelector('.story-copy'),demo=page.querySelector('.story-demobox');if(!copy||!demo)return;
  var svg=document.createElementNS(svgNS,'svg');svg.classList.add('story-connections');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
  var field={page:page,copy:copy,demo:demo,svg:svg,lines:[],visible:false};
  for(var i=0;i<2;i++){var path=document.createElementNS(svgNS,'path');svg.append(path);field.lines.push(path);}
  page.prepend(svg);fields.push(field);
  geometry(field);observer?.observe(page);resize?.observe(copy);resize?.observe(demo);resize?.observe(page);
 }
 function changed(){if(!stopped)fields.forEach(geometry);}
 function init(){
  shell=document.querySelector('.story-shell');if(!shell)return false;
  observer=new IntersectionObserver(function(entries){entries.forEach(function(entry){var f=fields.find(function(item){return item.page===entry.target;});if(f)f.visible=entry.isIntersecting;});});
  resize=new ResizeObserver(function(entries){var dirty=new Set();entries.forEach(function(entry){fields.forEach(function(f){if(f.page===entry.target||f.copy===entry.target||f.demo===entry.target)dirty.add(f);});});dirty.forEach(geometry);});
  shell.querySelectorAll('.story-page').forEach(add);
  mutation=new MutationObserver(function(entries){if(entries.some(function(e){return e.addedNodes.length;}))shell.querySelectorAll('.story-page').forEach(add);});mutation.observe(shell,{childList:true,subtree:true});
  window.addEventListener('resize',changed,{passive:true});narrow.addEventListener('change',changed);return true;
 }
 function cleanup(){stopped=true;clearInterval(timer);observer?.disconnect();resize?.disconnect();mutation?.disconnect();window.removeEventListener('resize',changed);narrow.removeEventListener('change',changed);fields.forEach(function(f){f.svg.remove();});}
 window.__SJTU_CHAPTER_MOTION__={cleanup:cleanup,snapshot:function(){return{ready:!!shell&&!stopped,chapters:fields.length,visible:fields.filter(function(f){return f.visible&&f.svg.style.visibility==='visible';}).length,updates:changes,activeRaf:0,reducedMotion:reduced.matches};}};
 if(!init()){var until=Date.now()+15000;timer=setInterval(function(){if(init()||Date.now()>until)clearInterval(timer);},80);}
}());
