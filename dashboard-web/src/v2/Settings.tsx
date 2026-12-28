import {
  Archive,
  Bot,
  BrainCircuit,
  ChartNoAxesCombined,
  MessageSquare,
  Palette,
  RefreshCw,
  Search,
  Server,
  Settings,
  SlidersHorizontal,
  UserRound,
} from "lucide-react";
import {
  Children,
  createContext,
  isValidElement,
  type ReactNode,
  useContext,
  useState,
} from "react";
import { TokenUsageDashboard } from "@/components/TokenUsageDashboard";

const SectionActive = createContext(true);
export function useSettingsSectionActive() {
  return useContext(SectionActive);
}
const sections = [
  {
    id: "configuration-title",
    label: "账户与连接",
    icon: UserRound,
    keywords:
      "模型 密钥 致远 一号 API 学校 jAccount 自动获取 Canvas 邮箱 云盘 语音 麦克风 ASR 录音 字幕 本学期 转写 配置",
  },
  {
    id: "general-settings-title",
    label: "通用",
    icon: SlidersHorizontal,
    keywords: "字体 字号 大小 阅读 快捷键 Enter 发送 代码 行号",
  },
  {
    id: "appearance-title",
    label: "外观",
    icon: Palette,
    keywords: "主题 深色 浅色 系统",
  },
  {
    id: "ai-preferences-title",
    label: "AI 偏好",
    icon: Bot,
    keywords: "回复 语言 附件 阅读 深度 上下文",
  },
  {
    id: "usage",
    label: "模型用量",
    icon: ChartNoAxesCombined,
    keywords: "token 开销 统计",
  },
  {
    id: "user-memory-title",
    label: "个人记忆",
    icon: BrainCircuit,
    keywords: "memory learning 偏好 常用 座位 区域 学习 习惯 记住 忘记",
  },
  {
    id: "mcp-settings-title",
    label: "MCP 服务",
    icon: Server,
    keywords: "MCP Tavily 服务 工具 权限 导入 知识库 连接",
  },
  {
    id: "archive-settings-title",
    label: "本地存储",
    icon: Archive,
    keywords: "归档 文件 下载 整理 文件夹 存储空间管理 清理 缓存 云盘 学期",
  },
  {
    id: "debug-feedback-title",
    label: "诊断与反馈",
    icon: MessageSquare,
    keywords: "日志 错误 排查 导出",
  },
  {
    id: "update-settings-title",
    label: "软件更新",
    icon: RefreshCw,
    keywords: "版本 升级 关于",
  },
];
export function V2SettingsSurface({
  children,
  initialSection,
}: {
  children: ReactNode;
  initialSection?: string;
}) {
  const [selected, setSelected] = useState(() =>
    sections.some((section) => section.id === initialSection)
      ? initialSection!
      : "configuration-title",
  );
  const [query, setQuery] = useState("");
  const items = Children.toArray(children).map((child) => {
    if (
      !isValidElement<{
        "aria-labelledby"?: string;
      }>(child)
    )
      return { child, id: undefined };
    const id =
      child.type === TokenUsageDashboard
        ? "usage"
        : child.props["aria-labelledby"];
    return { child, id };
  });
  const visible = sections.filter(
    (section) =>
      items.some((item) => item.id === section.id) &&
      `${section.label} ${section.keywords}`
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const activeId = visible.some((section) => section.id === selected)
    ? selected
    : visible[0]?.id;
  return (
    <div className="v2-settings-workspace">
      <nav aria-label="设置分类">
        <label className="v2-settings-search">
          <Search aria-hidden="true" />
          <input
            type="search"
            aria-label="搜索设置"
            placeholder="搜索设置"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <header>
          <Settings />
          <strong>设置分类</strong>
        </header>
        {visible.map(({ id, label, icon: Icon }) => (
          <button
            type="button"
            key={id}
            aria-current={activeId === id ? "page" : undefined}
            data-group-start={
              id === "configuration-title" || id === "debug-feedback-title"
                ? "true"
                : undefined
            }
            onClick={() => setSelected(id)}
          >
            <Icon />
            {label}
          </button>
        ))}
      </nav>
      <div className="v2-settings-content">
        {visible.length === 0 && (
          <p className="v2-settings-no-results" role="status">
            没有匹配的设置，试试“字号”“模型”或“存储”。
          </p>
        )}
        {items.map(({ child, id }) =>
          id ? (
            <div
              key={isValidElement(child) ? (child.key ?? id) : id}
              hidden={activeId !== id}
              className="v2-settings-section"
            >
              <SectionActive.Provider value={activeId === id}>
                {child}
              </SectionActive.Provider>
            </div>
          ) : (
            child
          ),
        )}
      </div>
    </div>
  );
}
