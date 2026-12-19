# Skill 市场扩展

正式路径为 `/sjtu-learning-assistant/skill-market/`，首页与完整演示均有市场入口。恢复首版白灰界面，在首屏和页尾复用原黑色墨流。

保留 4,314 个 Skill 与 7 个 MCP。每项在卡片与详情提供独立 GitHub Release ZIP 下载地址，标注原作者、许可状态、静态质量、导入结果和使用条件。67 项下载失败、内场依赖、凭据或禁止分发等资源已剔除；包体验证与实际业务效果分别记录。

资源 ZIP 已公开托管在本仓库 `skills-20261219-01` 至 `05` 的非 Latest Release，包含清单和 SHA-256。网站只发布资源索引与界面，不复制大型 ZIP。既有介绍页、黑色墨流、组件库与旧入口继续使用原正式构建。

发布通过 `.github/workflows/product-showcase.yml`：构建组件展示后运行 `website/scripts/assemble-site.mjs`，上传并部署 GitHub Pages。

本地预览：`node website/scripts/build-market.mjs`。包体验证：先将各 Release 原包放入按标签分组的缓存目录，再执行 `SKILL_DOWNLOADS_CACHE=/实际缓存目录 node website/scripts/verify-market.mjs`。
