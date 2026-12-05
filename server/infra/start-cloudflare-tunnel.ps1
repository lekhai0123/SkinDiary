[CmdletBinding()]
param([switch]$SkipStart)

$ErrorActionPreference = 'Stop'
$infra = $PSScriptRoot
$runtime = Join-Path $infra 'runtime'
$server = Split-Path $infra -Parent
$app = Split-Path $server -Parent
$cloudflared = Join-Path $runtime 'cloudflared/cloudflared.exe'
$connectorTokenFile = Join-Path $runtime 'cloudflare-tunnel-token.txt'
$apiTokenFile = Join-Path $runtime 'cloudflare-api-token.txt'
$hostname = $env:DATN_PUBLIC_HOSTNAME
if (!$hostname) { throw 'Set DATN_PUBLIC_HOSTNAME to the public host name of your tunnel.' }
$apiUrl = 'http://127.0.0.1:8765/api/health'

if (!(Test-Path -LiteralPath $cloudflared)) {
    throw "cloudflared is not installed at $cloudflared. Install it from Cloudflare and retry."
}

$tunnelProcesses = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.Name -eq 'cloudflared.exe' })
if ($tunnelProcesses.Count) { throw "cloudflared is already running (PID $($tunnelProcesses[0].ProcessId)). Stop the old Quick Tunnel with Ctrl+C before starting the named tunnel." }

$listener = @(Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue)
if (!$listener -and !$SkipStart) {
    & (Join-Path $infra 'start-project.ps1')
    $listener = @(Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue)
}
if (!$listener) { throw 'Backend API is stopped. Start the project first or omit -SkipStart.' }
if (@($listener | Where-Object { $_.LocalAddress -notin @('127.0.0.1', '::1') }).Count) {
    throw 'Backend API is not loopback-only. Stop it and restart with the project launcher before tunneling.'
}

if (!(Test-Path -LiteralPath $apiTokenFile)) {
    throw 'App API access token is missing. Start or restart the backend with infra/start-project.ps1 first.'
}
$token = (Get-Content -LiteralPath $apiTokenFile -Raw).Trim()
if ($token -notmatch '^[a-f0-9]{64}$') { throw 'Tunnel access token file is invalid.' }
if (!(Test-Path -LiteralPath $connectorTokenFile)) {
    throw "Copy the full Tunnel connector token into $connectorTokenFile. Do not share the token in chat."
}
$connectorToken = (Get-Content -LiteralPath $connectorTokenFile -Raw).Trim()
if ($connectorToken.Length -lt 100 -or $connectorToken -match '\s') { throw 'Cloudflare Tunnel connector token file is invalid.' }

$lms = Join-Path $env:USERPROFILE '.lmstudio/bin/lms.exe'
if (!(Test-Path -LiteralPath $lms)) { throw "LM Studio CLI is missing: $lms" }
$modelId = 'gemma-4-e2b-it'
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
$lmStudioGui = Join-Path $env:LOCALAPPDATA 'Programs/LM Studio/LM Studio.exe'
$guiRunning = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.Name -eq 'LM Studio.exe' }).Count -gt 0
if (!$guiRunning -and (Test-Path -LiteralPath $lmStudioGui)) { Start-Process -FilePath $lmStudioGui }
if (!(Get-NetTCPConnection -LocalPort 1234 -State Listen -ErrorAction SilentlyContinue)) {
    & $lms server start --port 1234 --bind 127.0.0.1
    if ($LASTEXITCODE -ne 0 -and !(Get-NetTCPConnection -LocalPort 1234 -State Listen -ErrorAction SilentlyContinue)) {
        throw 'LM Studio API failed to start. Check the local LM Studio app.'
    }
}
$modelListText = (& $lms ps --json | Out-String).Trim()
$loadedModels = if ($modelListText) { @($modelListText | ConvertFrom-Json) } else { @() }
if (!@($loadedModels | Where-Object { $_.identifier -eq $modelId }).Count) {
    & $lms load $modelId --gpu max --context-length 4096 --parallel 1
    if ($LASTEXITCODE -ne 0) { throw "LM Studio could not load $modelId." }
}

try {
    $health = Invoke-RestMethod -Uri $apiUrl -TimeoutSec 10
} catch {
    throw 'Backend API health check failed. Inspect server/infra/runtime/backend.err.log.'
}
if ($health.chat_ready -ne $true) {
    $blockers = @($health.not_ready_reasons) -join ', '
    throw "Chat is not ready ($blockers). Check the active KB, LM Studio model, and model token before exposing the tunnel."
}

# Probe the same proxy headers Cloudflare supplies. This prevents a public
# tunnel from starting against an API process that has not loaded the gate.
$headers = @{ 'CF-Connecting-IP' = '198.51.100.24' }
$unauthenticatedStatus = 0
try {
    $null = Invoke-RestMethod -Uri $apiUrl -Headers $headers -TimeoutSec 10
} catch {
    try { $unauthenticatedStatus = [int]$_.Exception.Response.StatusCode } catch { }
}
if ($unauthenticatedStatus -ne 401) {
    throw 'Backend API is not enforcing the Cloudflare tunnel token. Restart only the backend through the project manager, then retry.'
}
$headers['X-DATN-Tunnel-Token'] = $token
try {
    $null = Invoke-RestMethod -Uri $apiUrl -Headers $headers -TimeoutSec 10
} catch {
    throw 'Tunnel token probe failed. Restart the backend from infra/start-project.ps1 and check its runtime token file.'
}

Write-Host ''
Write-Host "Starting the named Cloudflare Tunnel for https://$hostname." -ForegroundColor Cyan
Write-Host 'Only this API is proxied. Admin (8767), databases, model services, and worker stay local.' -ForegroundColor DarkGray
Write-Host "Configure the Tunnel public hostname in Cloudflare to route $hostname to http://127.0.0.1:8765."
Write-Host 'On the Android app, Settings > Kết nối máy chủ uses the HTTPS hostname and cloudflare-api-token.txt.' -ForegroundColor Yellow
Write-Host 'Press Ctrl+C here to stop external access. This does not install a Windows service.' -ForegroundColor DarkGray
Write-Host ''

& $cloudflared tunnel --no-autoupdate run --token-file $connectorTokenFile
if ($LASTEXITCODE -ne 0) { throw "cloudflared exited with code $LASTEXITCODE." }
