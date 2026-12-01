// 固定控制脚本在WebKit隔离世界运行；页面和模型均不能提供执行代码。
(function (args) {
  const state = globalThis.__sjtuCampusState ??= {snapshots: new Map()};
  const sensitive = /password|passwd|secret|token|credential|api.?key|authorization|one.time.code|\botp\b|密码|密钥|验证码|口令|一次性/i;
  const label = e => (e.getAttribute('aria-label') || e.labels?.[0]?.innerText || e.innerText || e.getAttribute('placeholder') || e.getAttribute('title') || e.name || e.id || '').trim().slice(0, 160);
  const visible = e => {
    const style = getComputedStyle(e);
    return style.display !== 'none' && style.visibility !== 'hidden' && e.getClientRects().length > 0 && !e.closest('[hidden],[aria-hidden="true"]');
  };
  const secret = e => e.matches('input[type=password],input[type=hidden]') || sensitive.test([e.name,e.id,e.type,e.autocomplete,label(e)].join(' '));
  const operations = e => e.matches('input:not([type=file]):not([type=checkbox]):not([type=radio]),textarea,select,[contenteditable=true]') ? ['fill','click'] : ['click'];
  const purpose = e => e.matches('input[type=search]') || (/输入问卷标题/.test(label(e)) && document.body.innerText.includes('我创建的问卷') && !e.closest('[role=dialog]')) || e.closest('[role=search]') || /搜索|search/i.test([e.name,e.id,label(e)].join(' ')) ? 'search' : 'control';
  const signature = e => JSON.stringify([e.tagName,label(e),e.value ?? '',e.getAttribute('href'),e.getAttribute('type'),e.form?.getAttribute('action'),e.disabled]);
  const safeUrl = raw => { const u = new URL(raw, location.href); return u.origin + u.pathname; };
  const semantic = 'a,button,input,textarea,select,[contenteditable=true],[role=button],[role=link],[role=menuitem],[role=tab],[onclick],[tabindex]:not([tabindex="-1"])';
  const controls = () => {
    const standard = Array.from(document.querySelectorAll(semantic));
    // React委托点击可能没有onclick属性。读取短文本指针控件，保留最具体的可见目标。
    const pointers = Array.from(document.querySelectorAll('div,span,label')).filter(e => visible(e) && !secret(e) && getComputedStyle(e).cursor === 'pointer' && label(e).length > 0 && label(e).length <= 80 && !e.querySelector(semantic));
    const candidates = [...new Set([...standard,...pointers])].filter(e => visible(e) && !secret(e));
    const groups = new Map();
    for (const e of candidates) {const key = label(e); if (!groups.has(key)) groups.set(key,[]); groups.get(key).push(e);}
    return candidates.filter(e => !groups.get(label(e)).some(child => child !== e && e.contains(child)));
  };
  if (args.operation === 'status') {
    const text = document.body?.innerText ?? '', items = controls();
    const login = /(?:\/user\/login|\/jaccount\/|\/login(?:[/?]|$))/i.test(location.pathname) || /登录|登入|sign.?in|log.?in/i.test(document.title) || Array.from(document.querySelectorAll('input[type=password]')).some(visible);
    const authenticated = !login && (/我创建的问卷/.test(text) || items.some(e => /退出登录|注销|log.?out|sign.?out/i.test(label(e))));
    return JSON.stringify({auth:login ? 'needs_login' : authenticated ? 'signed_in' : 'unknown', quality:{controls:items.length,has_text:!!text.trim(),missing_create_control:text.includes('创建问卷') && !items.some(e => label(e).includes('创建问卷'))}});
  }
  const read = () => {
    const refs = new Map(), items = []; let index = 0;
    const all = controls(), query = String(args.query || '').trim().toLocaleLowerCase();
    const selected = query ? all.filter(e => label(e).toLocaleLowerCase().includes(query)) : all;
    for (const e of selected) {
      if (!visible(e) || secret(e) || index >= 80) continue;
      const ref = 'e' + (++index), role = e.tagName.toLowerCase();
      const value = ['input','textarea','select'].includes(role) ? String(e.value ?? '').slice(0, 500) : '';
      refs.set(ref, {element:e, signature:signature(e)});
      items.push({ref,role,label:label(e),value,operations:operations(e),purpose:purpose(e),disabled:!!e.disabled,href:e.href ? safeUrl(e.href) : ''});
    }
    const chunks = [], walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let chars = 0, node;
    while ((node=walker.nextNode()) && chars < 16000) {
      const e = node.parentElement;
      if (!e || !visible(e) || e.closest('script,style,noscript,input,textarea,[contenteditable=true]') || secret(e)) continue;
      const t = node.textContent.trim(); if (t) {chunks.push(t); chars += t.length + 1;}
    }
    const tables = Array.from(document.querySelectorAll('table')).filter(visible).slice(0,5).map(t =>
      Array.from(t.rows).slice(0,51).map(r => Array.from(r.cells).slice(0,20).map(c => secret(c) ? '[已隐藏]' : c.innerText.slice(0,400))));
    const snapshot = crypto.randomUUID();
    state.snapshots.set(snapshot,{refs,url:location.href});
    while (state.snapshots.size > 8) state.snapshots.delete(state.snapshots.keys().next().value);
    return {status:'ready',snapshot_id:snapshot,url:safeUrl(location.href),title:document.title.slice(0,200),text:chunks.join('\n').slice(0,6000),items,tables,truncated:chars>=6000 || selected.length>items.length,query};
  };
  if (args.operation === 'read') return JSON.stringify(read());
  const snapshot = state.snapshots.get(args.snapshot_id);
  if (!snapshot || location.href !== snapshot.url) return JSON.stringify({error:'页面已经变化，请重新读取后生成操作提议。',category:'conflict'});
  const row = snapshot.refs.get(args.ref), e = row?.element;
  if (!e || !e.isConnected || !visible(e) || secret(e) || e.disabled || row.signature !== signature(e)) return JSON.stringify({error:'目标已经变化，请重新读取页面。',category:'conflict'});
  if (args.operation === 'inspect') return JSON.stringify({status:'ready',label:label(e),role:e.tagName.toLowerCase(),operations:operations(e),purpose:purpose(e),before:String(e.value ?? '').slice(0,500),href:e.href ? safeUrl(e.href) : ''});
  if (args.operation === 'fill') {
    if (!e.matches('input:not([type=file]):not([type=checkbox]):not([type=radio]),textarea,select,[contenteditable=true]')) return JSON.stringify({error:'此元素不能填写。'});
    if (e.matches('[contenteditable=true]')) e.textContent = args.value;
    else {
      const proto = e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : e.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto,'value').set.call(e,args.value);
    }
    e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));
    state.snapshots.clear();
    return JSON.stringify({status:'filled',label:label(e),verified: String(e.value ?? e.textContent)===args.value,instruction:'已填写页面，尚未证明保存或发布。请重新读取并核对。'});
  }
  if (args.operation === 'click') {
    if (e.matches('input[type=file]')) return JSON.stringify({error:'文件上传需要用户在原生选择框选择。'});
    if (e.href) {
      const target = new URL(e.href,location.href);
      const download = e.hasAttribute('download') && target.protocol === 'blob:' && target.origin === location.origin;
      if (!download && (target.protocol !== 'https:' || target.hostname !== location.hostname)) return JSON.stringify({error:'跨站链接请通过固定站点入口打开。'});
    }
    state.snapshots.clear();e.click();
    return JSON.stringify({status:'dispatched',label:label(e),instruction:'点击已发出，保存、发布或导出的最终结果仍需重新读取页面或下载结果核对。'});
  }
  return JSON.stringify({error:'不支持的网页操作。'});
})(CAMPUS_ARGS)
