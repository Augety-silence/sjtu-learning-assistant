/* 章节中的资料线索：路径沿文案与窗口间的留白汇聚，随阅读进度流动。 */
(function () {
 'use strict';
 window.__SJTU_CHAPTER_MOTION__?.cleanup();
 var reduced=matchMedia('(prefers-reduced-motion: reduce)'), narrow=matchMedia('(max-width:760px)');
 var fields=[], seen=new Set(), frame=0, stopped=false, changes=0, timer=0;
 var observer=null, resize=null, mutation=null, shell=null;
 var svgNS='http://www.w3.org/2000/svg';
 function geometry(field){
  var page=field.page.getBoundingClientRect(),copy=field.copy.getBoundingClientRect(),demo=field.demo.getBoundingClientRect();
  if(!page.width||!demo.width)return;
  field.svg.setAttribute('viewBox','0 0 '+page.width+' '+page.height);
  var x0=Math.max(20,copy.left-page.left-28),x1=demo.left-page.left-12,xTurn=copy.right-page.left+12;
  var y0=copy.bottom-page.top+30,y1=demo.top-page.top+demo.height*.7;
  field.svg.style.visibility=y0+20>page.height-12||xTurn>=x1?'hidden':'visible';
  field.lines.forEach(function(path,i){
   var shift=(i-2.5)*8;
   path.setAttribute('d','M '+x0+' '+(y0+shift)+' L '+xTurn+' '+(y0+shift)+' C '+(xTurn+10)+' '+(y0+shift)+' '+(x1-12)+' '+(y1+shift*.2)+' '+x1+' '+(y1+shift*.2));
  });
  field.signal.setAttribute('d',field.lines[2].getAttribute('d'));
 }
 function add(page){
  if(seen.has(page))return;seen.add(page);
  var copy=page.querySelector('.story-copy'),demo=page.querySelector('.story-demobox');if(!copy||!demo)return;
  var svg=document.createElementNS(svgNS,'svg');svg.classList.add('story-connections');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
  var field={page:page,copy:copy,demo:demo,svg:svg,lines:[],signal:null,visible:false};
  for(var i=0;i<6;i++){var path=document.createElementNS(svgNS,'path');svg.append(path);field.lines.push(path);}
  field.signal=document.createElementNS(svgNS,'path');field.signal.classList.add('chapter-signal');svg.append(field.signal);page.prepend(svg);fields.push(field);
  geometry(field);observer?.observe(page);resize?.observe(copy);resize?.observe(demo);resize?.observe(page);
 }
 function draw(){
  frame=0;if(stopped||document.hidden||reduced.matches||narrow.matches)return;
  fields.forEach(function(field){if(!field.visible)return;var box=field.page.getBoundingClientRect();var p=Math.max(0,Math.min(1,(innerHeight-box.top)/(innerHeight+box.height)));field.signal.style.strokeDashoffset=String(-460*p);});changes++;
 }
 function schedule(){document.documentElement.toggleAttribute('data-chapter-hidden',document.hidden);if(!frame&&!stopped&&!document.hidden)frame=requestAnimationFrame(draw);}
 function changed(){fields.forEach(geometry);schedule();}
 function init(){
  shell=document.querySelector('.story-shell');if(!shell)return false;
  observer=new IntersectionObserver(function(entries){entries.forEach(function(entry){var f=fields.find(function(item){return item.page===entry.target;});if(f)f.visible=entry.isIntersecting;});schedule();});
  resize=new ResizeObserver(function(entries){var dirty=new Set();entries.forEach(function(entry){fields.forEach(function(f){if(f.page===entry.target||f.copy===entry.target||f.demo===entry.target)dirty.add(f);});});dirty.forEach(geometry);schedule();});
  shell.querySelectorAll('.story-page').forEach(add);
  mutation=new MutationObserver(function(entries){if(entries.some(function(e){return e.addedNodes.length;}))shell.querySelectorAll('.story-page').forEach(add);});mutation.observe(shell,{childList:true,subtree:true});
  window.addEventListener('scroll',schedule,{passive:true});window.addEventListener('resize',changed,{passive:true});document.addEventListener('visibilitychange',schedule);reduced.addEventListener('change',schedule);narrow.addEventListener('change',changed);schedule();return true;
 }
 function cleanup(){stopped=true;clearInterval(timer);cancelAnimationFrame(frame);observer?.disconnect();resize?.disconnect();mutation?.disconnect();window.removeEventListener('scroll',schedule);window.removeEventListener('resize',changed);document.removeEventListener('visibilitychange',schedule);reduced.removeEventListener('change',schedule);narrow.removeEventListener('change',changed);fields.forEach(function(f){f.svg.remove();});}
 window.__SJTU_CHAPTER_MOTION__={cleanup:cleanup,snapshot:function(){return{ready:!!shell,chapters:fields.length,visible:fields.filter(function(f){return f.visible;}).length,updates:changes,activeRaf:frame?1:0,reducedMotion:reduced.matches};}};
 if(!init()){var until=Date.now()+15000;timer=setInterval(function(){if(init()||Date.now()>until)clearInterval(timer);},80);}
}());
