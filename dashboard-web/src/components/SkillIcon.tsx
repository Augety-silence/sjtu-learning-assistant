import {
  BookOpen,
  Cable,
  CalendarClock,
  ChartNoAxesCombined,
  ClipboardList,
  CodeXml,
  FileArchive,
  FilePenLine,
  FolderTree,
  GraduationCap,
  type LucideIcon,
  Mail,
  PenLine,
  Presentation,
  Search,
  Shapes,
} from "lucide-react";

const builtinIcons: Record<string, LucideIcon> = {
  "course-knowledge": GraduationCap,
  "study-planning": CalendarClock,
  "mcp-configurator": Cable,
  "course-navigator": GraduationCap,
  "material-manager": FolderTree,
  "deadline-coach": CalendarClock,
  "message-analyst": Mail,
  "review-planner": ClipboardList,
  "course-summarizer": BookOpen,
  "learning-diagnostics": ChartNoAxesCombined,
  "file-assistant": FilePenLine,
};
export function skillIcon(id: string, name: string): LucideIcon {
  id = id.replace(/^builtin-/, "");
  if (builtinIcons[id]) return builtinIcons[id];
  const rules: [RegExp, LucideIcon][] = [
    [/代码|开发|编程|code|develop|program/i, CodeXml],
    [/数据|分析|统计|data|analy|chart/i, ChartNoAxesCombined],
    [/搜索|检索|search|research/i, Search],
    [/日历|日程|截止|calendar|schedule/i, CalendarClock],
    [/幻灯片|演示|ppt|slide|presentation/i, Presentation],
    [/写作|创作|writing|creative/i, PenLine],
    [/设计|图像|design|image/i, Shapes],
    [/文件|文档|file|document/i, FilePenLine],
  ];
  return rules.find(([pattern]) => pattern.test(name))?.[1] ?? FileArchive;
}
export function SkillIcon({
  id,
  name,
  size = 18,
}: {
  id: string;
  name: string;
  size?: number;
}) {
  const Icon = skillIcon(id, name);
  return <Icon size={size} strokeWidth={1.7} aria-hidden="true" />;
}
