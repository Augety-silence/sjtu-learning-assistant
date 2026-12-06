# 仓库与模块索引

| 目录 | 内容 |
| --- | --- |
| `sjtu_learning_assistant/` | 数据服务、配置、校园认证、Agent、同步与预览 |
| `dashboard-web/src/` | React 页面、组件和前端桥接 |
| `agent_presets/` | Agent 权限清单和内置技能包 |
| `migrations/` | 数据库迁移 |
| `packaging/` | Mac/Windows PyInstaller 和安装器配置 |
| `scripts/` | 检查、原生构建、验包与发行 |
| `tests/` | 后端回归，前端测试位于 dashboard-web/src/test |
| `docs/user-guide/` | 当前用户说明 |
| `docs/development/` | 当前开发和发行说明 |
| `docs/releases/` | 按版本的发布范围 |
| `docs/verification/` | 已审阅的历史验收证据 |
| `docs/archive/` | 历史实验、工作日志与旧交接 |

## 定位常见能力

| 能力 | 主要入口 |
| --- | --- |
| 桌面启动 | `desktop_app.py`、`frontend_startup.py` |
| 配置和版本线 | `local_settings.py`、`version_profiles.py`、`local_credential_store.py` |
| 旧凭据迁移 | `credential_migration.py`、`unified_keychain.py` |
| Agent 权限与工具 | `agent_runtime/loop.py`、`agent_runtime/tools.py`、`agent_presets/manifest.json` |
| 校园官方查询 | `jaccount.py`、`official_campus_queries.py` |
| 网页与问卷 | `campus_web.py`、`campus_web_macos.py`、`campus_questionnaire.py` |
| MCP 配置和安装 | `mcp_config_assistant.py`、`mcp_packages.py`、`external_mcp.py` |
| Office 与 Excel | `office_documents.py`、`spreadsheet_documents.py`、`spreadsheet_styles.py`、`spreadsheet_preview.py` |
| 更新与安装 | `update_service.py`、`update_installer.py` |

Python 短路径相对于 `sjtu_learning_assistant/`。界面通过桌面桥接调用业务，站点会话与官方 API 授权按来源隔离。源码仓库不保存用户凭据或课程数据，打包产物不参与源码归档。
