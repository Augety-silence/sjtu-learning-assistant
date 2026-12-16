/** 给加载后的 Gallery 模块增加可独立挂载的实例；不修改资源字典。 */
function taskGalleryAdapter(ze, l, Tt) {
  let taskGallerySequence = 0;
  function bindTaskGalleryApi(element, api) {
    const container = element?.closest('[data-sjtu-task-gallery-instance]');
    const instance = container?.__sjtuTaskGalleryInstance__;
    if (instance && !instance.disposed) {
      instance.api = api;
      if (container.dataset.taskPreparation !== 'true') window.__SJTU_GALLERY__ = api;
    }
    return instance;
  }
  // Gallery 的组件 effect 会在同一派生模块内调用这个函数。
  void bindTaskGalleryApi;
  function mountTaskGallery(container) {
    if (!container || container.ownerDocument !== document || !container.isConnected) {
      throw new TypeError('Gallery 实例需要当前页面中已连接的容器。');
    }
    if (container.__sjtuTaskGalleryInstance__) throw new Error('这个容器已经挂载 Gallery。');
    container.dataset.sjtuTaskGalleryInstance = String(++taskGallerySequence);
    const reactRoot = ze.createRoot(container);
    const instance = {
      container,
      api: null,
      disposed: false,
      getApi() { return instance.disposed ? null : instance.api; },
      dispose() {
        if (instance.disposed) return;
        instance.disposed = true;
        try { instance.api?.pause(); }
        finally {
          try { reactRoot.unmount(); }
          finally {
            instance.api = null;
            delete container.__sjtuTaskGalleryInstance__;
            container.removeAttribute('data-sjtu-task-gallery-instance');
            container.remove();
          }
        }
      }
    };
    container.__sjtuTaskGalleryInstance__ = instance;
    try { reactRoot.render(l.jsx(Tt, {})); }
    catch (error) { instance.dispose(); throw error; }
    return instance;
  }
  window.__SJTU_TASK_GALLERY_MOUNT__ = mountTaskGallery;
  const taskGalleryHost = document.getElementById('root');
  if (taskGalleryHost) {
    const container = document.createElement('div');
    container.className = 'task-gallery-container';
    container.style.cssText = 'width:100%;min-width:0';
    taskGalleryHost.replaceChildren(container);
    window.__SJTU_TASK_GALLERY_INSTANCE__ = mountTaskGallery(container);
  }
}

function taskGallerySource(path, code, adapter) {
  if (!/^assets\/product-gallery-[^/]+\.js$/.test(path)) return code;
  const entry = 'const Ne=document.getElementById("root");Ne&&ze.createRoot(Ne).render(l.jsx(Tt,{}));';
  const effectStart = 'h.useEffect(()=>(window.__SJTU_GALLERY__={';
  const effectEnd = '},()=>{B(),delete window.__SJTU_GALLERY__}),[ke,B,W])';
  if (code.split(entry).length !== 2 || code.split(effectStart).length !== 2 || code.split(effectEnd).length !== 2) {
    throw new Error('Gallery 模块的挂载或实例接口位置不唯一，无法安全适配。');
  }
  return code.replace(effectStart, 'h.useEffect(()=>{const element=X.current;const api={')
    .replace(effectEnd, '};const instance=bindTaskGalleryApi(element,api);return()=>{B();if(instance?.api===api)instance.api=null;if(window.__SJTU_GALLERY__===api)delete window.__SJTU_GALLERY__};},[ke,B,W])')
    .replace(entry, adapter);
}

export function enhanceTaskGallery(input) {
  if (typeof input !== 'string') throw new TypeError('Gallery 增强需要 HTML 字符串。');
  let html = input.replace(/\n[ \t]*\/\* sjtu-task-gallery-start \*\/[\s\S]*?\/\* sjtu-task-gallery-end \*\/\n/g, '')
    .replace(/\n[ \t]*\/\* sjtu-task-gallery-derive \*\/ code = taskGallerySource\(path, code, taskGalleryAdapterSource\);/g, '');
  const functionAnchor = 'function resourceUrl(path){';
  const blobAnchor = '  const url=URL.createObjectURL(new Blob([code],{type:"text/javascript"}));';
  if (html.split(functionAnchor).length !== 2 || html.split(blobAnchor).length !== 2) {
    throw new Error('无法唯一定位 HTML 的模块加载器。');
  }
  const source = taskGalleryAdapter.toString();
  const adapter = source.slice(source.indexOf('{') + 1, source.lastIndexOf('}'));
  const modules = [...html.matchAll(/"(assets\/product-gallery-[^"/]+\.js)":\{"mime":"text\/javascript","data":"([^"]+)"/g)];
  if (modules.length !== 1) throw new Error('无法唯一定位原 Gallery 入口资源。');
  // 构建时先校验原入口；实际替换发生在依赖 URL 解析后的派生代码中。
  taskGallerySource(modules[0][1], Buffer.from(modules[0][2], 'base64').toString('utf8'), adapter);
  const extension = '\n  /* sjtu-task-gallery-start */\n  const taskGalleryAdapterSource = ' + JSON.stringify(adapter) + ';\n' + taskGallerySource.toString() + '\n  /* sjtu-task-gallery-end */\n';
  html = html.replace(/\n[ \t]+\n(?=[ \t]*function resourceUrl\(path\)\{)/g, '\n\n');
  html = html.replace(/^[ \t]*function resourceUrl\(path\)\{/m, extension + functionAnchor);
  return html.replace(blobAnchor, '  /* sjtu-task-gallery-derive */ code = taskGallerySource(path, code, taskGalleryAdapterSource);\n' + blobAnchor);
}
