param([string]$Bootstrapper = "", [string]$Output = "")
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Protect-WebView2ProbeText([string]$Text, [string[]]$ControlledPaths, [int]$Budget = 448) {
    if ($Budget -lt 0 -or $Budget -gt 512) { throw "诊断文本预算无效。" }
    if ($Text.Length -gt 16384) { $Text = $Text.Substring(0, 16384) }
    foreach ($path in $ControlledPaths) {
        if (-not [string]::IsNullOrEmpty($path)) {
            $Text = [regex]::Replace($Text, [regex]::Escape($path), "[path]", [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
        }
    }
    $Text = [regex]::Replace($Text, '(?is)-----BEGIN [A-Z0-9 ]+-----.*?(?:-----END [A-Z0-9 ]+-----|$)', '[pem]')
    $Text = [regex]::Replace($Text, '(?im)\b(?:authorization|proxy-authorization)\s*[:=][^\r\n;]*', '[credential]')
    $Text = [regex]::Replace($Text, '(?i)\b(?:bearer|basic)\s+[A-Za-z0-9+/_.=-]+', '[credential]')
    $Text = [regex]::Replace($Text, '(?i)\b(?:token|[A-Za-z0-9_]+_token|password|passwd|pwd|secret|api_key|api-key|apikey|client_secret|client-secret|access_key|access-key)\s*[:=]\s*(?:"[^"]*(?:"|$)|''[^'']*(?:''|$)|[^\s,;]+)', '[credential]')
    $Text = [regex]::Replace($Text, '(?i)\b(?:sk[-_][A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9_]{8,}|github_pat_[A-Za-z0-9_]{8,}|AKIA[A-Z0-9]{16}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b', '[credential]')
    $Text = [regex]::Replace($Text, '(?i)\b[a-z][a-z0-9+.-]*://[^\s<>"'']+', '[url]')
    $Text = [regex]::Replace($Text, '(?i)[a-z]:[\\/][^\r\n"''<>|,;]*', '[path]')
    $Text = [regex]::Replace($Text, '\\\\[^\\\r\n\s]+\\[^\r\n"''<>|,;]*', '[path]')
    $Text = [regex]::Replace($Text, '(?<![A-Za-z0-9:])/(?:[^\r\n"''<>|,;]*)', '[path]')
    $Text = [regex]::Replace($Text, '[\x00-\x08\x0b-\x1f\x7f]', ' ')
    $Text = [regex]::Replace($Text, '\s+', ' ').Trim()
    if ($Text.Length -gt $Budget) { $Text = $Text.Substring(0, $Budget) }
    return $Text
}

function Get-WebView2ProbeError([System.Management.Automation.ErrorRecord]$Record, [string[]]$ControlledPaths) {
    $chain = @()
    $messages = @()
    $current = $Record.Exception
    while ($null -ne $current -and $chain.Count -lt 6) {
        $kind = $current.GetType()
        $name = $kind.FullName
        if (-not ($kind.IsPublic -or $kind.IsNestedPublic) -or
            $name.Length -gt 160 -or $name -cnotmatch '^(System|Microsoft)\.[A-Za-z0-9_.+]+$') { $name = "unknown" }
        $chain += [ordered]@{ type = $name; hresult = [int]$current.HResult }
        $messages = @($current.Message) + $messages
        $current = $current.InnerException
    }
    return [ordered]@{
        exception_chain = $chain
        message = Protect-WebView2ProbeText ($messages -join ' | ') $ControlledPaths 448
        error_id = Protect-WebView2ProbeText ([string]$Record.FullyQualifiedErrorId) $ControlledPaths 64
    }
}

function Get-WebView2ProbeRecord([string]$Role, [string]$Path, [string[]]$ControlledPaths) {
    $record = [ordered]@{
        role = $Role; file_present = $false; size = $null; sha256 = $null
        outcome = "file_missing"; signature_status = $null; microsoft_publisher = $null
        exception_chain = @(); message = ""; error_id = ""
    }
    $literal = [System.IO.Path]::GetFullPath($Path)
    if (-not [System.IO.File]::Exists($literal)) { return $record }
    $record.file_present = $true
    $stream = $null
    $hash = $null
    try {
        $stream = [System.IO.File]::OpenRead($literal)
        $record.size = $stream.Length
        $hash = [System.Security.Cryptography.SHA256]::Create()
        $record.sha256 = ([System.BitConverter]::ToString($hash.ComputeHash($stream))).Replace('-', '').ToLowerInvariant()
    } catch {
        # 元数据读取失败仍尝试同一个原生签名查询，不回显文件异常。
    } finally {
        if ($null -ne $stream) { $stream.Dispose() }
        if ($null -ne $hash) { $hash.Dispose() }
    }
    try {
        $signature = Get-AuthenticodeSignature -LiteralPath $literal
        $status = [string]$signature.Status
        $known = @("Valid", "UnknownError", "NotSigned", "HashMismatch", "NotTrusted", "NotSupportedFileFormat", "Incompatible")
        $record.signature_status = if ($status -cin $known) { $status } else { "Unknown" }
        $record.microsoft_publisher = [bool]($null -ne $signature.SignerCertificate -and
            $signature.SignerCertificate.Subject -match '(^|,\s*)O=Microsoft Corporation(,|$)')
        $record.outcome = "queried"
    } catch {
        $record.outcome = "api_error"
        $record.signature_status = $null
        $record.microsoft_publisher = $null
        $errorInfo = Get-WebView2ProbeError $_ $ControlledPaths
        $record.exception_chain = $errorInfo.exception_chain
        $record.message = $errorInfo.message
        $record.error_id = $errorInfo.error_id
    }
    return $record
}

if ($MyInvocation.InvocationName -eq '.') { return }
try {
    $bootstrapperPath = [System.IO.Path]::GetFullPath($Bootstrapper)
    $outputPath = [System.IO.Path]::GetFullPath($Output)
    $systemPowerShell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    $paths = @($bootstrapperPath, $outputPath, $systemPowerShell, $env:RUNNER_TEMP)
    $results = @(
        (Get-WebView2ProbeRecord "bootstrapper" $bootstrapperPath $paths),
        (Get-WebView2ProbeRecord "system_powershell" $systemPowerShell $paths)
    )
    [void][System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($outputPath))
    $json = [ordered]@{ schema = 1; records = $results } | ConvertTo-Json -Depth 6
    [System.IO.File]::WriteAllText($outputPath, $json, (New-Object System.Text.UTF8Encoding($false)))
    exit 0
} catch {
    [Console]::Error.WriteLine("原生签名诊断未完成。")
    exit 1
}
