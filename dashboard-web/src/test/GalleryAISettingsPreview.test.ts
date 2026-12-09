// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import type { AIAgentPresetsResult, ExternalMCPService } from "@/lib/types";
import { createProductData } from "@/ui/product/fixtures";
import { createGalleryAISettingsPreview } from "@/ui/product/galleryAISettingsPreview";
import { createPreviewBridge } from "@/ui/product/PreviewBridge";

afterEach(() => {
  vi.unstubAllGlobals();
});
const setup = () => createGalleryAISettingsPreview(createProductData());
const items = (dispatch: ReturnType<typeof setup>) =>
  (dispatch("ai_mcp_list") as { items: ExternalMCPService[] }).items;

it("旧Bridge未实现的MCP测试现提供明确仿真结果", async () => {
  const result = await createPreviewBridge().invoke<{ text: string }>(
    "ai_mcp_test",
    { id: "DuckDuckGo", query: "建模" },
  );
  expect(result.ok).toBe(true);
  expect(result.data?.text).toContain("AI/MCP 仿真搜索结果");
});

it("MCP导入保留已有服务且不保存环境变量值，连接只生成仿真工具", () => {
  const dispatch = setup();
  dispatch("ai_mcp_import", {
    config: JSON.stringify({
      mcpServers: {
        课程资料: {
          command: "preview",
          env: { DEMO_VALUE: "fixture-private-value" },
        },
      },
    }),
  });
  expect(items(dispatch).map((item) => item.id)).toEqual([
    "DuckDuckGo",
    "课程资料",
  ]);
  expect(items(dispatch)[1].env_keys).toEqual(["DEMO_VALUE"]);
  expect(JSON.stringify(items(dispatch))).not.toContain(
    "fixture-private-value",
  );
  dispatch("ai_mcp_connect", { id: "课程资料" });
  expect(items(dispatch)[1].tools[0]).toMatchObject({
    name: "search",
    read_only: true,
  });
  expect(items(dispatch)[1].tools[0].description).toContain("不会连接真实 MCP");
});

it("非法导入与更新整体失败，现有服务不发生部分变化", () => {
  const dispatch = setup(),
    before = items(dispatch);
  expect(() =>
    dispatch("ai_mcp_import", {
      config: '{"mcpServers":{"good":{"command":"preview"},"bad":{}}}',
    }),
  ).toThrow();
  expect(items(dispatch)).toEqual(before);
  expect(() =>
    dispatch("ai_mcp_update", {
      id: "DuckDuckGo",
      enabled: false,
      permission: "invalid",
    }),
  ).toThrow();
  expect(items(dispatch)).toEqual(before);
});

it("关闭与禁用工具有失败反馈，重开后搜索真实资料节选", () => {
  vi.stubGlobal("__SJTU_LOCAL_RESOURCES__", {
    capturedAt: "2026-12-09",
    source: "测试资源输入",
    errors: [],
    resources: [
      {
        id: "local-test",
        name: "建模课程大纲.md",
        course: "建模",
        text: "课程原文：建模与优化。",
        kind: "text",
      },
    ],
  });
  const dispatch = setup();
  dispatch("ai_mcp_update", { id: "DuckDuckGo", enabled: false });
  expect(() =>
    dispatch("ai_mcp_test", { id: "DuckDuckGo", query: "建模" }),
  ).toThrow("已关闭");
  dispatch("ai_mcp_update", { id: "DuckDuckGo", enabled: true, tools: [] });
  expect(() =>
    dispatch("ai_mcp_test", { id: "DuckDuckGo", query: "建模" }),
  ).toThrow("启用search");
  dispatch("ai_mcp_update", { id: "DuckDuckGo", tools: ["search"] });
  expect(
    dispatch("ai_mcp_test", { id: "DuckDuckGo", query: "建模" }),
  ).toMatchObject({
    isError: false,
    text: expect.stringContaining("课程原文：建模与优化"),
  });
});

it("技能创建、正文读取、开关、删除回读闭环，内置技能保留", () => {
  const dispatch = setup();
  const saved = dispatch("ai_skill_save", {
    skill: {
      name: "复习指导",
      instructions: "# 复习指导\n先阅读课程大纲。",
      allowed_tools: ["list_courses"],
    },
  }) as AIAgentPresetsResult & { skill: { id: string } };
  expect(
    dispatch("ai_skill_read", { skill_id: saved.skill.id, path: "SKILL.md" }),
  ).toMatchObject({ text: "# 复习指导\n先阅读课程大纲。" });
  dispatch("ai_skill_update", { skill_id: saved.skill.id, enabled: false });
  expect(
    (dispatch("ai_presets") as AIAgentPresetsResult).skills?.find(
      (skill) => skill.id === saved.skill.id,
    )?.enabled,
  ).toBe(false);
  expect(() =>
    dispatch("ai_skill_delete", { skill_id: "builtin-course-navigator" }),
  ).toThrow("不能删除");
  dispatch("ai_skill_delete", { skill_id: saved.skill.id });
  expect(
    (dispatch("ai_presets") as AIAgentPresetsResult).skills?.some(
      (skill) => skill.id === saved.skill.id,
    ),
  ).toBe(false);
});

it("缺少真实ZIP时明确失败，取消导入保持技能且配置输入不泄露测试值", () => {
  const dispatch = setup(),
    before = dispatch("ai_presets");
  expect(() => dispatch("ai_skill_import")).toThrow("未嵌入真实技能ZIP");
  expect(dispatch("ai_skill_import", { cancelled: true })).toMatchObject({
    cancelled: true,
  });
  expect(dispatch("ai_presets")).toEqual(before);
  expect(
    dispatch("ai_config_input_mask", {
      content: '{"api_key":"fixture-private-value","name":"demo"}',
    }),
  ).toMatchObject({ text: '{"api_key":"[演示中隐藏的配置值]","name":"demo"}' });
});
