---
name: course-knowledge
description: 定位本机课程、知识库和课件正文，保留课程归属、学期与原文依据。适用于课程导航、资料盘点、知识点查找和课程总结。
author: "zhoujirui"
---

# 课程与资料

在课程数据库、归档文件和知识库之间选择合适的读取入口，复用模型的归纳与总结能力。

- 跨课程盘点先 list_courses 和 get_material_tree；查文件名使用 search_course_files，知识问题使用下列 Wiki 链路。
- 知识点问题优先 browse_knowledge_wiki，按 source_ids 读取 read_compiled_knowledge；必要时 read_course_file_text 分页核实原课件。先用 list_courses 定位 term_id/course_id；读取地图正文后按语义选概念，再按 source_ids 核验原 MD。无 Wiki 时传 fallback_reason 明确降级原因，再按学期课程检索正文。
- 元数据只能证明文件和分类存在。课件摘要、章节知识点和通知内容必须来自实际读取的正文；保留课程、学期和页码或来源标识。
- 本地、云端、remote 是副本可用状态；remote 不等于文件不存在。结果截断时说明范围并缩小查询。
- 整理建议不代表已移动或删除文件。总结、归类、对比的结构由模型按任务决定，不套固定五段模版。
