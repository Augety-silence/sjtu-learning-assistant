# Word 本机参数参考

使用 `propose_office_document`；格式由 `path` 的 `.docx` 决定。

```json
{"path":"复习说明.docx","mode":"create","document":{"title":"建模复习","blocks":[{"type":"heading","text":"学习目标","level":1},{"type":"paragraph","text":"理解目标函数与约束。"},{"type":"bullets","items":["明确变量","建立约束"]},{"type":"table","rows":[["科目","小时"],["建模","3"]]}]}}
```

`blocks` 支持 heading、paragraph、bullets、table、image、page_break。表格单元格为文本；图片使用已读取的工作区 PNG/JPEG 相对路径，提供 caption。正文按用户要求生成，只有主题时先形成完整初稿。

修改现有文件先 `inspect_office_document` 检查正文及部件，指定 part 读取完整 XML，直到 next_offset 为空；使用 mode=edit_xml 和 xml_edits:[{part,xml}]，保留原有未修改内容、样式及关系。当前工具没有专门的修订或批注参数，不无依据承诺已创建修订记录。

生成成功回执表示文件已校验、可预览；卡片确认写入并回读后才表示已保存。
