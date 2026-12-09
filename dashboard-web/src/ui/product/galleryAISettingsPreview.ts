import type {
  AIAgentPresetsResult,
  AIExtensionSkill,
  ExternalMCPService,
} from "@/lib/types";
import type { ProductData } from "./fixtures";
import { getGalleryLocalResources } from "./galleryLocalResources";
import { createProductReader } from "./readProductData";

export const galleryAISettingsMessage =
  "AI/MCP 配置仅保存在当前 HTML 内存中；测试为仿真，不连接服务、不安装依赖、不运行脚本。";
const clone = <T>(value: T): T => structuredClone(value);
const text = (value: unknown, label: string, max = 4000) => {
  if (typeof value !== "string" || !value.trim() || value.length > max)
    throw new Error(label + "不能为空或超过长度限制");
  return value.trim();
};
const simulatedTools = () => [
  {
    name: "search",
    model_name: "gallery_local_search",
    description: "仿真只读资料搜索；不会连接真实 MCP",
    enabled: true,
    read_only: true,
    inputSchema: {
      type: "object",
      properties: { query: { type: "string" } },
      required: ["query"],
    },
  },
];

export function createGalleryAISettingsPreview(data: ProductData) {
  const reader = createProductReader(data);
  const presets = clone(reader("ai_presets", {}) as AIAgentPresetsResult);
  let skills = presets.skills || [];
  let services: ExternalMCPService[] = clone(
    (reader("ai_mcp_list", {}) as { items: ExternalMCPService[] }).items,
  ).map((service) => ({
    ...service,
    url: service.url || "",
    error: "",
    tools: simulatedTools(),
  }));
  const list = () =>
    clone({
      items: services,
      preview: true,
      preview_message: galleryAISettingsMessage,
    });
  const skillList = () =>
    clone({
      ...presets,
      skills,
      preview: true,
      preview_message: galleryAISettingsMessage,
    });
  const serviceFor = (value: unknown) => {
    const service = services.find((item) => item.id === value);
    if (!service) throw new Error("演示 MCP 服务不存在，请重新选择");
    return service;
  };
  const skillFor = (value: unknown) => {
    const skill = skills.find((item) => item.id === value);
    if (!skill) throw new Error("演示技能不存在，请重新选择");
    return skill;
  };
  return (action: string, payload: Record<string, unknown> = {}): unknown => {
    switch (action) {
      case "ai_presets":
        return skillList();
      case "ai_mcp_list":
        return list();
      case "ai_mcp_import": {
        const config = text(payload.config, "MCP JSON", 64000);
        let parsed: unknown;
        try {
          parsed = JSON.parse(config);
        } catch {
          throw new Error("MCP JSON格式有误，请修正后重试");
        }
        const definitions = (parsed as { mcpServers?: unknown })?.mcpServers;
        if (
          !definitions ||
          typeof definitions !== "object" ||
          Array.isArray(definitions)
        )
          throw new Error("请提供非空 mcpServers 配置对象");
        const entries = Object.entries(definitions);
        if (!entries.length || entries.length > 12)
          throw new Error("一次可导入1至12个演示服务");
        const additions: ExternalMCPService[] = entries.map(([name, raw]) => {
          if (!raw || typeof raw !== "object" || Array.isArray(raw))
            throw new Error("服务配置须为对象");
          const item = raw as Record<string, unknown>;
          const command =
            item.command === undefined
              ? ""
              : text(item.command, "服务命令", 512);
          const endpoint =
            item.url === undefined ? "" : text(item.url, "服务地址", 2048);
          if (!command && !endpoint)
            throw new Error("服务须提供 command 或 HTTP/SSE url");
          if (endpoint) {
            const url = new URL(endpoint);
            if (
              !["http:", "https:"].includes(url.protocol) ||
              url.username ||
              url.password
            )
              throw new Error("服务地址须为不含账户信息的HTTP或HTTPS地址");
          }
          if (
            item.args !== undefined &&
            (!Array.isArray(item.args) ||
              item.args.some((arg) => typeof arg !== "string"))
          )
            throw new Error("args须为字符串数组");
          if (
            item.env !== undefined &&
            (!item.env ||
              typeof item.env !== "object" ||
              Array.isArray(item.env))
          )
            throw new Error("env须为对象");
          const transport =
            item.transport === undefined
              ? command
                ? "stdio"
                : "http"
              : text(item.transport, "传输方式", 40);
          if (
            ![
              "stdio",
              "http",
              "sse",
              "streamable-http",
              "streamable_http",
            ].includes(transport)
          )
            throw new Error("演示支持stdio、HTTP或SSE传输方式");
          const safeName = text(name, "服务名称", 120);
          return {
            id: safeName,
            name: safeName,
            enabled: true,
            permission: "read_only",
            transport,
            command,
            url: endpoint,
            env_keys: Object.keys(item.env || {}),
            error: "仿真配置已保存，尚未连接真实服务",
            tools: [],
          };
        });
        if (
          services.length +
            additions.filter(
              (item) => !services.some((old) => old.id === item.id),
            ).length >
          24
        )
          throw new Error("演示最多保留24个服务，请先移除部分服务");
        const next = services.filter(
          (old) => !additions.some((item) => item.id === old.id),
        );
        services = [...next, ...additions];
        return list();
      }
      case "ai_mcp_update": {
        const service = serviceFor(payload.id),
          next = clone(service);
        if (payload.enabled !== undefined) {
          if (typeof payload.enabled !== "boolean")
            throw new Error("启用状态须为开关值");
          next.enabled = payload.enabled;
        }
        if (payload.permission !== undefined) {
          if (
            payload.permission !== "read_only" &&
            payload.permission !== "all"
          )
            throw new Error("工具权限选项无效");
          next.permission = payload.permission;
        }
        if (payload.tools !== undefined) {
          if (
            !Array.isArray(payload.tools) ||
            payload.tools.some(
              (name) =>
                typeof name !== "string" ||
                !next.tools.some((tool) => tool.name === name),
            )
          )
            throw new Error("所选工具不存在，请重新选择");
          next.tools = next.tools.map((tool) => ({
            ...tool,
            enabled: (payload.tools as string[]).includes(tool.name),
          }));
        }
        Object.assign(service, next);
        return list();
      }
      case "ai_mcp_connect": {
        const service = serviceFor(payload.id);
        if (!service.enabled) throw new Error("请先启用演示 MCP 服务");
        service.tools = simulatedTools();
        service.error = "仅准备仿真工具，未连接真实服务";
        return list();
      }
      case "ai_mcp_delete":
        serviceFor(payload.id);
        services = services.filter((item) => item.id !== payload.id);
        return list();
      case "ai_mcp_test": {
        const service = serviceFor(payload.id);
        if (!service.enabled) throw new Error("演示服务已关闭，请开启后重试");
        if (
          !service.tools.some((tool) => tool.name === "search" && tool.enabled)
        )
          throw new Error("请先连接仿真工具并启用search");
        const query = text(payload.query, "搜索词", 200);
        const results =
          getGalleryLocalResources()?.resources.filter((item) =>
            (item.name + item.course + (item.text || ""))
              .toLowerCase()
              .includes(query.toLowerCase()),
          ) || [];
        return {
          text:
            "AI/MCP 仿真搜索结果（不连接真实服务）\n关键词：" +
            query +
            "\n" +
            (results.length
              ? results
                  .slice(0, 3)
                  .map(
                    (item) =>
                      item.course +
                      " / " +
                      item.name +
                      "\n" +
                      (item.text?.slice(0, 240) ||
                        "此资源只有元数据，未提取正文。"),
                  )
                  .join("\n\n")
              : "没有匹配的本机资料，请调整关键词后再次测试。"),
          isError: false,
          preview: true,
        };
      }
      case "ai_skill_save": {
        const draft = payload.skill;
        if (!draft || typeof draft !== "object" || Array.isArray(draft))
          throw new Error("请提供技能内容");
        const item = draft as Record<string, unknown>;
        const name = text(item.name, "技能名称", 120),
          instructions = text(item.instructions, "技能正文", 32000);
        const existing = item.id ? skillFor(item.id) : null;
        if (existing?.source === "builtin")
          throw new Error("内置技能只能切换启用状态");
        const allowed = item.allowed_tools ?? [];
        if (
          !Array.isArray(allowed) ||
          allowed.some((tool) => typeof tool !== "string")
        )
          throw new Error("工具清单须为字符串数组");
        const reference = item.reference_attachment_ids ?? [];
        if (
          !Array.isArray(reference) ||
          reference.some(
            (id) => typeof id !== "number" || !Number.isInteger(id),
          )
        )
          throw new Error("资料引用须为附件编号数组");
        const skill: AIExtensionSkill = {
          id: existing?.id || "gallery-skill-" + crypto.randomUUID(),
          name,
          description:
            typeof item.description === "string"
              ? item.description.slice(0, 1000)
              : "隔离演示技能",
          source: "user",
          enabled: existing?.enabled ?? true,
          allow_scripts: false,
          entry: "SKILL.md",
          files: ["SKILL.md"],
          instructions,
          allowed_tools: [...new Set(allowed as string[])],
          reference_attachment_ids: reference as number[],
        };
        skills = [...skills.filter((old) => old.id !== skill.id), skill];
        return { ...skillList(), skill: clone(skill) };
      }
      case "ai_skill_update": {
        const skill = skillFor(payload.skill_id),
          next = clone(skill);
        for (const key of ["enabled", "allow_scripts"] as const)
          if (payload[key] !== undefined) {
            if (typeof payload[key] !== "boolean")
              throw new Error("技能开关须为布尔值");
            if (key === "allow_scripts" && skill.source === "builtin")
              throw new Error("内置技能不支持修改脚本权限");
            next[key] = payload[key];
          }
        Object.assign(skill, next);
        return skillList();
      }
      case "ai_skill_delete": {
        const skill = skillFor(payload.skill_id);
        if (skill.source === "builtin") throw new Error("内置技能不能删除");
        skills = skills.filter((item) => item.id !== skill.id);
        return { ...skillList(), deleted: true };
      }
      case "ai_skill_read": {
        const skill = skillFor(payload.skill_id),
          path = text(payload.path, "技能文件", 500);
        if (!skill.files.includes(path)) throw new Error("技能文件不存在");
        return {
          text:
            path === skill.entry
              ? skill.instructions
              : "# 隔离演示技能文件\n\n" +
                path +
                "\n\n此文件是已有技能夹具的结构展示，不运行脚本。",
          next_offset: null,
          preview: true,
        };
      }
      case "ai_skill_import":
        if (payload.cancelled === true)
          return { ...skillList(), cancelled: true };
        throw new Error(
          "本次HTML未嵌入真实技能ZIP。现有技能已保留；可读取已有技能文件或取消导入。",
        );
      case "ai_config_input_mask": {
        const content =
          typeof payload.content === "string"
            ? payload.content
            : "演示配置输入已隐藏；不会保存真实凭据。";
        return {
          text: content.replace(
            /("(?:api_key|token|password|secret)"\s*:\s*)"[^"\n]*"/gi,
            '$1"[演示中隐藏的配置值]"',
          ),
          preview: true,
        };
      }
      default:
        return undefined;
    }
  };
}
