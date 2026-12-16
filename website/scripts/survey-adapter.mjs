/** 将附件问卷会话放入 AI 模块，本机文件保留独立阅读器。 */
export function enhanceSurvey(html) {
  const stabilizeGallery = source => source
    .replace('    live.hidden = false;\n    live.inert = true;\n    live.dataset.manual = String(!autoplay);\n    align();', '    live.inert = true;\n    live.dataset.manual = String(!autoplay);\n    align();\n    live.hidden = false;')
    .replace('    return scroll.call(this,{...settings,container:"nearest"});', `    // 原组件的消息滚动只调整当前 iframe 内部，不依赖浏览器对 container 的支持。
    let container=this.parentElement;
    while(container){
     const style=getComputedStyle(container);
     if((container.scrollHeight>container.clientHeight+1&&/auto|scroll|overlay/.test(style.overflowY))||(container.scrollWidth>container.clientWidth+1&&/auto|scroll|overlay/.test(style.overflowX)))break;
     container=container.parentElement;
    }
    container ||= document.scrollingElement;
    if(!container)return;
    const box=this.getBoundingClientRect(),area=container.getBoundingClientRect();
    const rootContainer=container===document.scrollingElement;
    const top=rootContainer?0:area.top+container.clientTop,left=rootContainer?0:area.left+container.clientLeft;
    const height=rootContainer?innerHeight:container.clientHeight,width=rootContainer?innerWidth:container.clientWidth;
    const delta=(start,end,origin,size,mode)=>mode==="center"?(start+end)/2-origin-size/2:mode==="end"?end-origin-size:mode==="nearest"?(start<origin?start-origin:end>origin+size?end-origin-size:0):start-origin;
    container.scrollTo({top:container.scrollTop+delta(box.top,box.bottom,top,height,settings.block||"start"),left:container.scrollLeft+delta(box.left,box.right,left,width,settings.inline||"nearest"),behavior:settings.behavior||"auto"});`);
  const removeLocalFiles = source => source
    .replace(/^    \["resources", "本机资料",.*\n/m, '')
    .replace(/^    resources: "本机文件.*\n/m, '')
    .replace('return modules.filter(module => module.id === "resources" || module.scenes.length);', 'return modules.filter(module => module.id !== "resources" && module.scenes.length);')
    .replace('if(module.id==="resources" || isSurvey){', 'if(isSurvey){')
    .replace('state.renderer=isSurvey?"survey":"local-files";', 'state.renderer="survey";')
    .replace('const demo=isSurvey?window.__SJTU_SURVEY_STORY__:window.__SJTU_LOCAL_FILE_DEMO__;', 'const demo=window.__SJTU_SURVEY_STORY__;')
    .replace('const className=isSurvey?"survey-story-host":"local-file-host";', 'const className="survey-story-host";')
    .replace('setStatus(module,"ready",isSurvey?"AI 网页动画与问卷已就绪":"本机文件阅读器已就绪");', 'setStatus(module,"ready","AI 网页动画与问卷已就绪");')
    .replace('    if(active?.id==="resources")window.__SJTU_LOCAL_FILE_DEMO__?.pause();\n', '')
    .replace('window.__SJTU_LOCAL_FILE_DEMO__?.cleanup();', '')
    .replace('window.__SJTU_RESTORE_FILE_FETCH__?.();', '')
    .replace('previewDocumentReady:active?.id==="resources"?Boolean(window.__SJTU_LOCAL_FILE_DEMO__?.snapshot().ready):', 'previewDocumentReady:')
    .replace('if (!scene || module.id === "resources" || scene.id === "survey-story")', 'if (!scene || scene.id === "survey-story")')
    .replace('scene?.id || "local-files"', 'scene?.id || "survey-story"');
  if (html.includes('/* sjtu-survey-animation-adapter */')) return removeLocalFiles(stabilizeGallery(html));
  html = html.replace(/    \/\* sjtu-recording-adapter \*\/[\s\S]*?(?=    live.hidden = false;\n    live.inert = true;\n    live.dataset.manual)/, '');
  const activation = '    live.hidden = false;\n    live.inert = true;\n    live.dataset.manual = String(!autoplay);';
  if (html.split(activation).length !== 2) throw new Error('无法唯一定位宿主激活');
  const adapter = [
    '    /* sjtu-survey-animation-adapter */',
    '    if (module.id === "assistant") {',
    '      let select=state.page.querySelector(".ai-demo-select");',
    '      if(!select){',
    '        const label=document.createElement("label");label.className="ai-demo-picker";label.textContent="AI 功能演示";',
    '        select=document.createElement("select");select.className="ai-demo-select";select.setAttribute("aria-label","选择 AI 功能演示");',
    '        for(const scene of module.scenes){const option=document.createElement("option");option.value=scene.id;option.textContent=scene.name||scene.title||scene.id;select.append(option);}',
    '        select.addEventListener("change",()=>{halt("切换场景，已停止旧操作",false);state.scene=select.value;activate(module,false,true);});',
    '        label.append(select);state.page.querySelector(".story-copy>p").after(label);',
    '      }',
    '      select.value=state.scene;',
    '    }',
    '    const isSurvey=module.id==="assistant" && state.scene==="survey-story";',
    '    if(module.id==="resources" || isSurvey){',
    '      live.hidden=true;live.inert=true;frameDocument=null;',
    '      state.renderer=isSurvey?"survey":"local-files";state.page.dataset.domDemo=state.renderer;',
    '      updateRecords(module,[]);const started=performance.now();',
    '      function openDomDemo(){',
    '        if(closed || active!==module || token!==sequence)return;',
    '        const demo=isSurvey?window.__SJTU_SURVEY_STORY__:window.__SJTU_LOCAL_FILE_DEMO__;',
    '        if(!demo){if(performance.now()-started>15000)setStatus(module,"failed","演示暂未打开，请重试");else readyTimer=setTimeout(openDomDemo,80);return;}',
    '        try{',
    '          const className=isSurvey?"survey-story-host":"local-file-host";let host=state.slot.querySelector("."+className);',
    '          if(!host){host=document.createElement("div");host.className=className;state.slot.append(host);}host.hidden=false;',
    '          demo.mount(host);demo.activate({autoplay:Boolean(autoplay)});state.slot.querySelector(".story-wait")?.setAttribute("hidden","");',
    '          setStatus(module,"ready",isSurvey?"AI 网页动画与问卷已就绪":"本机文件阅读器已就绪");',
    '        }catch(error){setStatus(module,"failed",String(error.message||error));}',
    '      }',
    '      openDomDemo();return;',
    '    }',
    '    state.renderer="gallery";delete state.page.dataset.domDemo;',
    '    const surveyHost=state.slot.querySelector(".survey-story-host");if(surveyHost)surveyHost.hidden=true;',
  ].join('\n') + '\n';
  html = html.replace(activation,adapter+activation);
  html = html.replace('    if (active?.id === "resources") window.__SJTU_RECORDING_DEMO__?.pause();','    if(active?.id==="resources")window.__SJTU_LOCAL_FILE_DEMO__?.pause();\n    if(active?.id==="assistant")window.__SJTU_SURVEY_STORY__?.pause();');
  html = html.replace('window.__SJTU_RECORDING_DEMO__?.cleanup();','window.__SJTU_LOCAL_FILE_DEMO__?.cleanup();window.__SJTU_SURVEY_STORY__?.cleanup();');
  html = html.replace('scene?.id || "recording-flow"','scene?.id || "local-files"');
  html = html.replace('if (!scene || module.id === "resources")','if (!scene || module.id === "resources" || scene.id === "survey-story")');
  html = html.replace('resources: "从本机附件\\n到问卷发布",','resources: "本机文件\\n直接接着读",');
  html = html.replace('"回看真实操作流程，也可以选择自己的文件，在页面内直接预览。"','"选择或拖入自己的文件，直接在页面内阅读。"');
  html = html.replace('["assistant", "AI 与作品", "AI 仿真生成作品，预览后可确认保存。", "system-ai-artworks",','["assistant", "AI 与作品", "把附件交给 AI，从读取、整理到问卷发布；也可以继续体验聊天与作品。", "survey-story",');
  html = html.replace('assistant: "从一个问题\\n到一份作品",','assistant: "从一份附件\\n到一份问卷",');
  const items='    const items = scenes.filter(scene => ids.includes(scene.id) || id === "resources" && scene.id.startsWith("resource-"));';
  html=html.replace(items,items+'\n    if(id==="assistant")items.unshift({id:"survey-story",name:"附件生成问卷 · 实际流程还原",description:"读取附件、整理题目、保存发布与问卷试看",steps:[],renderer:"dom"});');
  html=html.replace('playbackFactory(api().scenes.find(scene=>scene.id===(sceneId||states.get(id).scene)),module)','playbackFactory(module.scenes.find(scene=>scene.id===(sceneId||states.get(id).scene)),module)');
  html=html.replace('plannedStepCount:active ?','plannedStepCount:active?.id==="assistant" && states.get("assistant").scene==="survey-story" ? 0 : active ?');
  const ready='previewDocumentReady:!!frameDocument && frameDocument === root.querySelector("iframe.gallery-frame")?.contentDocument && Boolean(api()?.snapshot().ready)';
  html=html.replace(ready,'renderer:active?states.get(active.id).renderer||"gallery":"none",survey:window.__SJTU_SURVEY_STORY__?.snapshot()||null,previewDocumentReady:active?.id==="resources"?Boolean(window.__SJTU_LOCAL_FILE_DEMO__?.snapshot().ready):active?.id==="assistant"&&states.get("assistant").scene==="survey-story"?Boolean(window.__SJTU_SURVEY_STORY__?.snapshot().ready):!!frameDocument && frameDocument === root.querySelector("iframe.gallery-frame")?.contentDocument && Boolean(api()?.snapshot().ready)');
  html=html.replace('states.get(id).scene=sceneId;activate(module,autoplay,true);','if(active===module)halt("切换场景，已停止旧操作",false);states.get(id).scene=sceneId;activate(module,autoplay,true);');
  return removeLocalFiles(stabilizeGallery(html));
}
