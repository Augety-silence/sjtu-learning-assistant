# Excel 本机参数参考

`propose_office_document` 使用 `.xlsx` 路径与 document.title、document.sheets；每张表提供 name、rows，可选 charts。数字使用 JSON 数字，公式用显式 {"formula":"=SUM(B2:B3)"}；以等号开头的普通字符串仍是文本。

```json
{"path":"学习统计.xlsx","mode":"create","document":{"title":"学习统计","sheets":[{"name":"统计","rows":[["科目","时数"],["建模",3],["优化",5],["合计",{"formula":"=SUM(B2:B3)"}]],"charts":[{"type":"bar","title":"学习时数","category_column":1,"value_columns":[2],"start_row":2,"end_row":3}]}]}}
```

列号与行号均从1开始：A=1、B=2，value_columns 必须为整数数组 [2]。start_row 和 end_row 包含端点，有表头时默认从第2行开始；没有表头时 header=false，默认第1行开始。省略 end_row 时只取从 start_row 连续的数值行，停在公式或空行前；明确指定的范围完整校验，不擅自改变。合计公式保留在表内，图表只绑定原始数值行。bar 是柱状图，line 是折线图，pie 是饼图；饼图只允许一列数值。

支持多张工作表、日期对象 {"date":"2026-12-05"}、列宽 column_widths、freeze_panes 与 auto_filter。当前公式支持当前工作簿内的常用统计函数及已存在工作表的跨表引用，外部工作簿引用不在支持范围。

公式由 Excel 打开后计算。本机预览保留原始公式，显示支持范围内的基础公式预览值，选中单元格可查看表达式；柱状图、折线图和饼图按本机数据绘制。未回读Excel计算结果时，不声称已验证公式缓存值。

规格错误时按回执修改出错字段并重试。不要删掉用户需要的图表，不要求用户补充工具本可根据数据确定的范围。

## 金融、财务及估值工作表规范

财务模型、预算、损益表、估值等任务使用 `style: "financial"`。已有文件先读取模板并保留原约定；用户要求改样式时再修改。普通学习统计使用默认 clean 样式，中性灰表头和紧凑排版。

数字格式：负数显示为 `(123)`，零显示为 `-`，倍数使用 `0.0x`。可用 `number_format` 别名 integer、decimal、percent、multiple，或提供明确的Excel掩码。年份表头使用文本 `"2024"`、`"2025"`，避免千分位。

用单元格对象区分语义：
- 可编辑的硬编码输入：`{"value":120,"role":"input"}`，蓝色。
- 历史数值：`{"value":100,"role":"historical"}`，黑色；不得根据颜色把历史事实改成预测。
- 公式及计算：`{"formula":"=SUM(C2:C3)"}`，黑色；同一工作簿的跨表引用自动绿色，引用的工作表必须实际存在。
- 关键假设：`{"value":0.15,"role":"assumption","number_format":"percent"}`，黄色高亮。
- 注释或YoY等辅助字段标签：`{"value":"YoY","role":"note"}`，灰色斜体；对应计算仍使用公式。

排版：不使用斑马纹。首列A为空白缩进列，每行首项为null，列宽2–4，默认3；科目从B列开始，数据从C列开始。公式和图表引用必须按实际位置编写，不把A/B列示例直接套到金融表。用单元格 indent、bold 或逐行 row_roles 明确层级，section分隔区域、subtotal区分小计、total为加粗双线上边界。去除网格线，默认C2冻结科目与时间表头，多层表头按实际位置指定freeze_panes。不同年份使用相同紧凑列宽。英文和数字采用Arial或Calibri，中文采用微软雅黑或宋体；其他明确指定的字体先核对可用性。

```json
{"path":"财务统计.xlsx","mode":"create","document":{"title":"财务统计","sheets":[{"name":"损益表","style":"financial","column_widths":[3,24,13,13],"row_roles":["header","data","data","total","note"],"rows":[[null,"科目","2024","2025"],[null,"收入",{"value":100,"role":"historical"},{"value":120,"role":"input"}],[null,{"value":"费用","indent":1},{"value":-30,"role":"historical"},0],[null,"合计",{"formula":"=SUM(C2:C3)"},{"formula":"=SUM(D2:D3)"}],[null,{"value":"估值倍数","role":"note"},{"value":1.5,"number_format":"multiple"},null]]}]}}
```

生成后回读，核对数字类型、公式位置、格式、颜色、空白A列、冻结窗格及小计/总计，不能只检查SKILL文本是否含有这些规则。若已有模板采用其他配色，说明用户指定的规范与原模板差异并按本次要求执行。
