/** 从概念名称的学习用途归类；保留可见文字，颜色不承担唯一含义。 */
export function wikiTopicKind(title: string) {
  if (/实验|案例|项目|应用|实践|游戏|模拟|作业/.test(title))
    return { id: "practice", label: "实践" } as const;
  if (/算法|方法|模型|回归|分析|检验|估计|流程|设计|预测/.test(title))
    return { id: "method", label: "方法" } as const;
  if (/公式|定理|定律|证明|方程|概率|矩阵|导数/.test(title))
    return { id: "theory", label: "理论" } as const;
  return { id: "concept", label: "概念" } as const;
}
