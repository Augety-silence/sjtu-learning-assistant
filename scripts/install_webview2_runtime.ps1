param(
    [ValidateSet("Verify", "Detect", "Install")][string]$Mode = "Install",
    [string]$Bootstrapper = ""
)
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

function Test-MicrosoftSignature([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "WebView2 引导程序不存在。" }
    $signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid -or
        $null -eq $signature.SignerCertificate -or
        $signature.SignerCertificate.Subject -notmatch '(^|,\s*)O=Microsoft Corporation(,|$)') {
        throw "WebView2 引导程序没有有效的 Microsoft Corporation 签名。"
    }
}

function Invoke-OwnedProcess([string]$File, [string]$Arguments, [int]$TimeoutSeconds) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $File
    $info.Arguments = $Arguments
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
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
try {
    switch ($Mode) {
        "Verify" { Test-MicrosoftSignature $Bootstrapper }
        "Detect" {
            $version = Get-WebView2Version
            if (-not $version) { exit 2 }
            Write-Output $version
        }
        "Install" { Install-WebView2Runtime $Bootstrapper $PSCommandPath }
    }
    exit 0
} catch {
    [Console]::Error.WriteLine("WebView2 $Mode 步骤失败；请检查网络、签名验证和运行时安装状态。")
    exit 1
}
