# Windows 手动更新

Windows 更新文件下载到桌面后，双击 `SJTU-Learning-Assistant-版本号-Windows-x64-Setup.exe`，按安装向导替换现有程序。无需先卸载旧版；同版本的修复包也可用同样方式覆盖安装。

安装器保持稳定的应用标识，优先沿用原安装目录、安装范围和快捷方式选择。首次安装默认可使用当前用户权限；之前安装给所有用户时，系统可能再次请求管理员授权。运行中的旧程序或 Python 扩展被占用时，安装向导会提示正常关闭，请先保存内容并退出应用。更新后可在安装结束页选择启动新版。

覆盖只替换程序及其 `_internal` 运行文件，保留原有学习资料、版本配置、账号凭据和校园网页登录数据。安装器也没有删除用户资料的卸载步骤。安装结束后，应用会按原有版本配置规则使用或准备兼容资料；网站会话是否有效仍由学校服务器决定。如果相关功能要求重新登录或授权，在官方页面或系统提示中完成即可，不需要主动清空原配置。

检测到已有 WebView2 运行时就继续安装；缺少时，安装器会请求确认安装微软运行时，并在安装后再次检查。拒绝或检查失败会停止应用安装。缺少运行时的静默安装不代替用户授权；构建验收须预先准备 WebView2。

手动下载安装不会建立代码签名或 SmartScreen 信誉。保留 Windows 自身的安全检查；如果系统不允许运行安装器，应停止并核对下载来源或联系管理员，不关闭安全保护或按此文档绕过提示。

## 开发验收范围

`scripts/verify_windows_setup.py` 仅在隔离 Windows CI 中运行：首次安装到中文含空格目录；放入旧程序字节及过期 `_internal` 标记后，同版再次运行 Setup，刻意省略 `/DIR` 验证安装器读取原目录，并检查最终程序资源哈希。该旧字节标记是受控测试数据，不代表另一个历史发行包。

验收同时比较学习文件、设置、版本元数据、合成凭据、合成浏览器资料及安装目录的非程序配置；完成原生启动和 Office 检查后运行自带卸载程序，再确认上述文件仍然保留。报告字段继续兼容现有发布校验；`configuration_preserved`、`non_program_files_preserved` 现在也包含卸载后的检查。

本轮源码测试覆盖参数边界、默认目录回用失效、卸载数据破坏及失败传播。开发环境不能编译或运行 Windows Setup，因此交互式双击、UAC、真实文件占用和实际历史版本升级仍须在 Windows 构建或用户机器上验证。不得将源码测试视作安装包已通过验收或 Windows 信任问题已经解决。

参考：[Inno 旧安装目录](https://jrsoftware.org/ishelp/topic_setup_usepreviousappdir.htm)、[旧安装范围](https://jrsoftware.org/ishelp/topic_setup_usepreviousprivileges.htm)、[关闭占用程序](https://jrsoftware.org/ishelp/topic_setup_closeapplications.htm)、[占用扫描范围](https://jrsoftware.org/ishelp/topic_setup_closeapplicationsfilter.htm)。
