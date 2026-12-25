/**
 * 纯数据驱动的可编辑图表配置（已去除 BM25 相关指标，仅保留真实工程效率实测）
 */
window.CHARTS_DATA = {
  efficiency: {
    leftTitle: "A. 断点复用省模型调用 & 单次审阅篇幅压缩",
    leftItems: [
      { label: "同课字幕二次重跑", unit: "新增模型调用", before: 9, after: 0, beforeText: "9 次", afterText: "0 次（直接复用）", accent: "red", max: 9.5 },
      { label: "42 页课件断点补审", unit: "新增模型调用", before: 1, after: 0, beforeText: "1 次", afterText: "0 次（直接复用）", accent: "red", max: 9.5 },
      { label: "单次课件审阅长度", unit: "Token 上限", before: 2.048, after: 1.024, beforeText: "2048", afterText: "1024 (-50.0%)", accent: "blue", max: 9.5 },
      { label: "单次字幕审阅长度", unit: "Token 上限", before: 7.500, after: 1.024, beforeText: "7500", afterText: "1024 (-86.4%)", accent: "blue", max: 9.5 }
    ],
    rightTitle: "B. 优化官网加载速度：拆包前后页面打开耗时实测",
    rightItems: [
      { label: "旧版整包打开", sub: "20.13 MB 单文件", value: 32.12, text: "32.12 s", color: "#C5D9ED" },
      { label: "拆包首次打开", sub: "首屏仅 21 KB", value: 1.50, text: "1.50 s", color: "#0B4F9C" },
      { label: "二次缓存打开", sub: "浏览器缓存命中", value: 0.99, text: "0.99 s", color: "#5C8EC4" },
      { label: "日常刷新打开", sub: "实测最快秒开", value: 0.86, text: "0.86 s", color: "#C0262D" }
    ]
  }
};
