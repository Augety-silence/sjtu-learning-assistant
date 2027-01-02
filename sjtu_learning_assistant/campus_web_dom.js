// 固定控制脚本在WebKit隔离世界运行；页面和模型均不能提供执行代码。
(function (args) {
  const state = globalThis.__sjtuCampusState ??= {snapshots: new Map()};
  const sensitive = /password|passwd|secret|token|credential|api.?key|authorization|one.time.code|\botp\b|密码|密钥|验证码|口令|一次性/i;
  const normalizeLabel = text => /^[\p{Script=Han}]\s+[\p{Script=Han}]$/u.test(text.trim()) ? text.replace(/\s+/g,'') : text.trim();
  const label = e => {
    const explicit = e.getAttribute('aria-label') || e.labels?.[0]?.innerText || e.getAttribute('title');
    let text = (explicit || e.innerText || e.getAttribute('placeholder') || e.name || e.id || '').trim();
    if (/^(是|否|开|关)$/.test(text)) {
      for (let parent=e.parentElement,depth=0;parent && depth<4;parent=parent.parentElement,depth++) {
        const context=(parent.innerText || '').trim();
        if (context.length<=80 && /必填|可编辑|多行文本|重复提交/.test(context)) {text=context.replace(/\s+/g,' ')+' · '+text;break;}
      }
    }
    if (!text) {
      const icon=e.querySelector('svg[data-icon]')?.getAttribute('data-icon');
      text=({delete:'删除',plus:'添加',edit:'编辑',close:'关闭',check:'确认'})[icon] || '';
    }
    return normalizeLabel(text).slice(0,160);
  };
  const visible = e => {
    const style = getComputedStyle(e);
    if (style.display === 'none' || style.visibility === 'hidden' || !e.getClientRects().length || e.closest('[hidden],[aria-hidden="true"]')) return false;
    // Ant 动画关闭后可能保留弹窗节点；弹窗及其祖先不可见时，不提供残留按钮。
    const popup = e.closest('.ant-modal,[role=dialog],[role=alertdialog],.ant-modal-content');
    if (popup) {
      const box = popup.getBoundingClientRect();
      if (box.width <= 0 || box.height <= 0) return false;
      for (let parent=popup;parent;parent=parent.parentElement) {
        const current=getComputedStyle(parent);
        if (current.display==='none' || current.visibility==='hidden' || Number(current.opacity)===0) return false;
      }
    }
    return true;
  };
  const activeDialog = () => {
    const contents = Array.from(document.querySelectorAll('.ant-modal-content')).filter(visible);
    return contents.at(-1) || Array.from(document.querySelectorAll('[role=dialog],[role=alertdialog]')).filter(visible).at(-1) || null;
  };
  const losesAnswers = dialog => !!dialog && /(?:丢失|清空|删除|清除).{0,30}(?:历史)?(?:答卷|数据)|(?:历史)?答卷数据.{0,20}(?:丢失|清空|删除|清除)/s.test(dialog.innerText || '');
  const cancelLabel = text => /^(否|取消|关闭|返回|不保存)$/.test(text);
  const secret = e => e.matches('input[type=password],input[type=hidden]') || sensitive.test([e.name,e.id,e.type,e.autocomplete,label(e)].join(' '));
  const context = e => {
    for (let parent=e.parentElement,depth=0;parent && depth<3;parent=parent.parentElement,depth++) {
      if (parent.querySelector('input[type=password],input[type=hidden]') || sensitive.test(parent.innerText || '')) continue;
      const text=(parent.innerText || '').trim().replace(/\s+/g,' ');
      if (text && !/^(\*|\d+\s*\/\s*\d+)$/.test(text) && text !== label(e) && text.length<=160) return text;
    }
    return '';
  };
  const operations = e => e.matches('input:not([type=file]):not([type=checkbox]):not([type=radio]),textarea,select,[contenteditable=true]') ? ['fill','click'] : ['click'];
  const purpose = e => e.matches('input[type=search]') || (/输入问卷标题/.test(label(e)) && document.body.innerText.includes('我创建的问卷') && !e.closest('[role=dialog]')) || e.closest('[role=search]') || /搜索|search/i.test([e.name,e.id,label(e)].join(' ')) ? 'search' : 'control';
  const signature = e => JSON.stringify([e.tagName,label(e),context(e),e.value ?? '',e.getAttribute('href'),e.getAttribute('type'),e.form?.getAttribute('action'),e.disabled,e.checked ?? null,e.getAttribute('aria-checked')]);
  const safeUrl = raw => { const u = new URL(raw, location.href); return u.origin + u.pathname; };
  const diagnostics = () => {
    const frames = Array.from(document.querySelectorAll('iframe')).filter(visible);
    const dialogs = Array.from(document.querySelectorAll('.el-dialog,.el-message-box')).filter(visible);
    const viewport = {width:Math.max(0,window.innerWidth || 0),height:Math.max(0,window.innerHeight || 0)};
    return {iframes:{count:frames.length,items:frames.slice(0,20).map(frame => {
      let same_origin=false, url='';
      try {same_origin=!!frame.contentDocument;} catch {}
      try {
        const source=new URL(frame.getAttribute('src') || 'about:blank',location.href);
        if (['http:','https:'].includes(source.protocol)) {
          const safe=safeUrl(source.href);url=sensitive.test(safe) ? '[已隐藏]' : safe.slice(0,2048);
        }
      } catch {}
      return {same_origin,url};
    })},element_dialogs:{count:dialogs.length,viewport,items:dialogs.slice(0,20).map(dialog => {
      const title=dialog.querySelector('.el-dialog__title,.el-message-box__title');
      const box=dialog.getBoundingClientRect(), style=getComputedStyle(dialog);
      const number=value => Number.isFinite(value) ? Math.max(-100000,Math.min(100000,Math.round(value))) : 0;
      const x=number(box.left),y=number(box.top),width=Math.max(0,number(box.width)),height=Math.max(0,number(box.height));
      return {kind:dialog.matches('.el-dialog') ? 'el-dialog' : 'el-message-box',
        title:title ? secret(title) ? '[已隐藏]' : label(title) : '',
        rect:{x,y,width,height},display:style.display,visibility:style.visibility,
        outside_viewport:width===0 || height===0 || x+width<=0 || y+height<=0 || x>=viewport.width || y>=viewport.height,
        clipped_by_viewport:x<0 || y<0 || x+width>viewport.width || y+height>viewport.height};
    })}};
  };
  const semantic = 'a,button,input,textarea,select,[contenteditable=true],[role=button],[role=link],[role=menuitem],[role=tab],[onclick],[tabindex]:not([tabindex="-1"])';
  const controls = () => {
    const standard = Array.from(document.querySelectorAll(semantic));
    // React委托点击可能没有onclick属性。读取短文本指针控件，保留最具体的可见目标。
    const pointers = Array.from(document.querySelectorAll('div,span,label')).filter(e => visible(e) && !secret(e) && getComputedStyle(e).cursor === 'pointer' && label(e).length > 0 && label(e).length <= 80 && !e.querySelector(semantic));
    const dialog = activeDialog();
    const candidates = [...new Set([...standard,...pointers])].filter(e => visible(e) && !secret(e) && (!dialog || dialog.contains(e)));
    const groups = new Map();
    for (const e of candidates) {const key = label(e); if (!groups.has(key)) groups.set(key,[]); groups.get(key).push(e);}
    return candidates.filter(e => !candidates.some(parent => parent !== e && parent.contains(e) && parent.hasAttribute('aria-checked')) && !candidates.some(child => child !== e && e.contains(child) && !e.hasAttribute('aria-checked') && (label(e)===label(child) || label(e).length>80)));
  };
  if (args.operation === 'status') {
    const text = document.body?.innerText ?? '', items = controls();
    const host = (location.hostname || '').toLowerCase();
    const login = host === 'jaccount.sjtu.edu.cn' || /(?:\/user\/login|\/jaccount\/|\/login(?:[/?]|$))/i.test(location.pathname) || /登录|登入|sign.?in|log.?in/i.test(document.title) || Array.from(document.querySelectorAll('input[type=password]')).some(visible);
    const siteAuthenticated = !login && (
      (host === 'wj.sjtu.edu.cn' && (/我创建的问卷/.test(text) || /\/questionnaire\/(?:list|edit\/\d+)/.test(location.pathname))) ||
      (host === 'pan.sjtu.edu.cn' && /(?:个人空间|共享空间|回收站|全部文件)/.test(text)) ||
      (host === 'mail.sjtu.edu.cn' && /(?:收件箱|写信|发件箱|草稿箱)/.test(text)) ||
      (host === 'shuiyuan.sjtu.edu.cn' && !!document.querySelector('#current-user, .current-user') && !document.querySelector('.login-button')) ||
      (host === 'my.sjtu.edu.cn' && /(?:待办|我的应用|交我办|个人中心)/.test(text)) ||
      (host === 'i.sjtu.edu.cn' && /(?:信息查询|选课|我的课表|学生成绩)/.test(text)) ||
      (host === 'translate.sjtu.edu.cn' && /(?:开始转录|转录记录|上传音频|新建转录)/.test(text))
    );
    const authenticated = !login && (siteAuthenticated || items.some(e => /退出登录|注销|log.?out|sign.?out/i.test(label(e))));
    return JSON.stringify({auth:login ? 'needs_login' : authenticated ? 'signed_in' : 'unknown', quality:{controls:items.length,has_text:!!text.trim(),missing_create_control:text.includes('创建问卷') && !items.some(e => label(e).includes('创建问卷'))}});
  }
  const read = () => {
    const refs = new Map(), byElement = new Map(), items = []; let index = 0;
    const dialog = activeDialog();
    const all = controls(), query = normalizeLabel(String(args.query || '')).toLocaleLowerCase();
    const direct = query ? all.filter(e => (label(e)+' '+String(e.value ?? '')).toLocaleLowerCase().includes(query)) : [];
    const selected = query ? direct.length ? direct : all.filter(e => context(e).toLocaleLowerCase().includes(query)) : [...all.filter(e => operations(e).includes('fill')), ...all.filter(e => !operations(e).includes('fill'))];
    for (const e of selected) {
      if (!visible(e) || secret(e) || index >= 160) continue;
      const ref = 'e' + (++index), role = e.tagName.toLowerCase();
      const value = ['input','textarea','select'].includes(role) ? String(e.value ?? '').slice(0, 500) : e.matches('[contenteditable=true]') ? String(e.textContent ?? '').slice(0,500) : '';
      refs.set(ref, {element:e, signature:signature(e)});
      byElement.set(e,ref);
      const checked=e.matches('input[type=checkbox],input[type=radio]') ? e.checked : e.hasAttribute('aria-checked') ? e.getAttribute('aria-checked')==='true' : null;
      items.push({ref,role,label:label(e),context:context(e),value,...(checked===null ? {} : {checked}),operations:operations(e),purpose:purpose(e),disabled:!!e.disabled,href:e.href ? safeUrl(e.href) : ''});
    }
    const chunks = [], walker = document.createTreeWalker(dialog || document.body, NodeFilter.SHOW_TEXT); let chars = 0, node;
    while ((node=walker.nextNode()) && chars < 16000) {
      const e = node.parentElement;
      if (!e || !visible(e) || e.closest('script,style,noscript,input,textarea,[contenteditable=true]') || secret(e)) continue;
      const t = node.textContent.trim(); if (t) {chunks.push(t); chars += t.length + 1;}
    }
    const tables = Array.from(document.querySelectorAll('table')).filter(visible).slice(0,5).map(t =>
      Array.from(t.rows).slice(0,51).map(r => Array.from(r.cells).slice(0,20).map(c => secret(c) ? '[已隐藏]' : c.innerText.slice(0,400))));
    const editing=location.hostname==='wj.sjtu.edu.cn' && /\/questionnaire\/edit\/\d+$/.test(location.pathname);
    const emptyLanding=location.hostname==='wj.sjtu.edu.cn' && !all.length && !chunks.some(t => t.trim());
    const activeSteps=Array.from(document.querySelectorAll('.ant-steps-item-process .ant-steps-item-title')).filter(visible).map(e => normalizeLabel(e.innerText || ''));
    const laterStep=activeSteps.some(t => /^(问卷设置|问卷发布|设置|发布)$/.test(t));
    const loading=!dialog && (emptyLanding || editing && ((!laterStep && !all.some(e => label(e)==='填空' && context(e).startsWith('题型选择'))) || Array.from(document.querySelectorAll('[aria-busy=true],.ant-spin-spinning')).some(visible)));
    const snapshot = crypto.randomUUID();
    state.snapshots.set(snapshot,{refs,url:location.href,ready:!loading});
    while (state.snapshots.size > 8) state.snapshots.delete(state.snapshots.keys().next().value);
    // 题目编辑区的实际静态题型标签与标题字段关联，避免把左侧题型入口当成已添加题目。
    const forms=[], seen=new Set();
    if (editing) {
      for (const title of all.filter(e => e.tagName==='INPUT' && !e.closest('[class*=selectOptionInput]') && !label(e) && e.value && !/占位|默认值|正则表达式|提示|高级设置|校验|不限制|宽度|长度/.test(context(e)))) {
        for (let parent=title.parentElement,depth=0;parent && depth<12;parent=parent.parentElement,depth++) {
          const elements=Array.from(parent.querySelectorAll('input,textarea,select,[contenteditable=true]')).filter(e => visible(e) && !secret(e));
          const fields=elements.filter(e => operations(e).includes('fill'));
          const types=[...new Set(Array.from(parent.querySelectorAll('span')).filter(visible).map(e => (e.innerText || '').trim()).filter(t => /^(填空|单选|多选|数字|日期时间|打分|图文描述)$/.test(t)))];
          const answers=Array.from(parent.querySelectorAll('input[type=radio],input[type=checkbox],[role=radio],[role=checkbox],[class*=radioIcon],[class*=checkIcon]')).filter(e => visible(e) && !secret(e));
          const optionFields=fields.filter(e => e.closest('[class*=selectOptionInput]'));
          const hasDescription=fields.some(e => e.tagName==='TEXTAREA' && /问题描述/.test(label(e)));
          const inferred=answers.some(e => e.type==='checkbox' || e.getAttribute('role')==='checkbox' || String(e.className).includes('checkIcon')) ? '多选' : answers.length ? '单选' : fields.some(e => e.type==='number') ? '数字' : fields.some(e => /date|time/.test(e.type || '')) ? '日期时间' : fields.length>=3 && !optionFields.length ? '填空' : '';
          const type=types.length===1 ? types[0] : types.length===0 ? inferred : '';
          if (elements.length<3 || elements.length>24 || !hasDescription || !type || fields[0]!==title) continue;
          if (!seen.has(parent)) {seen.add(parent);forms.push({title:String(title.value).slice(0,500),type,type_source:types.length===1 ? 'question_label' : 'answer_controls',title_ref:byElement.get(title) || '',fields:fields.map(e => ({ref:byElement.get(e) || '',label:label(e),value:String(e.value ?? e.textContent ?? '').slice(0,500)})),options:optionFields.length ? optionFields.map(e => ({label:String(e.value || '').slice(0,500),ref:byElement.get(e) || ''})) : answers.map(e => ({label:label(e),ref:byElement.get(e) || ''}))});}
          break;
        }
      }
    }
    if (loading) return {status:'loading',snapshot_id:snapshot,url:safeUrl(location.href),title:document.title.slice(0,200),text:'页面正在加载，请等待后重新读取；当前没有可执行的控件。',items:[],tables:[],query,diagnostics:diagnostics()};
    return {status:'ready',snapshot_id:snapshot,url:safeUrl(location.href),title:document.title.slice(0,200),text:chunks.join('\n').slice(0,6000),items,tables,...(editing ? {forms,form_count:forms.length,current_step:activeSteps[0] || ''} : {}),...(dialog ? {dialog:{active:true,text:chunks.join('\n').slice(0,2000),historical_answer_loss:losesAnswers(dialog)},...(losesAnswers(dialog) ? {blocking_warning:'平台提示保存会丢失历史答卷数据；停止自动保存，只能取消该操作。'} : {})} : {}),truncated:chars>=6000 || selected.length>items.length,query,diagnostics:diagnostics()};
  };
  if (args.operation === 'read') return JSON.stringify(read());
  const snapshot = state.snapshots.get(args.snapshot_id);
  if (!snapshot || snapshot.ready===false || location.href !== snapshot.url) return JSON.stringify({error:'页面正在加载或已经变化，请重新读取后生成操作提议。',category:'conflict'});
  const row = snapshot.refs.get(args.ref); let e = row?.element;
  // React只替换了节点时，仅对完全相同且唯一的控件重绑；内容变化或歧义继续拒绝。
  if (row && e && !e.isConnected) {
    const matches = controls().filter(candidate => !candidate.disabled && signature(candidate) === row.signature);
    if (matches.length === 1) row.element = e = matches[0];
  }
  const consume = () => {
    for (const saved of state.snapshots.values())
      for (const [ref, target] of saved.refs) if (target.element === e) saved.refs.delete(ref);
  };
  if (!e || !e.isConnected || !visible(e) || secret(e) || e.disabled || row.signature !== signature(e)) return JSON.stringify({error:'页面已经变化：目标已经变化，请重新读取页面。',category:'conflict'});
  const dialog = activeDialog();
  if (dialog && !dialog.contains(e)) return JSON.stringify({error:'当前有待处理的对话框，不能执行被遮挡的页面控件；请重新读取对话框。',category:'conflict'});
  if (losesAnswers(dialog) && !cancelLabel(label(e))) return JSON.stringify({error:'平台提示本次保存会丢失历史答卷数据；自动执行已停止，请取消该操作。',category:'data_loss'});
  if (args.operation === 'inspect') return JSON.stringify({status:'ready',historical_answer_loss:losesAnswers(dialog),label:label(e),role:e.tagName.toLowerCase(),operations:operations(e),purpose:purpose(e),before:String(e.value ?? '').slice(0,500),href:e.href ? safeUrl(e.href) : ''});
  if (args.operation === 'fill') {
    if (!e.matches('input:not([type=file]):not([type=checkbox]):not([type=radio]),textarea,select,[contenteditable=true]')) return JSON.stringify({error:'此元素不能填写。'});
    if (e.matches('[contenteditable=true]')) e.textContent = args.value;
    else {
      const proto = e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : e.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto,'value').set.call(e,args.value);
    }
    e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));
    consume();
    return JSON.stringify({status:'filled',label:label(e),verified: String(e.value ?? e.textContent)===args.value,instruction:'已填写页面，尚未证明保存或发布。请重新读取并核对。'});
  }
  if (args.operation === 'click') {
    if (e.matches('input[type=file]')) return JSON.stringify({error:'文件上传需要用户在原生选择框选择。'});
    if (e.href) {
      const target = new URL(e.href,location.href);
      const download = e.hasAttribute('download') && target.protocol === 'blob:' && target.origin === location.origin;
      if (!download && !['http:','https:'].includes(target.protocol)) return JSON.stringify({error:'只支持HTTP或HTTPS网页链接。'});
    }
    consume();
    if (e.matches('input,textarea,select,[contenteditable=true]')) {
      // 程序化 click 不会自动聚焦；日期等组件依赖原生 focus 事件展开。
      e.focus({preventScroll:true});
      if (!e.isConnected || !visible(e) || secret(e) || e.disabled || row.signature !== signature(e)) return JSON.stringify({error:'聚焦后目标已经变化，请重新读取页面。',category:'conflict'});
      const focusedDialog = activeDialog();
      if (focusedDialog && !focusedDialog.contains(e)) return JSON.stringify({error:'聚焦后出现待处理的对话框，请重新读取对话框。',category:'conflict'});
      if (losesAnswers(focusedDialog) && !cancelLabel(label(e))) return JSON.stringify({error:'平台提示本次操作会丢失历史答卷数据；自动执行已停止。',category:'data_loss'});
      if (document.activeElement !== e && !e.contains(document.activeElement)) return JSON.stringify({error:'目标未能获得焦点，请重新读取页面。',category:'conflict'});
    }
    e.click();
    return JSON.stringify({status:'dispatched',label:label(e),instruction:'点击已发出，保存、发布或导出的最终结果仍需重新读取页面或下载结果核对。'});
  }
  return JSON.stringify({error:'不支持的网页操作。'});
})(CAMPUS_ARGS)
