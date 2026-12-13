import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import {getScrollModules, getScrollPlaybackPlan} from "./product_gallery_scroll_content.mjs";

const ids = ["product-overview", "product-calendar", "product-messages", "product-assignments", "product-materials", "product-videos", "product-backup", "product-knowledge", "product-ai-chat", "product-settings", "product-campus-web", "product-empty", "product-error", "product-loading", "fixture-bugfix-native-check", "fixture-control-audit-check", "fixture-form-audit-check", "fixture-knowledge-reader-audit", "fixture-knowledge-results-smoke", "fixture-preview-native-check", "fixture-refinement-check", "fixture-scroll-motion-check", "fixture-slide-search-check", "fixture-transcript-reader-audit", "fixture-v2-matrix", "fixture-v2-visual-audit", "fixture-ai-execution", "fixture-aime-execution", "fixture-chat-steering", "fixture-content-search", "fixture-current-term-md", "fixture-financial-excel", "fixture-markdown-progress", "fixture-mcp-config", "fixture-message-center", "fixture-office-output", "fixture-subtitle-player", "fixture-ui-hardening", "system-mail-send", "resource-local-duality", "resource-local-modeling-syllabus", "resource-local-macro-slides", "resource-local-db-schema", "resource-local-study-workbook", "resource-local-db-recovery-md", "system-ai-community-sidebar", "system-ai-artworks", "system-settings-general", "system-settings-ai", "system-ai-workspace", "system-ai-mcp", "workflow-cloud-backup", "workflow-knowledge-sync", "workflow-media-cancel", "workflow-media-results", "product-calendar-connect", "product-timetable-import", "system-assignment-url", "system-assignment-file"];
const scenes = ids.map(id => ({id, name: id, steps: [{id: "open", label: "打开页面"}]}));

test("13 个功能模块使用两行收益型中文标题与一句短说明", () => {
  const modules = getScrollModules(scenes);
  assert.equal(modules.length, 13);
  for (const module of modules) {
    const lines = module.headline.split("\n");
    assert.equal(lines.length, 2);
    assert.ok(lines.every(line => line.length > 0 && line.length <= 7), module.id);
    assert.notEqual(module.headline, module.title);
    assert.ok(module.description.length <= 24, module.id + ":" + module.description.length);
    assert.equal((module.description.match(/。/g) || []).length, 1);
    assert.ok(!/https?:\/\/|采集|步骤|夹具|字节|SHA|缓存|SSH|口碑|下载量|使用量|千万|百万/.test(module.headline + module.description));
  }
  assert.equal(modules[0].headline, "上海交通大学\n学习助手");
  assert.ok(modules[0].description.includes("课程") && modules[0].description.includes("资料") && modules[0].description.includes("日程") && modules[0].description.includes("一个入口"));
  assert.ok(modules.find(module => module.id === "assistant").description.includes("仿真"));
  assert.ok(modules.find(module => module.id === "media").description.includes("仿真"));
});

test("所有既有入口唯一归属，新入口仍可在模块模型中保留", () => {
  const modules = getScrollModules(scenes);
  const assigned = modules.flatMap(module => module.scenes.map(scene => scene.id));
  assert.equal(ids.length, 59);
  assert.equal(assigned.length, ids.length);
  assert.equal(new Set(assigned).size, ids.length);
  assert.deepEqual(new Set(assigned), new Set(ids));
  const extra = {id: "new-unknown-entry", name: "新增入口", steps: []};
  assert.ok(getScrollModules([...scenes, extra]).find(module => module.id === "settings").scenes.includes(extra));
  assert.equal(modules.find(module => module.id === "resources").scenes.length, 6);
});

test("默认文档展示只在首次和第三次保留自动关键词搜索", () => {
  const modules = getScrollModules(scenes);
  assert.deepEqual(modules.filter(module => module.documentSearch).map(module => [module.id, module.documentAppearance]), [["materials", 1], ["knowledge", 3]]);
  assert.equal(modules.find(module => module.id === "resources").documentSearch, false);
  assert.equal(modules.find(module => module.id === "resources").documentAppearance, 2);
  for (const id of ["media", "assistant", "cloud"]) assert.equal(modules.find(module => module.id === id).documentSearch, false);
});

test("保留原场景和步骤引用，展示策略不改手动能力", () => {
  const baseline = JSON.stringify(scenes);
  const modules = getScrollModules(scenes);
  for (const module of modules) {
    for (const scene of module.scenes) assert.equal(scene, scenes.find(original => original.id === scene.id));
  }
  assert.equal(JSON.stringify(scenes), baseline);
});

