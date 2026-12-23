/**
 * P3 五代版本演进交互台（v1.0.0 → v2.1.7）可编辑数据
 * 凝练大字版：左列保留红线拖拽首尾对照，右列同屏排布对应全部迭代实拍与精炼说明
 */
window.VERSIONS_DATA = {
  quadrants: [
    {
      ver: "v1.0.0 · 聚合起步",
      color: "grey",
      img: "./media/versions/v1.0.0-overview.jpg",
      desc: "7 个基础入口，先打通 Canvas、邮箱与云盘多源落盘。"
    },
    {
      ver: "v1.4.0 · 知识编译",
      color: "blue",
      img: "./media/versions/v1.4.0-wiki.jpg",
      desc: "上线录播与 Obsidian 知识编译，迈出 AI 加工课内资料第一步。"
    },
    {
      ver: "v1.8.28 · 玻璃侧栏",
      color: "blue",
      img: "./media/versions/v1.8.28-overview.jpg",
      desc: "探索磨砂玻璃与左侧常驻 AI，升级“课程知识库”与“交大云盘”。"
    },
    {
      ver: "v2.1.7 · 高密度定型",
      color: "red",
      img: "./media/versions/v2.1.7-overview.jpg",
      desc: "去繁就简回归纯白高密度界面，打通 Mac 日历与 647 知识点 Wiki。"
    }
  ],
  scrollModules: [
    {
      id: "mod-overview",
      num: "01",
      title: "主工作台与信息概览",
      subtitle: "5 代演进：7 入口原型 → 磨砂玻璃实验 → 高密度纯白工作台",
      compare: {
        beforeVer: "v1.0.0 原型",
        beforeImg: "./media/versions/v1.0.0-overview.jpg",
        afterVer: "v2.1.7 定型",
        afterImg: "./media/versions/v2.1.7-overview.jpg",
        summary: "7 入口扩至 10 项全生态；回归高信息密度，打通 Apple 日历与一键 AI 整理。"
      },
      steps: [
        {
          ver: "v1.0.0",
          tag: "多源聚合起步",
          accent: "grey",
          img: "./media/versions/v1.0.0-overview.jpg",
          added: "截止事项 / 邮箱 / 7 项基础导航",
          changed: "纯验证布局，打通数据落盘"
        },
        {
          ver: "v1.4.0",
          tag: "媒体与日程接入",
          accent: "blue",
          img: "./media/versions/v1.4.0-overview.jpg",
          added: "独立日程、课程录播与编译入口",
          changed: "顶部三联数字指标重组"
        },
        {
          ver: "v1.7.0",
          tag: "磨砂玻璃实验",
          accent: "blue",
          img: "./media/versions/v1.7.0-overview.jpg",
          added: "本地项目管理 + 首页「询问 AI」",
          changed: "尝试蓝白玻璃拟态与大留白"
        },
        {
          ver: "v1.8.28",
          tag: "AI 侧栏常驻",
          accent: "blue",
          img: "./media/versions/v1.8.28-overview.jpg",
          added: "左侧常驻 AI 对话，更名知识库",
          changed: "发现挤压主区视野，促使 v2 回归"
        },
        {
          ver: "v2.1.7",
          tag: "高密度纯白定型",
          accent: "red",
          img: "./media/versions/v2.1.7-overview.jpg",
          added: "双向 Apple 日历 + 校内网页 + AI 整理",
          changed: "去干扰底纹，同屏信息密度最高"
        }
      ]
    },
    {
      id: "mod-wiki",
      num: "02",
      title: "课程知识库与 LLM Wiki",
      subtitle: "5 幕演进：手选目录编译 → 自动追踪 8 门课 647 知识点 Wiki",
      compare: {
        beforeVer: "v1.4.0 编译雏形",
        beforeImg: "./media/versions/v1.4.0-wiki.jpg",
        afterVer: "v2.1.7 647 Wiki",
        afterImg: "./media/versions/v2.1.7-wiki.jpg",
        summary: "告别手选目录脚本，进化为 8 门课双视图（讲义 Markdown + 647 知识点 Wiki）。"
      },
      steps: [
        {
          ver: "v1.4.0",
          tag: "Obsidian 编译",
          accent: "grey",
          img: "./media/versions/v1.4.0-wiki.jpg",
          added: "首次将课件编译为 Obsidian 知识网",
          changed: "需手动选输入输出目录，偏重配置"
        },
        {
          ver: "v1.7.0",
          tag: "编译深度与断点",
          accent: "blue",
          img: "./media/versions/v1.7.0-wiki.jpg",
          added: "分级编译深度 + 断点日志追踪",
          changed: "适配免费慢模型，降低中断损耗"
        },
        {
          ver: "v1.8.28",
          tag: "按课自动归档",
          accent: "blue",
          img: "./media/versions/v1.8.28-wiki.jpg",
          added: "按学期课程自动归档，免手选目录",
          changed: "打通课件与录播双来源"
        },
        {
          ver: "v2.1.7 资料",
          tag: "全量校正讲义",
          accent: "blue",
          img: "./media/versions/v2.1.7-markdown.jpg",
          added: "Critic 审校后的结构化讲义视图",
          changed: "逐课快搜定位，成为可信原文底座"
        },
        {
          ver: "v2.1.7 Wiki",
          tag: "647 知识点落地",
          accent: "red",
          img: "./media/versions/v2.1.7-wiki.jpg",
          added: "8 门课沉淀 647 知识点与标签筛选",
          changed: "慢 RAG 转向预编译 Wiki，更快更准"
        }
      ]
    },
    {
      id: "mod-ai",
      num: "03",
      title: "AI 助手与 Agent 能力跃迁",
      subtitle: "4 代跃迁：单轮聊天框 → MCP、Skill、免费语音与安全闸门",
      compare: {
        beforeVer: "v1.0.0 基础 Chat",
        beforeImg: "./media/versions/v1.0.0-ai.jpg",
        afterVer: "v2.1.7 全能 Agent",
        afterImg: "./media/versions/v2.1.7-ai.jpg",
        summary: "从只读问答进化为集浏览器、MCP、免费语音与「修改前确认」于一体的校园智能体。"
      },
      steps: [
        {
          ver: "v1.0.0",
          tag: "基础 AI Chat",
          accent: "grey",
          img: "./media/versions/v1.0.0-ai.jpg",
          added: "接入交大免费 DeepSeek + 轨迹提示",
          changed: "仅支持纯文本只读问答"
        },
        {
          ver: "v1.4.0",
          tag: "工具化课程助手",
          accent: "blue",
          img: "./media/versions/v1.4.0-ai.jpg",
          added: "可检索课内资料、截止与公告",
          changed: "从聊天框转向本地数据助手"
        },
        {
          ver: "v1.7.0",
          tag: "任务账本与技能",
          accent: "blue",
          img: "./media/versions/v1.7.0-ai.jpg",
          added: "技能配置、独立工作区与任务落盘",
          changed: "多步长任务切页不断、流式回显"
        },
        {
          ver: "v2.1.7",
          tag: "受控自主创造",
          accent: "red",
          img: "./media/versions/v2.1.7-ai.jpg",
          added: "浏览器 / MCP / 免费语音 / 确认锁",
          changed: "打通交大问卷、水源与日历闭环"
        }
      ]
    }
  ]
};
