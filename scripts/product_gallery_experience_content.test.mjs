import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import {getExperienceJourneys, getExperienceMetadata, getScrollPlaybackPlan, prepareExperienceScenes} from "./product_gallery_scroll_content.mjs";

const moduleIds = ["overview", "settings", "calendar", "materials", "resources", "knowledge", "assignments", "messages", "cloud", "media", "assistant", "web", "mcp"];
const modules = moduleIds.map(id => ({id}));

test('媒体恢复先取消并重试，再回读完成材料；重复准备不会插入重复操作',()=>{
  const scene={id:'workflow-media-cancel',steps:[{kind:'observe',label:'查看运行状态',text:'课堂材料正在生成'},{kind:'observe',label:'等待材料回读',text:'课堂材料已就绪'}]};
  const other={id:'product-videos',steps:[]};
  const scenes=[scene,other];
  assert.equal(prepareExperienceScenes(scenes),scenes);
  assert.deepEqual(scene.steps.map(s=>s.label),['查看运行状态','展开任务恢复操作','取消当前整理任务','取消后详情关闭','重新打开录像操作','重新查看取消后的任务','展开重新生成操作','取消后可以重新生成','重新生成课堂材料','提交重试后详情关闭','打开重试后的录像操作','回读重新生成的材料','等待材料回读']);
  assert.equal(scene.steps.at(-1).text,'课堂材料已就绪');
  prepareExperienceScenes(scenes);assert.equal(scene.steps.length,13);assert.equal(other.steps.length,0);
  assert.equal(getScrollPlaybackPlan(scene,{id:'media'}).total,13);
});

test("五条学生旅程具有可操作任务，且每一步都能进入现有模块", () => {
  const journeys = getExperienceJourneys(modules);
  assert.deepEqual(journeys.map(journey => journey.title), ["开学连接", "准备下一次课", "作业到提交", "从资料到 AI 作品", "消息到行动"]);
  assert.equal(new Set(journeys.map(journey => journey.id)).size, 5);
  for (const journey of journeys) {
    assert.ok(journey.description.length > 10);
    assert.ok(journey.steps.length >= 3 && journey.steps.length <= 5);
    assert.deepEqual(journey.moduleIds, [...new Set(journey.steps.map(step => step.moduleId))]);
    for (const step of journey.steps) {
      assert.ok(moduleIds.includes(step.moduleId), journey.id + ":" + step.moduleId);
      assert.ok(step.task.length > 4 && step.hint.length > 10);
      assert.ok(!/已完成|已保存|已提交|已发送/.test(step.task));
    }
  }
});

test("旅程适配删减的模块，不产生无法打开的入口或过短旅程", () => {
  const subset = [{id: "calendar"}, {id: "materials"}, {id: "media"}, {id: "knowledge"}];
  const journeys = getExperienceJourneys(subset);
  assert.ok(journeys.some(journey => journey.id === "next-class"));
  assert.ok(journeys.every(journey => journey.steps.length >= 3));
  assert.ok(journeys.flatMap(journey => journey.moduleIds).every(id => subset.some(module => module.id === id)));
  assert.deepEqual(getExperienceJourneys([]), []);
  assert.equal(getExperienceJourneys().length, 5);
});

test("每个功能都有结果、三项手动任务、演示边界和有效关联入口", () => {
  for (const module of modules) {
    const metadata = getExperienceMetadata(module);
    assert.ok(metadata.category && metadata.outcome && metadata.boundary);
    assert.equal(metadata.tasks.length, 3);
    assert.ok(metadata.tasks.every(task => typeof task === "string" && task.length > 5));
    assert.ok(metadata.related.length >= 2 && metadata.related.length <= 3);
    assert.ok(metadata.related.every(id => moduleIds.includes(id) && id !== module.id));
    assert.deepEqual(getExperienceMetadata(module.id), metadata);
  }
});

test("真实节选和仿真操作分别说明，不以界面结果替代真实业务成功", () => {
  assert.match(getExperienceMetadata("overview").boundary, /2026-12-09.*实时全量/);
  assert.match(getExperienceMetadata("web").boundary, /2026-12-11.*2 个主题.*4 条精选帖/);
  assert.match(getExperienceMetadata("web").boundary, /83 楼.*未嵌入全量/);
  assert.match(getExperienceMetadata("resources").boundary, /6 件本机原文件/);
  assert.match(getExperienceMetadata("media").boundary, /30 秒.*仿真/);
  for (const id of ["settings", "calendar", "assignments", "messages", "cloud", "assistant", "mcp"]) {
    assert.match(getExperienceMetadata(id).boundary, /HTML 内存/, id);
  }
  assert.match(getExperienceMetadata("assistant").boundary, /不发送付费模型请求/);
  assert.match(getExperienceMetadata("cloud").boundary, /example\.invalid/);
  assert.match(getExperienceJourneys(modules).find(journey => journey.id === "message-to-action").steps[1].hint, /不会自动关联/);
});

test("内容工厂可单独序列化到 HTML，返回值不共享可变任务数组", () => {
  const metadata = vm.runInNewContext("(" + getExperienceMetadata.toString() + ")(module)", {module: {id: "assistant"}});
  assert.deepEqual(JSON.parse(JSON.stringify(metadata)), getExperienceMetadata("assistant"));
  const journeys = vm.runInNewContext("(" + getExperienceJourneys.toString() + ")(modules)", {modules});
  assert.deepEqual(JSON.parse(JSON.stringify(journeys)), getExperienceJourneys(modules));
  const first = getExperienceMetadata("assistant");
  first.tasks.push("测试修改");
  first.related.length = 0;
  assert.equal(getExperienceMetadata("assistant").tasks.length, 3);
  assert.equal(getExperienceMetadata("assistant").related.length, 3);
});

test("新增未知模块获得可用提示而非崩溃，原模块对象不会被修改", () => {
  const module = {id: "new-activity", title: "新模块"};
  const before = JSON.stringify(module);
  assert.equal(getExperienceMetadata(module).category, "更多探索");
  assert.equal(getExperienceMetadata(module).tasks.length, 3);
  assert.equal(JSON.stringify(module), before);
});

test("金融模型保留搜索、清空与再次定位，D4结果核验不会脱离前置操作", () => {
  const scene={id:"fixture-financial-excel",steps:[
    {kind:"observe",text:"金融模型"},
    {kind:"input",selector:"input[aria-label='搜索文档正文']",value:"SUM"},
    {kind:"click",selector:"button[aria-label='下一个匹配']"},
    {kind:"click",selector:"button[aria-label='清除搜索']"},
    {kind:"input",selector:"input[aria-label='搜索文档正文']",value:"SUM"},
    {kind:"click",selector:"button[aria-label='下一个匹配']"},
    {kind:"observe",text:"模型 · D4 · 匹配公式"},
  ]};
  const plan=getScrollPlaybackPlan(scene,{id:"assistant",documentSearch:false});
  assert.deepEqual(plan.stepIndices,[0,1,2,3,4,5,6]);
  assert.equal(plan.total,scene.steps.length);
  assert.equal(scene.steps[4].value,"SUM");
});
