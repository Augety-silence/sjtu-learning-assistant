/* 同一束纤维贯穿品牌与学习入口；不接管产品状态、资源或下载。 */
(function () {
  'use strict';
  if (window.__SJTU_IDENTITY__) window.__SJTU_IDENTITY__.cleanup();
  var release = document.documentElement.dataset.identityRelease || '20261216-1';
  var script = document.currentScript, base = new URL('.', script && script.src || document.baseURI);
  var shell = null, marks = [], portals = [], listeners = [], animations = new Set(), startup = null, visibility = null;
  var controller = new AbortController(), ready = false, closed = false;
  var reduced = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  function on(target, event, handler, options) { target.addEventListener(event, handler, options); listeners.push(function () { target.removeEventListener(event, handler, options); }); }
  function node(tag, cls, text) { var element = document.createElement(tag); if (cls) element.className = cls; if (text !== undefined) element.textContent = text; return element; }
  function snapshot() { return {ready:ready&&!closed,release:release,markCount:marks.length,portalCount:portals.length,openPortals:portals.filter(function(item){return !item.nav.hidden;}).length,activeAnimations:animations.size,reducedMotion:!!reduced.matches,closed:closed}; }
  function cancelMotion() { animations.forEach(function(animation){animation.cancel();}); animations.clear(); }
  function gather(mark) {
    if (closed || reduced.matches || document.hidden || !mark.isConnected) return;
    cancelMotion();
    var paths = mark.querySelectorAll('path');
    paths.forEach(function(path,index){
      if (!path.animate) return;
      var dx = (index % 2 ? 1 : -1) * (3 + index * .22), dy = (index % 3 - 1) * 3;
      var animation = path.animate([{transform:'translate('+dx+'px,'+dy+'px)',opacity:.5},{transform:'translate(0px,0px)',opacity:1}],{duration:380,easing:'cubic-bezier(.22,1,.36,1)',delay:index*5});
      animations.add(animation); animation.finished.then(function(){animations.delete(animation);}).catch(function(){animations.delete(animation);});
    });
  }
  function markFrom(template) {
    var mark = template ? template.cloneNode(true) : node('img','identity-mark');
    mark.classList.add('identity-mark'); mark.setAttribute('aria-hidden','true');
    if (template) {mark.removeAttribute('aria-labelledby');mark.removeAttribute('role');mark.querySelectorAll('[id]').forEach(function(element){element.removeAttribute('id');});}
    else {mark.src = new URL('brand-mark.svg',base).href;mark.alt='';}
    return mark;
  }
  function attach(template) {
    if (closed || ready) return; ready = true;
    shell.dataset.sjtuIdentity = release;
    var brand = shell.querySelector('.story-header .story-brand');
    if (brand) {var wrap=node('span','identity-header-mark'),mark=markFrom(template);wrap.append(mark);brand.prepend(wrap);marks.push({node:wrap,mark:mark,host:brand});}
    shell.querySelectorAll('.story-landing .download-eyebrow,.story-footer.story-download .download-eyebrow').forEach(function(eyebrow,index){
      var toggle=node('button','identity-gather');toggle.type='button';toggle.setAttribute('aria-label','展开学习入口');toggle.setAttribute('aria-expanded','false');
      var mark=markFrom(template);toggle.append(mark);eyebrow.prepend(toggle);
      var nav=node('nav','identity-portal');nav.id='identity-portal-'+index;nav.hidden=true;nav.setAttribute('aria-label','继续探索学习功能');toggle.setAttribute('aria-controls',nav.id);
      [['overview','功能总览'],['materials','资料阅读'],['assistant','AI 助手']].forEach(function(item){var link=node('a','identity-entry',item[1]);link.href='#'+item[0];var arrow=document.createElementNS('http://www.w3.org/2000/svg','svg');arrow.classList.add('identity-entry-arrow');arrow.setAttribute('viewBox','0 0 24 24');arrow.setAttribute('aria-hidden','true');arrow.setAttribute('fill','none');arrow.setAttribute('stroke','currentColor');arrow.setAttribute('stroke-width','1.6');arrow.setAttribute('stroke-linecap','round');var path=document.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('d','M5 19L19 5M7 5h12v12');arrow.append(path);link.append(arrow);on(link,'click',function(){nav.hidden=true;toggle.setAttribute('aria-expanded','false');toggle.setAttribute('aria-label','展开学习入口');});nav.append(link);});
      eyebrow.after(nav);var portal={nav:nav,toggle:toggle};portals.push(portal);marks.push({node:toggle,mark:mark,host:eyebrow.closest('.story-landing,.story-download')});
      on(toggle,'click',function(){var open=nav.hidden;nav.hidden=!open;toggle.setAttribute('aria-expanded',String(open));toggle.setAttribute('aria-label',open?'收起学习入口':'展开学习入口');gather(mark);});
      on(eyebrow.parentNode,'keydown',function(event){if(event.key==='Escape'&&!nav.hidden){nav.hidden=true;toggle.setAttribute('aria-expanded','false');toggle.setAttribute('aria-label','展开学习入口');toggle.focus();}});
    });
    if(window.IntersectionObserver){visibility=new IntersectionObserver(function(entries){if(entries.some(function(entry){return !entry.isIntersecting;}))cancelMotion();});marks.forEach(function(item){visibility.observe(item.host);});}
    on(document,'visibilitychange',function(){if(document.hidden)cancelMotion();});
    if(reduced.addEventListener)on(reduced,'change',function(){if(reduced.matches)cancelMotion();});
    on(window,'pagehide',function(event){if(event.persisted)cancelMotion();else cleanup();});
  }
  async function initialize() {
    if (closed || shell) return;
    shell=document.querySelector('.story-shell');if(!shell)return;
    if(startup)startup.disconnect();
    var markup=window.__SJTU_IDENTITY_MARK__;
    if(!markup){try{var response=await fetch(new URL('brand-mark.svg',base),{signal:controller.signal});if(response.ok)markup=await response.text();}catch(_){} }
    if(closed)return;
    var template=null;
    if(markup){var parsed=new DOMParser().parseFromString(markup,'image/svg+xml');if(!parsed.querySelector('parsererror')&&parsed.documentElement.localName==='svg')template=parsed.documentElement;}
    attach(template);
  }
  function cleanup() {
    if(closed)return;closed=true;controller.abort();cancelMotion();if(startup)startup.disconnect();if(visibility)visibility.disconnect();listeners.forEach(function(remove){remove();});listeners=[];portals.forEach(function(item){item.nav.remove();});marks.forEach(function(item){item.node.remove();});portals=[];marks=[];if(shell)shell.removeAttribute('data-sjtu-identity');
  }
  window.__SJTU_IDENTITY__={snapshot:snapshot,cleanup:cleanup};
  initialize();if(!shell&&window.MutationObserver){startup=new MutationObserver(initialize);startup.observe(document,{childList:true,subtree:true});}
}());