test("模块工厂可在独立 HTML realm 中直接序列化运行", () => {
  const result = vm.runInNewContext("(" + getScrollModules.toString() + ")(scenes)", {scenes});
  assert.deepEqual(JSON.parse(JSON.stringify(result)), JSON.parse(JSON.stringify(getScrollModules(scenes))));
});

const documentSteps = [
  {kind: "click", selector: ".v2-material-row button", label: "打开文件"},
  {kind: "observe", selector: ".pdf-rendered-page canvas", readiness: "pdf-painted", label: "实际PDF已绘制"},
  {kind: "input", selector: "input[aria-label='搜索文档正文']", value: "课程"},
  {kind: "observe", selector: "button[aria-label='下一个匹配']:enabled"},
  {kind: "observe", selector: ".content-search-count", text: "1 /"},
  {kind: "observe", selector: "mark[data-search-current='true']"},
  {kind: "click", selector: "button[aria-label='下一个匹配']"},
  {kind: "observe", selector: ".content-search-count", text: "2 /"},
  {kind: "observe", selector: "mark[data-search-current='true']"},
  {kind: "click", selector: "button[aria-label='上一个匹配']"},
  {kind: "observe", selector: ".content-search-count", text: "1 /"},
  {kind: "input", selector: "input[aria-label='搜索文档正文']", value: "不存在的关键词"},
  {kind: "observe", selector: ".content-search-count", text: "0 / 0"},
  {kind: "click", selector: "button[aria-label='清除搜索']"},
  {kind: "input", selector: "input[aria-label='搜索文档正文']", value: "课程"},
  {kind: "click", selector: "button[aria-label='下一个匹配']"},
  {kind: "observe", selector: ".content-search-count", text: "2 /"},
  {kind: "click", selector: "button[aria-label='关闭文件预览']"},
  {kind: "observe", selector: "[aria-label='关闭文件预览']", absent: true},
  {kind: "click", selector: "button", text: "确认写入"},
  {kind: "observe", selector: ".ai-file-change", text: "已写入"},
  {kind: "click", selector: "button", text: "另存为"},
  {kind: "observe", selector: "[role='dialog']", text: "已发起下载"},
];

test("首次和第三次自动演示只保留一轮关键词与下一匹配", () => {
  const scene = {id: "document", steps: documentSteps};
  const plan = getScrollPlaybackPlan(scene, {documentSearch: true});
  assert.deepEqual(plan.stepIndices, [0, 1, 2, 3, 4, 5, 6, 7, 8, 17, 18, 19, 20, 21, 22]);
  assert.equal(plan.total, 15);
  const picked = plan.stepIndices.map(index => scene.steps[index]);
  assert.equal(picked.filter(step => step.kind === "input").length, 1);
  assert.equal(picked.filter(step => step.kind === "click" && step.selector.includes("下一个匹配")).length, 1);
  assert.ok(picked.some(step => step.text === "已发起下载"));
});

test("其他模块移除搜索动作及依赖断言，保留绘制、关闭、确认和下载", () => {
  const scene = {id: "document", steps: documentSteps};
  const baseline = JSON.stringify(scene);
  const plan = getScrollPlaybackPlan(scene, {documentSearch: false});
  assert.deepEqual(plan.stepIndices, [0, 1, 17, 18, 19, 20, 21, 22]);
  assert.equal(plan.sceneId, scene.id);
  assert.equal(JSON.stringify(scene), baseline);
});

test("课程列表、水源与字幕搜索保持可演示", () => {
  const steps = [
    {kind: "input", selector: "input[aria-label='搜索资料']", value: "文本"},
    {kind: "observe", selector: ".v2-material-row", text: "文本分析"},
    {kind: "input", selector: "input[aria-label='搜索水源话题']", value: "课程"},
    {kind: "click", selector: ".video-transcript-segment:nth-child(2)"},
  ];
  assert.deepEqual(getScrollPlaybackPlan({id: "other-search", steps}, {documentSearch: false}).stepIndices, [0, 1, 2, 3]);
});

