# Skill 市场扩展

正式路径为 `/sjtu-learning-assistant/skill-market/`。产品介绍、市场、组件库与全部14章共用导航，保留白灰界面和首屏、页尾黑色墨流。

2026-12-19 将原4,321项市场索引精简为1,000个Skill：GitHub 88项、第三方分享912项，推荐17项。原资源含GitHub链接即归为GitHub；下载托管仓库不作为来源依据。已核查155个仓库，读取129个公开Skill入口，保留36个可确认作者Skill源码的资源；其他可访问GitHub项目明确标为相关仓库。

筛选检查入口结构、触发与输入输出、步骤和验收、依赖与引用、包体完整性，移出重复单服务模板、专用业务工具、缺失引用、下载失败与低完整性内容，并按学习、调研、通用、可视化、生活覆盖取舍。等级为静态评审，不能代表1,000项业务实测通过。已知宿主限制和许可继续放在详情中。

所有保留项均有独立GitHub Release ZIP和SHA-256，沿用原包文件与许可证。移出3,321项仅收敛市场索引，不删除历史Release。原包位于本仓库 `skills-20261219-01` 至 `05` 的非Latest Release，网站仅发布界面和精选索引。

市场默认显示全部Skill，保留推荐、收藏、搜索、分类、来源与等级筛选；卡片保留标题、用途、等级、来源、下载和详情，依赖、许可与核验记录集中在详情。

发布通过 `.github/workflows/product-showcase.yml`，构建组件展示后运行 `website/scripts/assemble-site.mjs` 并部署GitHub Pages。

本地预览：`node website/scripts/build-market.mjs`。包体验证：将各Release原包放入按标签分组的缓存目录，执行 `SKILL_DOWNLOADS_CACHE=/实际缓存目录 node website/scripts/verify-market.mjs`，检查全部1,000包的字节和SHA-256，并保留原介绍源码与黑色墨流检查。
