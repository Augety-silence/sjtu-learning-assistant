# GitHub Windows 正式代码签名接入

当前代码支持主程序与 Setup 的正式 Authenticode 签名、RFC 3161 时间戳和最终文件回读。申请到真实证书、配置签名环境之后，使用下列配置启用。未配置证书时仍为未签名验证版；专项测试通过不代表已经签署发行包。

## 证书与签名环境

向受信任 CA 申请与实际发布主体匹配的代码签名证书，完成个人或组织身份验证。个人开发者可以评估 [SSL.com IV 代码签名](https://www.ssl.com/products/software-integrity/code-signing/iv/)；组织可评估 OV。是否接受所在地资料、实际报价及审核结果，以 CA 订单为准，不使用学校或其他未授权主体名义申请。

私钥保存在 CA 提供的云 HSM 或合格硬件设备。可选 [SSL.com eSigner CKA](https://www.ssl.com/how-to/how-to-integrate-esigner-cka-with-ci-cd-tools-for-automated-code-signing/) 或 [DigiCert KeyLocker](https://docs.digicert.com/en/digicert-keylocker.html)；供应商支持通过 Windows 证书存储及 SignTool 进行自动签名。先在专用 Windows 环境完成供应商客户端和身份配置，确认其把选定证书公开于运行账户的 `Cert:\CurrentUser\My`，且可无人值守签名。项目不下载未知客户端版本，不导出代码签名私钥。::cite[27]

为该环境注册 GitHub self-hosted runner，标签必须同时包含 `self-hosted`、`Windows`、`X64`、`sjtu-code-signing`。安装 Python 3.12、Node 22.22.0、Windows SDK SignTool、MSYS2 和 Inno Setup；证书提供器要配置在 runner 的实际运行账户中。签名环境不接收 PR 或任意工作流，当前正式流程仅由发行 tag 或明确的 Release dispatch 使用。

## GitHub 仓库变量

证书就绪后一次性配置下表，证书 SHA-1 指纹和 Subject 是公开身份元数据，私钥及供应商登录凭据不写入这些变量。

| 变量 | 值 |
| --- | --- |
| `SJTU_WINDOWS_SIGNING_MODE` | `required` |
| `SJTU_WINDOWS_SIGNING_RUNNER` | `self-hosted` |
| `SJTU_WINDOWS_CERTIFICATE_SHA1` | 选定证书完整的 40 位 SHA-1 指纹 |
| `SJTU_WINDOWS_PUBLISHER_SUBJECT` | 该证书的完整 Subject，必须逐字一致 |
| `SJTU_WINDOWS_TIMESTAMP_URL` | CA 支持的 RFC 3161 时间戳服务；省略时使用 `http://timestamp.digicert.com` |
| `SJTU_WINDOWS_SIGNTOOL_PATH` | 可选，所用 Windows SDK 的 `signtool.exe` 完整路径 |

初始化阶段先验证这些字段：任何部分配置、未知模式或错误 runner 都停止，拒绝自动降级。`required` 只选择固定标签的签名 runner。Windows 在构建前核验当前用户证书、私钥关联、Subject、指纹、有效期、代码签名 EKU 和系统信任链。云 HSM 的远端可用性仍以实际签名结果为准。

在签名环境可先运行：

```powershell
python scripts/windows_release_signing.py --preflight --output build/windows-signing-preflight.json
```

以上命令不签署文件。成功后按项目现有发行流程推送新的候选 tag，保持旧标签与公开版本不变。

## 发行顺序与验收

1. 验证配置与真实证书身份，随后执行既有测试及 PyInstaller。
2. 主 EXE 用 SHA-256 签名并加时间戳，验证 `signtool verify /pa /all /tw` 和系统 Authenticode，然后执行原生验收和便携 ZIP 打包。
3. Inno Setup 构建后签署最终 Setup，再执行真实安装与覆盖安装验证。
4. 对两份最终文件只验签、不重新签署，回读下载清单；主程序、Setup 必须使用同一固定证书，ZIP 内主程序必须与已验证字节相同。`required` 模式拒绝未签名或其他发布者报告。
5. 两端全部既有门禁通过后公开发布。原生签名报告作为 Actions 的 `windows-publisher-signatures-<run>-<attempt>` artifact 保留，含公开身份与最终摘要，不含证书私钥或供应商凭据。

`Windows signing integration smoke` 使用 GitHub 托管 Windows 做原生验签、缺失证书失败、临时自签名证书拒绝、配置与报告绑定测试。临时测试证书只进入个人证书存储，测试结束删除，绝不添加到受信任根存储或用于发布。该 workflow 不请求真实签名授权，不产生正式安装包。

签名验证通过仅表示发布者身份、文件完整性及时间戳通过；仍不保证新文件立即获得 SmartScreen 下载信誉。保持相同发布者身份和稳定正式下载渠道，避免频繁更换证书。[微软签名选项说明](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options)。::cite[21]
