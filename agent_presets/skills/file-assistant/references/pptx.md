# PowerPoint 本机参数参考

`propose_office_document` 使用 `.pptx` 路径与 document.title、document.slides。每页需要 title、blocks，可选 notes。所有内容放 document 内，不传顶层 format 或 slides。

```json
{"path":"复习演示.pptx","mode":"create","document":{"title":"建模与优化","slides":[{"title":"建模概述","blocks":[{"type":"bullets","items":["定义决策变量","明确目标函数","建立约束条件"]}],"notes":"先说明问题背景。"},{"title":"优化思路","blocks":[{"type":"paragraph","text":"比较候选方案并验证约束。"}]}]}}
```

支持可编辑文字、要点、表格及工作区 PNG/JPEG 图片，长正文自动分页。按内容安排标题、正文与表格，复杂内容分为多页，避免密集长段。页数可能因自动分页增加，应以工具回执为准。

修改已有演示先 inspect_office_document 完整读取相关部件，再 edit_xml 保留其他页、布局、备注与关系。当前生成接口没有独立动画、视频或原生 PPT 图表参数，不声称已实现这些元素；可使用现有工作区图片。

成功回执提供预览与待确认文件；确认保存并回读后才能称已保存。此流程无需用户安装 Node、Playwright 或运行代码。
