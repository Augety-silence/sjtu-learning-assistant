# 安装与使用

## 安装

从 [Latest](https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest) 下载适合本机的包。

| 设备 | 文件 |
| --- | --- |
| Apple Silicon Mac | macOS-arm64.dmg，拖入 Applications |
| Windows 10/11 x64 | Windows-x64-Setup.exe |
| Windows 免安装 | Windows-x64-portable.zip，完整解压后启动 |

当前 Mac 包未经过 Apple 公证，Windows 未使用商业代码签名证书。首次打开受系统拦截时，使用系统提供的“打开”或“仍要运行”入口；不要直接在 ZIP 中运行程序。

## 连接与第一次同步

进入设置中的校园账户与连接，按对应卡片完成认证。Canvas、邮箱、云盘和官方校园 API 的权限与会话分别生效，单一网页登录成功不代表全部业务已经授权。

已有旧配置时先使用迁移入口；不要删除原配置后重新开始。Canvas 令牌可在 [Canvas 账户设置](https://oc.sjtu.edu.cn/profile/settings) 创建。邮箱和云盘按当前应用连接流程操作，旧客户端凭据仍保留兼容迁移。

AI 在模型设置中配置服务地址、模型与密钥，并测试连接。未配置 AI 不影响已有同步与资料浏览。资料目录在归档偏好中设置。

完成所需连接后点击“立即同步”。首次同步可能较慢；检查概览、截止事项、消息、课程资料及最后成功时间。失败时保存版本、错误代码和脱敏诊断包，不在公开 Issue 上传密码、令牌或课程原件。

## 常见问题

- 页面为空：先确认所需连接和同步是否成功。
- 某一课程失败：核对该课程的服务器权限与跳过课程设置，不因此清空其他已同步内容。
- 迁移失败：保留旧凭据，使用应用迁移入口重试；详见[迁移说明](version-migration.md)。
- MCP 连接失败：检查官方安装方式、运行命令与认证要求；详见[AI 与扩展](ai-and-extensions.md)。
- 更新失败：从正式 Release 手动下载并覆盖应用，保留用户数据目录。

旧功能专题仍可查阅[历史课程](../course-history.md)、[课程讲义](../knowledge-study-v3.md)和[Windows 打包兼容](../windows-packaging.md)。
