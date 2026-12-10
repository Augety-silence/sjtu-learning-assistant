import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import {getScrollModules, getScrollPlaybackPlan} from "./product_gallery_scroll_content.mjs";

const ids = ["product-overview", "product-loading", "product-calendar-connect", "product-calendar", "product-timetable-import", "product-materials", "resource-real-ppt", "resource-real-doc", "resource-real-pdf", "resource-real-xlsx", "resource-real-md", "resource-real-txt", "product-knowledge", "workflow-knowledge-sync", "fixture-content-search", "fixture-knowledge-reader-audit", "fixture-knowledge-results-smoke", "fixture-slide-search-check", "product-assignments", "system-assignment-file", "system-assignment-url", "product-messages", "system-mail-send", "fixture-message-center", "product-backup", "workflow-cloud-backup", "fixture-current-term-md", "fixture-markdown-progress", "product-videos", "workflow-media-cancel", "workflow-media-results", "fixture-subtitle-player", "fixture-transcript-reader-audit", "product-ai-chat", "system-ai-artworks", "system-ai-workspace", "fixture-ai-execution", "fixture-aime-execution", "fixture-chat-steering", "fixture-office-output", "fixture-financial-excel", "product-campus-web", "system-ai-community-sidebar", "system-ai-mcp", "fixture-mcp-config", "product-settings", "system-settings-general", "system-settings-ai", "fixture-ui-hardening", "new-unknown-entry"];
const scenes = ids.map(id => ({id, name: id, steps: [{id: "open", label: "打开页面"}]}));

test("14 个功能模块只呈现中文标题和一句短说明", () => {
  const modules = getScrollModules(scenes);
  assert.equal(modules.length, 14);
  for (const module of modules) {
    assert.equal(module.headline, module.title);
    assert.ok(module.description.length <= 24, module.id + ":" + module.description.length);
    assert.equal((module.description.match(/。/g) || []).length, 1);
    assert.ok(!/https?:\/\/|采集|步骤|夹具|字节|SHA|缓存/.test(module.description));
  }
});

test("所有既有入口唯一归属，新入口仍可在交互反馈中打开", () => {
  const modules = getScrollModules(scenes);
  const assigned = modules.flatMap(module => module.scenes.map(scene => scene.id));
  assert.equal(assigned.length, ids.length);
  assert.equal(new Set(assigned).size, ids.length);
  assert.deepEqual(new Set(assigned), new Set(ids));
  assert.ok(modules.at(-1).scenes.some(scene => scene.id === "new-unknown-entry"));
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