test("只裁剪每个文档搜索子流程，不跨过文档关闭删除后续产物", () => {
  const steps = [...documentSteps, ...documentSteps];
  const plan = getScrollPlaybackPlan({id: "two-artworks", steps}, {documentSearch: false});
  assert.deepEqual(plan.stepIndices, [0, 1, 17, 18, 19, 20, 21, 22, 23, 24, 40, 41, 42, 43, 44, 45]);
});

test("播放计划也可独立序列化且索引严格递增", () => {
  const scene = {id: "isolated", steps: documentSteps};
  const module = {documentSearch: false};
  const plan = vm.runInNewContext("(" + getScrollPlaybackPlan.toString() + ")(scene, module)", {scene, module});
  assert.deepEqual(JSON.parse(JSON.stringify(plan)), getScrollPlaybackPlan(scene, module));
  assert.equal(new Set(plan.stepIndices).size, plan.stepIndices.length);
  assert.ok(plan.stepIndices.every((index, position) => position === 0 || index > plan.stepIndices[position - 1]));
});

test("网页自动演示完成后保留 AI 右侧窗口，其他阅读器关闭及其他模块关闭不变", () => {
  const steps = [
    {kind: "click", selector: "button[aria-label='在AI侧栏打开水源社区']"},
    {kind: "observe", selector: "aside[aria-label='AI 辅助侧栏']", text: "社区阅读"},
    {kind: "click", selector: ".shuiyuan-source", text: "原始主题"},
    {kind: "click", selector: "#ai-side-tab-community"},
    {kind: "click", selector: "button[aria-label='关闭文件预览']"},
    {kind: "observe", selector: "[aria-label='关闭文件预览']", absent: true},
    {kind: "click", selector: "button[aria-label='关闭辅助侧栏']"},
    {kind: "observe", selector: "aside[aria-label='AI 辅助侧栏']", absent: true},
  ];
  const scene = {id: "community", steps};
  const baseline = JSON.stringify(scene);
  assert.deepEqual(getScrollPlaybackPlan(scene, {id: "web", documentSearch: false}).stepIndices, [0, 1, 2, 3, 4, 5]);
  assert.deepEqual(getScrollPlaybackPlan(scene, {id: "assistant", documentSearch: false}).stepIndices, [0, 1, 2, 3, 4, 5, 6, 7]);
  assert.equal(JSON.stringify(scene), baseline);
});


test("移除独立反馈页，设置默认展示模型且保留全部既有入口", () => {
  const modules = getScrollModules(scenes);
  assert.equal(modules.some(module => module.id === "details"), false);
  assert.ok(modules.every(module => !/鼓掌|交互反馈/.test(module.title + module.headline)));
  const settings = modules.find(module => module.id === "settings");
  assert.equal(settings.scene, "system-settings-ai");
  assert.ok(settings.scenes.some(scene => scene.id === "system-settings-general"));
  assert.ok(settings.scenes.some(scene => scene.id === "fixture-ui-hardening"));
  assert.ok(settings.description.includes("AI") && settings.description.includes("语音") && settings.description.includes("交大"));
  assert.deepEqual(modules.map(module => module.id), ["overview", "settings", "calendar", "materials", "resources", "knowledge", "assignments", "messages", "cloud", "media", "assistant", "web", "mcp"]);
  assert.equal(modules.flatMap(module => module.scenes).length, 59);
});


test("云盘自动演示保留分享结果，系统剪贴板只由用户真实点击",()=>{
 const steps=[{kind:'click',text:'创建分享'},{kind:'observe',text:'有效期至'},{kind:'click',text:'复制链接'},{kind:'observe',text:'已复制'},{kind:'click',text:'管理分享'},{kind:'observe',text:'仿真分享'},{kind:'click',text:'完成'},{kind:'observe',selector:"[role='dialog']",absent:true}];
 const scene={id:'workflow-cloud-share',steps};const before=JSON.stringify(scene);
 assert.deepEqual(getScrollPlaybackPlan(scene,{id:'cloud'}).stepIndices,[0,1,4,5]);
 assert.equal(JSON.stringify(scene),before);
 assert.equal(getScrollPlaybackPlan(scene,{id:'assistant'}).total,8);
});


test("知识库默认进入生产App以便直接切换课程Wiki，并保留第三次文档搜索", () => {
  const module=getScrollModules(scenes).find(module=>module.id==="knowledge");
  assert.equal(module.scene, "product-knowledge");
  assert.equal(module.documentAppearance,3);
  assert.equal(module.documentSearch,true);
  assert.ok(module.scenes.some(scene=>scene.id==="fixture-content-search"));
});
