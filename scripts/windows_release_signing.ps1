param(
    [string]$TargetFile = "",
    [ValidateSet("unsigned", "required")][string]$Mode = "unsigned",
    [string]$Thumbprint = "",
    [string]$PublisherSubject = "",
    [string]$TimestampUrl = "",
    [string]$SignToolPath = "",
    [switch]$CheckIdentity,
    [switch]$VerifyOnly
)
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false
Set-StrictMode -Version Latest
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
if ($CheckIdentity -and ($TargetFile -or $VerifyOnly -or $Mode -ne "required")) {
    throw "Identity preflight accepts only a required signing identity."
}
if (-not $CheckIdentity) {
    $target = Get-Item -LiteralPath $TargetFile
    if ($target.PSIsContainer -or ($target.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Release target is not a regular file."
    }
}
$verified = $false
if ($Mode -eq "required") {
    if ($Thumbprint -notmatch '^[0-9A-Fa-f]{40}$' -or -not $PublisherSubject -or -not $TimestampUrl) {
        throw "Complete certificate identity and timestamp are required."
    }
    $certificate = Get-Item -LiteralPath ("Cert:\CurrentUser\My\" + $Thumbprint)
    if (-not $certificate.HasPrivateKey -or $certificate.Subject -cne $PublisherSubject -or
        $certificate.Subject -ceq $certificate.Issuer -or
        $certificate.NotBefore -gt (Get-Date) -or $certificate.NotAfter -le (Get-Date) -or
        -not @($certificate.EnhancedKeyUsageList | Where-Object { $_.ObjectId -eq "1.3.6.1.5.5.7.3.3" }).Count) {
        throw "The pinned certificate is not an eligible code-signing identity."
    }
    if (-not $SignToolPath) {
        $command = Get-Command signtool.exe -ErrorAction SilentlyContinue
        if ($command) { $SignToolPath = $command.Source }
    }
    if (-not $SignToolPath) {
        $sdk = Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\bin"
        if (Test-Path -LiteralPath $sdk -PathType Container) {
            foreach ($version in (Get-ChildItem -LiteralPath $sdk -Directory | Sort-Object Name -Descending)) {
                $candidate = Join-Path $version.FullName "x64\signtool.exe"
                if (Test-Path -LiteralPath $candidate -PathType Leaf) { $SignToolPath = $candidate; break }
            }
        }
    }
    if (-not $SignToolPath -or -not (Test-Path -LiteralPath $SignToolPath -PathType Leaf) -or
        [IO.Path]::GetFileName($SignToolPath) -ine "signtool.exe") {
        throw "Windows SDK signtool.exe is required."
    }
    $chain = [Security.Cryptography.X509Certificates.X509Chain]::new()
    try {
        $chain.ChainPolicy.RevocationMode = [Security.Cryptography.X509Certificates.X509RevocationMode]::Online
        $chain.ChainPolicy.UrlRetrievalTimeout = [TimeSpan]::FromSeconds(15)
        $null = $chain.ChainPolicy.ApplicationPolicy.Add([Security.Cryptography.Oid]::new("1.3.6.1.5.5.7.3.3"))
        if (-not $chain.Build($certificate)) { throw "Code-signing certificate trust chain failed." }
    } finally { $chain.Dispose() }
    if ($CheckIdentity) {
        [ordered]@{ schema = 1; mode = "required"; identity_ready = $true
            signer_subject = $certificate.Subject; signer_thumbprint = $certificate.Thumbprint.ToUpperInvariant()
            certificate_chain_verified = $true; smartscreen_reputation = "not-measured"
        } | ConvertTo-Json -Compress
        return
    }
    if (-not $VerifyOnly) {
        & $SignToolPath sign /sha1 $Thumbprint /s My /fd SHA256 /tr $TimestampUrl /td SHA256 $target.FullName *> $null
        if ($LASTEXITCODE -ne 0) { throw "Signing or RFC3161 timestamp failed." }
    }
    & $SignToolPath verify /pa /all /tw $target.FullName *> $null
    if ($LASTEXITCODE -ne 0) { throw "Authenticode trust or timestamp verification failed." }
    $verified = $true
}
$signature = Get-AuthenticodeSignature -LiteralPath $target.FullName
$signerSubject = ""
$signerThumbprint = ""
if ($null -ne $signature.SignerCertificate) {
    $signerSubject = $signature.SignerCertificate.Subject
    $signerThumbprint = $signature.SignerCertificate.Thumbprint
}
[ordered]@{
    schema = 1
    sha256 = (Get-FileHash -LiteralPath $target.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    signature_status = [string]$signature.Status
    signer_subject = $signerSubject
    signer_thumbprint = $signerThumbprint
    timestamp_present = [bool]($null -ne $signature.TimeStamperCertificate)
    signtool_verified = $verified
} | ConvertTo-Json -Compress
