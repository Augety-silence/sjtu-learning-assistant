/* 真实录屏与浏览器本地文件阅读；不修改应用网络或原始演示状态。 */
(function () {
  'use strict';
  if (window.__SJTU_RECORDING_DEMO__) window.__SJTU_RECORDING_DEMO__.cleanup();
  var script = document.currentScript, base = new URL('.', script && script.src || document.baseURI);
  var CHAPTERS = [[0, '附件与指令'], [2, '发送与读取'], [10, '解析问卷'], [150, '确认会话'], [205, '保存问卷'], [211, '发布问卷'], [245, '生成结果'], [284, '查看填写链接'], [292, '应用内浏览器'], [296, '扩大与滚动问卷']];
  var ACCEPT = '.pdf,.docx,.pptx,.png,.jpg,.jpeg,.md,.txt,.xlsx';
  var host = null, root = null, video = null, ui = {}, listeners = [], observer = null, entries = [];
  var mode = 'recording', active = false, closed = true, sourceLoaded = false, selected = null, error = '', previewKind = null;
  var generation = 0, task = null, nativeRoot = null, nativeObserver = null, objectURL = null, desiredTime = null, instance = 0;
  var reduced = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  function element(tag, className, text) { var node = document.createElement(tag); if (className) node.className = className; if (text !== undefined) node.textContent = text; return node; }
  function on(target, name, fn, options) { target.addEventListener(name, fn, options); listeners.push(function () { target.removeEventListener(name, fn, options); }); }
  function button(text, fn, className) { var node = element('button', className || 'rd-button', text); node.type = 'button'; on(node, 'click', fn); return node; }
  function seconds(value) { var n = Math.max(0, Math.floor(value || 0)); return String(Math.floor(n / 60)).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0'); }
  function duration() { return video && Number.isFinite(video.duration) ? video.duration : 302.72; }
  function chapterIndex() { var time = video && video.currentTime || 0, i = 0; while (i < CHAPTERS.length - 1 && time >= CHAPTERS[i + 1][0]) i++; return i; }
  function snapshot() { return { ready: !!root && !closed, mode: mode, playing: !!video && !video.paused && !video.ended, chapter: CHAPTERS[chapterIndex()][1], fileCount: entries.length, previewKind: previewKind, error: error || null }; }
  function recordingStatus(text) { if (ui.recordStatus) ui.recordStatus.textContent = text; }
  function updatePlayback() {
    if (!video || !ui.play) return;
    var playing = !video.paused && !video.ended;
    ui.play.textContent = playing ? '暂停' : video.ended ? '重新播放' : '播放';
    ui.play.setAttribute('aria-label', playing ? '暂停录屏' : video.ended ? '重新播放录屏' : '播放录屏');
    ui.time.textContent = seconds(video.currentTime) + ' / ' + seconds(duration());
    ui.seek.max = String(duration()); ui.seek.value = String(video.currentTime || 0);
    ui.seek.setAttribute('aria-valuetext', seconds(video.currentTime) + '，共 ' + seconds(duration()));
    ui.chapters.forEach(function (node, i) { if (i === chapterIndex()) node.setAttribute('aria-current', 'step'); else node.removeAttribute('aria-current'); });
  }
  function loadSource() { if (!video || sourceLoaded) return; sourceLoaded = true; video.src = new URL('recording-flow.mp4', base).href; video.load(); }
  function pausePlayback() { if (video) video.pause(); updatePlayback(); }
  async function play() {
    if (closed || !video || mode !== 'recording') return;
    active = true; loadSource();
    if (video.ended) video.currentTime = 0;
    try { await video.play(); if (closed || !active || mode !== 'recording' || document.hidden) pausePlayback(); }
    catch (failure) { if (failure.name === 'NotAllowedError' || failure.name === 'AbortError') recordingStatus('点击播放，继续观看完整流程。'); else { error = '录屏暂时无法播放，请重试。'; recordingStatus(error); } }
  }
  function seekTo(time) {
    if (closed || !video) return;
    active = true; loadSource(); desiredTime = Math.max(0, Math.min(duration(), Number(time) || 0));
    if (video.readyState >= 1) { video.currentTime = desiredTime; desiredTime = null; }
    updatePlayback();
  }
  function cancelPreview() {
    generation++;
    if (task) { if (selected && selected.status === '正在读取') selected.status = '待预览'; task.abort(); task = null; }
    if (nativeObserver) { nativeObserver.disconnect(); nativeObserver = null; }
    if (nativeRoot) { nativeRoot.unmount(); nativeRoot = null; }
    if (objectURL) { URL.revokeObjectURL(objectURL); objectURL = null; }
    previewKind = null;
    if (ui.preview) ui.preview.replaceChildren();
  }
  function setMode(next) {
    if (closed || ['recording', 'files'].indexOf(next) === -1) return;
    mode = next; error = ''; pausePlayback();
    ui.recordTab.setAttribute('aria-selected', String(next === 'recording')); ui.filesTab.setAttribute('aria-selected', String(next === 'files'));
    ui.recordTab.tabIndex = next === 'recording' ? 0 : -1; ui.filesTab.tabIndex = next === 'files' ? 0 : -1;
    ui.recordPanel.hidden = next !== 'recording'; ui.filesPanel.hidden = next !== 'files';
    if (next === 'recording') { cancelPreview(); if (active) loadSource(); }
    else if (selected) openFile(selected); else showEmpty();
  }
  function showEmpty() { if (ui.preview) ui.preview.replaceChildren(element('p', 'rd-empty', '选择一个文件，开始阅读。')); ui.fileStatus.textContent = '支持 PDF、Word、PPT、图片、文本与 Excel。'; }
  function fileSize(value) { return value < 1024 * 1024 ? Math.max(1, Math.round(value / 1024)) + ' KB' : (value / (1024 * 1024)).toFixed(1) + ' MB'; }
  function renderFiles() {
    ui.fileList.replaceChildren(); ui.fileCount.textContent = entries.length ? entries.length + ' 个文件' : '尚未选择文件';
    if (ui.closePreview) ui.closePreview.disabled = !selected;
    entries.forEach(function (entry) {
      var row = element('div', 'rd-file-row'), pick = element('button', 'rd-file-pick'); pick.type = 'button'; pick.title = entry.file.name;
      pick.setAttribute('aria-pressed', String(selected === entry));
      pick.append(element('span', 'rd-file-name', entry.file.name), element('span', 'rd-file-meta', fileSize(entry.file.size) + ' · ' + entry.status));
      pick.onclick = function () { openFile(entry); };
      var close = element('button', 'rd-file-close', '移除'); close.type = 'button'; close.setAttribute('aria-label', '移除 ' + entry.file.name); close.onclick = function () { removeFile(entry); };
      row.append(pick, close); ui.fileList.append(row);
    });
  }
  function addFiles(files) {
    if (closed) return;
    var first = null;
    Array.prototype.forEach.call(files || [], function (file) {
      if (!(file instanceof File)) return;
      var duplicate = entries.find(function (entry) { return entry.file.name === file.name && entry.file.size === file.size && entry.file.lastModified === file.lastModified; });
      if (duplicate) { if (!first) first = duplicate; return; }
      var extension = (file.name.match(/\.([^.]*)$/) || [0, ''])[1].toLowerCase();
      var entry = { file: file, extension: extension, status: '待预览' }; entries.push(entry); if (!first) first = entry;
    });
    renderFiles(); if (first) openFile(first);
  }
  function removeFile(entry) {
    var index = entries.indexOf(entry); if (index < 0) return;
    entries.splice(index, 1);
    if (selected === entry) { cancelPreview(); selected = null; error = ''; if (entries.length) openFile(entries[Math.min(index, entries.length - 1)]); else showEmpty(); }
    renderFiles();
  }
  function read(file, type, signal) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      function abort() { reader.abort(); reject(new DOMException('读取已取消', 'AbortError')); }
      if (signal.aborted) { abort(); return; }
      signal.addEventListener('abort', abort, { once: true });
      function done() { signal.removeEventListener('abort', abort); }
      reader.onload = function () { done(); resolve(reader.result); };
      reader.onerror = function () { done(); reject(reader.error || new Error('无法读取文件')); };
      reader.onabort = function () { done(); reject(new DOMException('读取已取消', 'AbortError')); };
      if (type === 'data') reader.readAsDataURL(file); else reader.readAsArrayBuffer(file);
    });
  }
  async function readerModules() {
    if (typeof window.__SJTU_LOAD_FILE_PREVIEW__ !== 'function') throw new Error('阅读器尚未准备好，请稍后重试。');
    var modules = await window.__SJTU_LOAD_FILE_PREVIEW__();
    if (!modules || !modules.React || !modules.createRoot || !modules.FilePreviewContent) throw new Error('阅读器加载失败，请重试。');
    return modules;
  }
  function xml(text) { var doc = new DOMParser().parseFromString(text, 'application/xml'); if (doc.getElementsByTagName('parsererror').length) throw new Error('Excel 文件结构无法读取。'); return doc; }
  function nodes(parent, name) { return Array.prototype.slice.call(parent.getElementsByTagNameNS('*', name)); }
  function value(parent, name) { var node = nodes(parent, name)[0]; return node ? node.textContent : ''; }
  function columnNumber(reference) { var letters = (reference.match(/^[A-Za-z]+/) || ['A'])[0].toUpperCase(), n = 0; for (var i = 0; i < letters.length; i++) n = n * 26 + letters.charCodeAt(i) - 64; return n - 1; }
  async function spreadsheet(buffer, JSZip, signal) {
    if (!JSZip || typeof JSZip.loadAsync !== 'function') throw new Error('Excel 阅读组件未准备好。');
    var archive = await JSZip.loadAsync(buffer); signal.throwIfAborted();
    async function part(path, optional) { signal.throwIfAborted(); var file = archive.file(path); if (!file) { if (optional) return null; throw new Error('Excel 文件缺少必要的工作簿内容。'); } var text = await file.async('string'); signal.throwIfAborted(); if (text.length > 16000000) throw new Error('此工作表过大，请缩减后再预览。'); return xml(text); }
    var workbook = await part('xl/workbook.xml'), relationships = await part('xl/_rels/workbook.xml.rels');
    var stringsDoc = await part('xl/sharedStrings.xml', true), stylesDoc = await part('xl/styles.xml', true);
    var strings = stringsDoc ? nodes(stringsDoc, 'si').map(function (item) { return nodes(item, 't').map(function (text) { return text.textContent; }).join(''); }) : [];
    var links = new Map(); nodes(relationships, 'Relationship').forEach(function (item) { if (item.getAttribute('TargetMode') !== 'External') links.set(item.getAttribute('Id'), item.getAttribute('Target')); });
    var formats = new Map(), styles = [];
    if (stylesDoc) { nodes(stylesDoc, 'numFmt').forEach(function (item) { formats.set(Number(item.getAttribute('numFmtId')), item.getAttribute('formatCode') || ''); }); var xfs = nodes(stylesDoc, 'cellXfs')[0]; styles = xfs ? nodes(xfs, 'xf').map(function (item) { return Number(item.getAttribute('numFmtId')); }) : []; }
    function display(raw, cell) {
      var type = cell.getAttribute('t');
      if (type === 's') { var index = Number(raw); if (!Number.isInteger(index) || strings[index] === undefined) throw new Error('Excel 共享字符串索引无效。'); return strings[index]; }
      if (type === 'inlineStr') return nodes(cell, 't').map(function (item) { return item.textContent; }).join('');
      if (type === 'b') return raw === '1' ? 'TRUE' : 'FALSE';
      if (!raw || type === 'str' || type === 'e' || !Number.isFinite(Number(raw))) return raw;
      var number = Number(raw), formatID = styles[Number(cell.getAttribute('s')) || 0] || 0, format = formats.get(formatID) || '';
      if ((formatID >= 14 && formatID <= 22) || (formatID >= 45 && formatID <= 47) || /[ymd]/i.test(format.replace(/\[[^\]]*\]|"[^"]*"|\\./g, ''))) {
        var date1904 = nodes(workbook, 'workbookPr')[0], epoch = date1904 && date1904.getAttribute('date1904') === '1' ? Date.UTC(1904, 0, 1) : Date.UTC(1899, 11, 30);
        var serial = number + (epoch === Date.UTC(1899, 11, 30) && number < 60 ? 1 : 0);
        var date = new Date(epoch + serial * 86400000); return Number.isFinite(date.getTime()) ? date.toISOString().slice(0, number % 1 ? 19 : 10).replace('T', ' ') : raw;
      }
      if (formatID === 9 || formatID === 10 || format.indexOf('%') >= 0) return (number * 100).toFixed(formatID === 10 || format.indexOf('.0') >= 0 ? 2 : 0) + '%';
      if (formatID === 2 || formatID === 4 || /0\.00/.test(format)) return number.toFixed(2);
      return raw;
    }
    var sheets = [], truncated = false, sheetNodes = nodes(workbook, 'sheet');
    for (var s = 0; s < Math.min(20, sheetNodes.length); s++) {
      var sheet = sheetNodes[s], target = links.get(sheet.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships', 'id') || sheet.getAttribute('r:id'));
      if (!target) throw new Error('Excel 工作表关系无法读取。');
      var path = target.charAt(0) === '/' ? target.slice(1) : new URL(target, 'https://archive.invalid/xl/').pathname.slice(1);
      var doc = await part(path), rows = [], cells = [], columns = 0;
      nodes(doc, 'row').forEach(function (row) {
        var rowIndex = Math.max(0, Number(row.getAttribute('r') || rows.length + 1) - 1);
        if (rowIndex >= 2000) { truncated = true; return; }
        var values = [], metadata = [];
        nodes(row, 'c').forEach(function (cell) {
          var index = columnNumber(cell.getAttribute('r') || 'A'); if (index >= 100) { truncated = true; return; }
          var formula = value(cell, 'f'), formatted = display(value(cell, 'v'), cell);
          values[index] = formatted || (formula ? '=' + formula : ''); metadata[index] = { display: values[index], formula: formula || undefined }; columns = Math.max(columns, index + 1);
        });
        rows[rowIndex] = values; cells[rowIndex] = metadata;
      });
      for (var r = 0; r < rows.length; r++) { if (!rows[r]) rows[r] = []; if (!cells[r]) cells[r] = []; for (var c = 0; c < columns; c++) { if (rows[r][c] === undefined) rows[r][c] = ''; if (!cells[r][c]) cells[r][c] = { display: '' }; } }
      sheets.push({ name: sheet.getAttribute('name') || '工作表 ' + (s + 1), rows: rows, cells: cells, column_count: Math.max(1, columns) });
    }
    if (!sheets.length) throw new Error('Excel 文件中没有可读取的工作表。');
    return { sheets: sheets, truncated: truncated || sheetNodes.length > 20 };
  }
  async function openFile(entry) {
    if (closed || mode !== 'files') return;
    cancelPreview(); selected = entry; error = ''; var token = generation, controller = new AbortController(); task = controller;
    var extension = entry.extension; entry.status = '正在读取'; renderFiles(); ui.fileStatus.textContent = '正在读取 ' + entry.file.name; ui.preview.append(element('p', 'rd-empty', '正在打开文件…'));
    function valid() { return !closed && token === generation && mode === 'files'; }
    try {
      if (['pdf', 'docx', 'pptx', 'png', 'jpg', 'jpeg', 'md', 'txt', 'xlsx'].indexOf(extension) < 0) throw new Error('暂不支持此格式，请选择 PDF、DOCX、PPTX、图片、文本或 XLSX。');
      if (!entry.file.size) throw new Error('文件为空，请选择有内容的文件。');
      if (entry.file.size > 64 * 1024 * 1024) throw new Error('文件超过 64 MB，请缩小文件后重试。');
      if (['png', 'jpg', 'jpeg'].indexOf(extension) >= 0) {
        var image = element('img', 'rd-local-image'); image.alt = entry.file.name; objectURL = URL.createObjectURL(entry.file); image.src = objectURL;
        await image.decode(); if (!valid()) return; ui.preview.replaceChildren(image); previewKind = 'image'; entry.status = '图片预览';
      } else if (extension === 'md' || extension === 'txt') {
        if (entry.file.size > 8 * 1024 * 1024) throw new Error('文本超过 8 MB，请缩小后再阅读。');
        var textBuffer = await read(entry.file, 'buffer', controller.signal), text;
        try { text = new TextDecoder('utf-8', { fatal: true }).decode(textBuffer); } catch (_) { throw new Error('文本不是有效的 UTF-8 编码，请另存为 UTF-8 后重试。'); }
        if (!valid()) return; ui.preview.replaceChildren(element('pre', 'rd-local-text', text)); previewKind = 'text'; entry.status = '文本预览';
      } else {
        var modules = await readerModules(); if (!valid()) return;
        var preview, note = '';
        if (extension === 'xlsx') { var buffer = await read(entry.file, 'buffer', controller.signal), result = await spreadsheet(buffer, modules.JSZip, controller.signal); preview = { kind: 'spreadsheet', name: entry.file.name, format: 'xlsx', sheets: result.sheets }; if (result.truncated) note = '；显示前 20 个工作表、2000 行和 100 列'; }
        else { var data = await read(entry.file, 'data', controller.signal); preview = extension === 'pdf' ? { kind: 'pdf', name: entry.file.name, data_url: data } : { kind: 'office', name: entry.file.name, format: extension, data_url: data }; }
        if (!valid()) return;
        var nativeHost = element('div', 'rd-native-preview'); nativeHost.setAttribute('data-ui-release', '2');
        var shadow = nativeHost.attachShadow({ mode: 'open' });
        var style = element('style'); style.textContent = (modules.cssText || '') + '\n:host{display:block;height:100%;min-height:0;color:#171717;background:#fff}.rd-reader-root{height:100%;min-height:0}.rd-native-error{padding:24px;color:#444;overflow-wrap:anywhere}';
        var readerHost = element('div', 'rd-reader-root'); shadow.append(style, readerHost); ui.preview.replaceChildren(nativeHost);
        function nativeFailure(message) { if (!valid()) return; var next = message || '阅读器无法预览此文件。'; if (error === next && entry.status === '预览失败') return; error = next; entry.status = '预览失败'; ui.fileStatus.textContent = error; renderFiles(); }
        if (window.MutationObserver) {
          nativeObserver = new MutationObserver(function () {
            if (!valid()) return;
            var alert = shadow.querySelector('.pdf-search-preview .preview-error[role="alert"],.pdf-rendered-page [role="alert"],.office-preview .preview-error[role="alert"]');
            if (alert) nativeFailure(alert.textContent.trim());
          });
          nativeObserver.observe(shadow, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['class', 'role'] });
        }
        var NativeContent = modules.FilePreviewContent, ReaderView = NativeContent;
        if (modules.React.Component) {
          class PreviewBoundary extends modules.React.Component {
            constructor(props) { super(props); this.state = { failure: null }; }
            static getDerivedStateFromError(failure) { return { failure: failure }; }
            componentDidCatch(failure) { nativeFailure(failure.message || '阅读器无法预览此文件。'); }
            render() { return this.state.failure ? modules.React.createElement('p', { className: 'rd-native-error' }, '此文件无法预览：' + (this.state.failure.message || '读取失败')) : modules.React.createElement(NativeContent, { preview: this.props.preview }); }
          }
          ReaderView = PreviewBoundary;
        }
        nativeRoot = modules.createRoot(readerHost); nativeRoot.render(modules.React.createElement(ReaderView, { preview: preview })); previewKind = preview.kind; entry.status = '阅读器预览'; ui.fileStatus.textContent = entry.file.name + note;
      }
      if (!valid()) return;
      task = null; renderFiles(); if (extension !== 'xlsx') ui.fileStatus.textContent = entry.file.name;
    } catch (failure) {
      if (!valid() || failure.name === 'AbortError') return;
      error = failure.message || '文件无法读取，请重新选择。'; entry.status = '读取失败'; task = null;
      if (objectURL) { URL.revokeObjectURL(objectURL); objectURL = null; }
      ui.preview.replaceChildren(element('p', 'rd-file-error', error), button('重试预览', function () { openFile(entry); })); ui.fileStatus.textContent = '未能打开 ' + entry.file.name; renderFiles();
    }
  }
  function mount(container) {
    if (!container || typeof container.appendChild !== 'function') return false;
    if (!closed && container === host && root && root.isConnected) return api;
    cleanup(); closed = false; host = container; instance++; mode = 'recording'; error = ''; sourceLoaded = false; active = false;
    root = element('section', 'recording-demo'); root.setAttribute('aria-label', '录屏流程与本机文件');
    var tabs = element('div', 'rd-tabs'); tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', '资料体验方式');
    ui.recordTab = button('真实流程', function () { setMode('recording'); }, 'rd-tab'); ui.filesTab = button('本机文件', function () { setMode('files'); }, 'rd-tab');
    [ui.recordTab, ui.filesTab].forEach(function (tab, i) { tab.setAttribute('role', 'tab'); tab.setAttribute('aria-selected', String(!i)); tab.tabIndex = i ? -1 : 0; tab.id = 'rd-tab-' + instance + '-' + i; tab.setAttribute('aria-controls', 'rd-panel-' + instance + '-' + i); });
    on(tabs, 'keydown', function (event) { if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return; event.preventDefault(); var next = mode === 'recording' ? 'files' : 'recording'; setMode(next); (next === 'files' ? ui.filesTab : ui.recordTab).focus(); });
    tabs.append(ui.recordTab, ui.filesTab); root.append(tabs);
    ui.recordPanel = element('div', 'rd-record-panel'); ui.filesPanel = element('div', 'rd-files-panel'); ui.filesPanel.hidden = true;
    [ui.recordPanel, ui.filesPanel].forEach(function (panel, i) { panel.id = 'rd-panel-' + instance + '-' + i; panel.setAttribute('role', 'tabpanel'); panel.setAttribute('aria-labelledby', 'rd-tab-' + instance + '-' + i); });
    var stage = element('div', 'rd-video-stage'); stage.tabIndex = 0; stage.setAttribute('aria-label', '真实录屏，空格播放或暂停，左右键跳转五秒');
    video = element('video', 'rd-video'); video.preload = 'metadata'; video.playsInline = true; video.muted = true; video.poster = new URL('recording-poster.webp', base).href; video.setAttribute('aria-label', '从附件指令到发布和填写问卷的完整录屏');
    stage.append(video); ui.recordPanel.append(stage);
    on(stage, 'keydown', function (event) { if (event.key === ' ') { event.preventDefault(); video.paused ? play() : pausePlayback(); } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') { event.preventDefault(); seekTo(video.currentTime + (event.key === 'ArrowLeft' ? -5 : 5)); } });
    var controls = element('div', 'rd-playback'); ui.play = button('播放', function () { video.paused ? play() : pausePlayback(); }, 'rd-play'); ui.time = element('span', 'rd-time');
    ui.seek = element('input', 'rd-seek'); ui.seek.type = 'range'; ui.seek.min = '0'; ui.seek.max = '302.72'; ui.seek.step = '.1'; ui.seek.value = '0'; ui.seek.setAttribute('aria-label', '录屏时间'); on(ui.seek, 'input', function () { seekTo(ui.seek.value); });
    var speed = element('select', 'rd-speed'); speed.setAttribute('aria-label', '播放速度'); [.5, 1, 1.5, 2, 4].forEach(function (rate) { var option = element('option', '', rate + '×'); option.value = String(rate); speed.append(option); }); speed.value = '1'; on(speed, 'change', function () { video.playbackRate = Number(speed.value); });
    var fullscreen = button('全屏观看', async function () {
      try {
        if (stage.requestFullscreen) await stage.requestFullscreen();
        else if (video.webkitEnterFullscreen) video.webkitEnterFullscreen();
        else recordingStatus('浏览器暂不支持全屏，可继续在当前页面观看。');
      } catch (_) { recordingStatus('全屏未能打开，可继续在当前页面观看或再次尝试。'); }
    }, 'rd-fullscreen');
    fullscreen.setAttribute('aria-label', '全屏观看录屏');
    controls.append(ui.play, ui.time, ui.seek, speed, fullscreen); ui.recordPanel.append(controls);
    var chapters = element('nav', 'rd-chapters'); chapters.setAttribute('aria-label', '录屏章节'); ui.chapters = CHAPTERS.map(function (chapter) { var node = button(seconds(chapter[0]) + ' ' + chapter[1], function () { seekTo(chapter[0]); }, 'rd-chapter'); chapters.append(node); return node; }); ui.recordPanel.append(chapters);
    ui.recordStatus = element('p', 'rd-record-status', '原始录屏完整回放 · 约 5 分钟'); ui.recordStatus.setAttribute('role', 'status'); ui.recordPanel.append(ui.recordStatus);
    ['timeupdate', 'play', 'pause', 'ended', 'ratechange'].forEach(function (event) { on(video, event, updatePlayback); });
    on(video, 'loadedmetadata', function () { if (desiredTime !== null) { video.currentTime = Math.min(duration(), desiredTime); desiredTime = null; } if (mode === 'recording') error = ''; updatePlayback(); });
    on(video, 'waiting', function () { recordingStatus('正在加载录屏…'); }); on(video, 'playing', function () { recordingStatus('原始录屏完整回放 · 按实际过程保留等待'); }); on(video, 'ended', function () { recordingStatus('完整流程已播放结束。'); });
    on(video, 'error', function () { var message = '录屏加载失败，请重新播放或稍后重试。'; if (mode === 'recording') error = message; recordingStatus(message); sourceLoaded = false; updatePlayback(); });
    var fileToolbar = element('div', 'rd-file-toolbar'); ui.input = element('input', 'rd-file-input'); ui.input.type = 'file'; ui.input.multiple = true; ui.input.accept = ACCEPT; ui.input.setAttribute('aria-label', '选择本机文件');
    var choose = button('选择文件', function () { ui.input.click(); });
    ui.closePreview = button('关闭预览', function () { cancelPreview(); selected = null; error = ''; showEmpty(); renderFiles(); });
    ui.fileCount = element('span', 'rd-file-count'); fileToolbar.append(choose, ui.closePreview, ui.input, ui.fileCount); ui.filesPanel.append(fileToolbar);
    on(ui.input, 'change', function () { addFiles(ui.input.files); ui.input.value = ''; });
    ui.drop = element('div', 'rd-drop', '也可以把文件拖到这里。文件只在当前浏览器读取。'); var depth = 0;
    on(ui.filesPanel, 'dragenter', function (event) { event.preventDefault(); depth++; ui.drop.classList.add('rd-dragging'); }); on(ui.filesPanel, 'dragover', function (event) { event.preventDefault(); if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy'; });
    on(ui.filesPanel, 'dragleave', function () { depth = Math.max(0, depth - 1); if (!depth) ui.drop.classList.remove('rd-dragging'); }); on(ui.filesPanel, 'drop', function (event) { event.preventDefault(); depth = 0; ui.drop.classList.remove('rd-dragging'); addFiles(event.dataTransfer && event.dataTransfer.files); }); ui.filesPanel.append(ui.drop);
    ui.fileList = element('div', 'rd-file-list'); ui.fileList.setAttribute('aria-label', '已选择的文件'); ui.filesPanel.append(ui.fileList);
    ui.preview = element('div', 'rd-file-preview'); ui.fileStatus = element('p', 'rd-file-status'); ui.fileStatus.setAttribute('role', 'status'); ui.filesPanel.append(ui.preview, ui.fileStatus); root.append(ui.recordPanel, ui.filesPanel); host.append(root); showEmpty(); renderFiles(); updatePlayback();
    on(document, 'visibilitychange', function () { if (document.hidden) pausePlayback(); }); on(window, 'pagehide', function (event) { if (event.persisted) pause(); else cleanup(); });
    if (window.IntersectionObserver) { observer = new IntersectionObserver(function (items) { if (items.some(function (item) { return !item.isIntersecting; })) { active = false; pausePlayback(); } }); observer.observe(host); }
    return api;
  }
  function activate(options) { if (closed) return false; active = true; if (mode === 'recording') { loadSource(); if (options && options.autoplay && !reduced.matches && !document.hidden) play(); } else if (selected && selected.status === '待预览') openFile(selected); return snapshot(); }
  function pause() { active = false; pausePlayback(); if (task && !closed) { cancelPreview(); renderFiles(); ui.preview.append(element('p', 'rd-empty', '读取已暂停，返回后继续。')); } return snapshot(); }
  function cleanup() {
    active = false; closed = true; cancelPreview();
    if (video) { video.pause(); video.removeAttribute('src'); video.load(); }
    if (observer) observer.disconnect(); observer = null; listeners.forEach(function (remove) { remove(); }); listeners = [];
    if (root) root.remove(); root = null; host = null; video = null; ui = {}; entries = []; selected = null; error = ''; desiredTime = null; sourceLoaded = false;
  }
  var api = { mount: mount, activate: activate, pause: pause, cleanup: cleanup, snapshot: snapshot };
  window.__SJTU_RECORDING_DEMO__ = api;
}());
