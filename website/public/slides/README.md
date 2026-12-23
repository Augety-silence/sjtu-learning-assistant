# 上海交通大学学习助手 · 交互式网页版课堂演示（1920×1080 状态驱动版）

面向 MGTS3605《文本分析与大模型》课堂汇报，参考 PVLDB 2026 **SplitJoin** 交互动画范式重构的纯静态、全模块可编辑网页演示。无需构建工具，浏览器直接打开即可演示，也可整包上传至 `augety.top`。

## 目录结构（所有文字、数据、图表、样式、动画均可独立编辑）

```text
web-slides/
├── index.html               # 1920×1080 舞台主入口（自动适配任意分辨率）
├── config.js                # 视频加载模式（local-first / remote-first）与 augety.top 远端基址
├── styles/
│   └── deck.css             # 纯白瑞士编辑式排版与状态变形过渡样式
├── data/
│   ├── notes.js             # 14 页分步讲稿与计划时长（驱动 S 讲者视图与 N 提词条）
│   ├── versions-data.js     # P3 五代版本滚动交互台数据（3 大模块 · 14 张实拍）
│   ├── charts-data.js       # P6 BM25 与 P13 效率实测纯数据配置（改数字即重绘矢量图）
│   └── xray-zones.js        # P10 AI 业务层透视四区热区百分比与底层 SQLite 表映射
├── scripts/
│   ├── engine.js            # 核心状态驱动引擎（步进、讲者视图、总览、在线改字导出）
│   ├── slides-part1.js      # P1–P7 物理状态变形动画（封面丝带、P2 聚拢、P3 滚动台、P4 0→6 构建、P5 分流拦截、P6 Wiki+BM25、P7 跃迁）
│   └── slides-part2.js      # P8–P14 物理状态变形动画（P8 免费语音声波、P9 五线工程包、P10 X-Ray、P11 五站落盘、P12 四道安全闸门、P13 实测图表、P14 路线图）
└── media/
    ├── videos/              # 5 段 H.264 Faststart 3:2 压缩实录（共 ~15.5 MB）
    ├── posters/             # 5 张高清首帧封面
    ├── versions/            # v1.0.0 → v2.1.7 五代 14 张同比例真机截图
    └── shots/               # 工作台主界面与 AI 助手实时执行截图
```

## 课堂演示快捷键

| 按键 | 功能 |
|---|---|
| `→` / `↓` / `Space` / 点击右侧 | 推进本页下一步物理动画（本页播完自动翻下一页） |
| `←` / `↑` / 点击左侧 | 回退上一步状态 |
| `Shift + →` / `PageDown` | 直接跳下一页 |
| `S` | **弹出独立讲者视图**（含实时节奏计时器、当前［按键］提示与下一页预告） |
| `N` | 页面底部开关内嵌讲稿提词条 |
| `R` | 重播当前页开场动画 |
| `G` | 14 页总览网格快速跳转 |
| `F` | 浏览器全屏演示 |
| `E` | **在线编辑模式**：直接在浏览器修改文字并一键导出更新后的 HTML |

## 上传到 `augety.top` 部署说明

1. 将整个 `web-slides/` 目录上传至 `augety.top` 站点子目录（例如 `/sjtu-learning-assistant/slides/`）。
2. 默认 `config.js` 为 `local-first`：优先读取当前目录 `./media/videos/`，本地缺失时自动回退到 `https://augety.top/sjtu-learning-assistant/slides/media/videos/`。
3. 课堂现场也可直接用 Chrome 打开本地 `index.html`（离线可用、零网络风险）。
