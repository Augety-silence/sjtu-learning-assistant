param(
    [ValidateSet("Verify", "Detect", "Install")][string]$Mode = "Install",
    [string]$Bootstrapper = ""
)
# Windows PowerShell 5.1 只自动加载自己的内置模块；不修改调用者环境。
$env:PSModulePath = [System.IO.Path]::Combine($PSHOME, "Modules")
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Get-WebView2Version {
    $clientKey = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    foreach ($scope in @(
        @([Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryView]::Registry32),
        @([Microsoft.Win32.RegistryHive]::CurrentUser, [Microsoft.Win32.RegistryView]::Default)
    )) {
        $base = $null
        $key = $null
        try {
            $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($scope[0], $scope[1])
            $key = $base.OpenSubKey($clientKey)
            if ($null -ne $key) {
                $version = $null
                if ([version]::TryParse([string]$key.GetValue("pv", ""), [ref]$version) -and $version -gt [version]"0.0.0.0") {
                    return $version.ToString()
                }
            }
        } finally {
            if ($null -ne $key) { $key.Dispose() }
            if ($null -ne $base) { $base.Dispose() }
        }
    }
    return ""
}

function Stop-WebView2SignatureVerification($Diagnostic) {
    $failure = New-Object System.InvalidOperationException "WebView2 引导程序签名验证失败。"
    $failure.Data["WebView2SignatureDiagnostic"] = $Diagnostic
    throw $failure
}

function Get-WebView2ExceptionChain([System.Exception]$Failure) {
    $known = @("PSArgumentException", "RuntimeException", "MethodInvocationException", "ParameterBindingException",
        "PSInvalidOperationException", "PropertyNotFoundException", "UnauthorizedAccessException", "IOException",
        "Win32Exception", "CryptographicException", "ArgumentException", "InvalidOperationException")
    $chain = @()
    $current = $Failure
    while ($null -ne $current -and $chain.Count -lt 3) {
        $name = $current.GetType().Name
        $chain += [ordered]@{
            type = $(if ($name -cin $known) { $name } else { "unknown" })
            hresult = [int]$current.HResult
        }
        $current = $current.InnerException
    }
    return ,$chain
}

function Test-MicrosoftSignature([string]$Path) {
    # 仅记录固定状态和布尔值，证书 Subject、文件路径和 API 异常不进入诊断。
    $diagnostic = [ordered]@{
        schema = 1; stage = "signature"; outcome = "api_file_error"
        file_present = $null; signature_status = $null
        microsoft_publisher = $null; timestamp_present = $null; exception_chain = @()
    }
    try {
        $literalPath = [System.IO.Path]::GetFullPath($Path)
        $present = Test-Path -LiteralPath $literalPath -PathType Leaf
    } catch {
        Stop-WebView2SignatureVerification $diagnostic
    }
    $diagnostic.file_present = [bool]$present
    if (-not $present) {
        $diagnostic.outcome = "file_missing"
        Stop-WebView2SignatureVerification $diagnostic
    }
    try {
        $diagnostic.outcome = "api_lookup_error"
        $signature = Get-AuthenticodeSignature -LiteralPath $literalPath
        $diagnostic.outcome = "api_status_error"
        $status = [string]$signature.Status
        $known = @("Valid", "UnknownError", "NotSigned", "HashMismatch", "NotTrusted", "NotSupportedFileFormat", "Incompatible")
        $diagnostic.signature_status = if ($status -cin $known) { $status } else { "Unknown" }
        $diagnostic.outcome = "api_publisher_error"
        $diagnostic.microsoft_publisher = [bool]($null -ne $signature.SignerCertificate -and
            $signature.SignerCertificate.Subject -match '(^|,\s*)O=Microsoft Corporation(,|$)')
        $diagnostic.outcome = "api_timestamp_error"
        $diagnostic.timestamp_present = [bool]($null -ne $signature.TimeStamperCertificate)
    } catch {
        if ($diagnostic.outcome -eq "api_lookup_error") {
            $diagnostic.exception_chain = Get-WebView2ExceptionChain $_.Exception
        }
        $diagnostic.signature_status = $null
        $diagnostic.microsoft_publisher = $null
        $diagnostic.timestamp_present = $null
        Stop-WebView2SignatureVerification $diagnostic
    }
    if ($diagnostic.signature_status -cne "Valid" -or -not $diagnostic.microsoft_publisher) {
        $diagnostic.outcome = "rejected"
        Stop-WebView2SignatureVerification $diagnostic
    }
    $diagnostic.outcome = "valid"
    return $diagnostic
}

function Invoke-OwnedProcess([string]$File, [string]$Arguments, [int]$TimeoutSeconds) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $File
    $info.Arguments = $Arguments
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.EnvironmentVariables["PSModulePath"] = [System.IO.Path]::Combine(
        $env:SystemRoot, "System32\WindowsPowerShell\v1.0\Modules")
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $info
    try {
        if (-not $process.Start()) { throw "无法启动 WebView2 安装步骤。" }
        if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
            # 仅回收本次创建的 process；不按名称关闭共享 Edge 更新器或用户应用。
            $process.Kill()
            [void]$process.WaitForExit(5000)
            throw "WebView2 安装步骤超时。"
        }
        if ($process.ExitCode -ne 0) { throw "WebView2 安装步骤失败，退出码 $($process.ExitCode)。" }
    } finally { $process.Dispose() }
}

function Install-WebView2Runtime([string]$Path, [string]$ScriptPath) {
    if (Get-WebView2Version) { return }
    $powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    # 独立验签进程避免证书网络校验卡住安装器，中文与空格路径使用显式引号。
    Invoke-OwnedProcess $powershell ('-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $ScriptPath + '" -Mode Verify -Bootstrapper "' + $Path + '"') 30
    if (Get-WebView2Version) { return }
    Invoke-OwnedProcess $Path "/silent /install" 210
    $deadline = [DateTime]::UtcNow.AddSeconds(20)
    do {
        if (Get-WebView2Version) { return }
        Start-Sleep -Milliseconds 500
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "引导程序已退出，但未检测到有效 WebView2 运行时。"
}

# 单元测试可载入函数，不执行安装入口。
if ($MyInvocation.InvocationName -eq '.') { return }
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
try {
    switch ($Mode) {
        "Verify" { Test-MicrosoftSignature $Bootstrapper | ConvertTo-Json -Compress -Depth 4 }
        "Detect" {
            $version = Get-WebView2Version
            if (-not $version) { exit 2 }
            Write-Output $version
        }
        "Install" { Install-WebView2Runtime $Bootstrapper $PSCommandPath }
    }
    exit 0
} catch {
    if ($Mode -eq "Verify" -and $_.Exception.Data.Contains("WebView2SignatureDiagnostic")) {
        $_.Exception.Data["WebView2SignatureDiagnostic"] | ConvertTo-Json -Compress -Depth 4 | Write-Output
    }
    [Console]::Error.WriteLine("WebView2 $Mode 步骤失败；请检查网络、签名验证和运行时安装状态。")
    exit 1
}
