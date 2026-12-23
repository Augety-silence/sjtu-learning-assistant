/**
 * 纯数据驱动的可编辑图表配置（修改数字后刷新浏览器即可即时重绘矢量图，无需重跑 Matplotlib）
 */
window.CHARTS_DATA = {
  bm25: {
    title: "同候选集排序对照（20 篇短文 × 14 条有答案查询宏平均，k1=1.5, b=0.75）",
    metrics: [
      { key: "Precision@1", baseline: 42.86, bm25: 85.71, delta: "+42.86 pp", highlight: true, note: "首条精确率直接翻倍，20 次目录乱序仍稳定" },
      { key: "Precision@3", baseline: 38.10, bm25: 40.48, delta: "+2.38 pp", highlight: false, note: "前三整体命中率温和提升" },
      { key: "Recall@3",    baseline: 82.14, bm25: 85.71, delta: "+3.57 pp", highlight: false, note: "前三召回接近字面候选上限" },
      { key: "Recall@5",    baseline: 85.71, bm25: 85.71, delta: "0.00 pp",  highlight: false, note: "同义词 2/14 漏检需向量检索补齐" }
    ]
  },
  efficiency: {
    leftTitle: "A. 桌面端热恢复与审阅预算参数变化",
    leftItems: [
      { label: "字幕二次热恢复", unit: "模型请求次", before: 9, after: 0, beforeText: "9 次", afterText: "0 次（复用）", accent: "red", max: 9.5 },
      { label: "课件补审热恢复", unit: "模型请求次", before: 1, after: 0, beforeText: "1 次", afterText: "0 次（复用）", accent: "red", max: 9.5 },
      { label: "课件审阅上限",   unit: "千 tokens",  before: 2.048, after: 1.024, beforeText: "2048", afterText: "1024 (-50.0%)", accent: "blue", max: 9.5 },
      { label: "字幕审阅上限",   unit: "千 tokens",  before: 7.500, after: 1.024, beforeText: "7500", afterText: "1024 (-86.4%)", accent: "blue", max: 9.5 }
    ],
    rightTitle: "B. 展示官网拆包后首屏绘制 FCP 实测（1470×693）",
    rightCallout: ["首页 HTML：20.13 MB → 21.1 KB (-99.90%)", "完整字典仍 19.9 MB，后台异步加载就绪"],
    rightItems: [
      { label: "旧版单文件", sub: "(20.13 MB)", value: 32.12, text: "32.12 s", color: "#C5D9ED" },
      { label: "新版第 1 次", sub: "(冷传 21 KB)", value: 1.50, text: "1.50 s", color: "#0B4F9C" },
      { label: "新版第 2 次", sub: "(缓存复用)", value: 0.99, text: "0.99 s", color: "#5C8EC4" },
      { label: "新版第 3 次", sub: "(前台实传)", value: 0.86, text: "0.86 s", color: "#C0262D" }
    ]
  }
};
