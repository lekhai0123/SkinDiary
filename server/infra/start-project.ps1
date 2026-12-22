param([switch]$SkipReranker)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'process-ownership.ps1')
. (Join-Path $PSScriptRoot 'service-probes.ps1')
$projectServer=Split-Path $PSScriptRoot -Parent
$runtimeDirectory=Join-Path $PSScriptRoot 'runtime'
New-Item -ItemType Directory -Force -Path $runtimeDirectory | Out-Null
$tunnelTokenPath=Join-Path $runtimeDirectory 'cloudflare-api-token.txt'
if(!(Test-Path -LiteralPath $tunnelTokenPath)) {
    $tunnelTokenBytes=New-Object byte[] 32
    $tunnelTokenGenerator=[System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {$tunnelTokenGenerator.GetBytes($tunnelTokenBytes)} finally {$tunnelTokenGenerator.Dispose()}
    [System.IO.File]::WriteAllText($tunnelTokenPath,[BitConverter]::ToString($tunnelTokenBytes).Replace('-','').ToLowerInvariant())
}
$env:CLOUDFLARE_TUNNEL_ACCESS_TOKEN=(Get-Content -LiteralPath $tunnelTokenPath -Raw).Trim()
if($env:CLOUDFLARE_TUNNEL_ACCESS_TOKEN -notmatch '^[a-f0-9]{64}$') {throw 'Cloudflare tunnel token file is invalid.'}
. (Join-Path $PSScriptRoot 'model-control.ps1')
$env:MODEL_CONTROL_TOKEN=Get-ProjectModelControlToken
& (Join-Path $PSScriptRoot 'start-dev.ps1')
function Start-LocalApi($port,$pythonPath,$arguments,$logName,$kind) {
    $pattern='-m\s+uvicorn.*--port\s+'+$port
    $listener=Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if($listener) {
        # Backend health can take a few seconds while it checks LM Studio and
        # retrieval readiness. A 2s timeout can misclassify our own listener
        # as stale under normal machine load.
        $probeTimeout=if($kind -eq 'backend'){8}else{3}
        if(!(Test-LocalService -Port $port -Kind $kind -TimeoutSeconds $probeTimeout)) {throw "Port $port is occupied by an unverified or stale service. Check the listener and restart it deliberately before retrying."}
        Register-ProjectListener -Port $port -Service $logName -ExpectedExecutable $pythonPath -CommandPattern $pattern -RuntimeDirectory $runtimeDirectory | Out-Null
        return
    }
    if(!(Test-Path -LiteralPath $pythonPath)) {throw "Python environment missing: $pythonPath"}
    $apiProcess=Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory $projectServer -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtimeDirectory "$logName.out.log") -RedirectStandardError (Join-Path $runtimeDirectory "$logName.err.log") -PassThru
    Wait-LocalServiceReady -Process $apiProcess -Port $port -Kind $kind -ServiceName $logName -TimeoutMilliseconds 180000 | Out-Null
    Register-ProjectListener -Port $port -Service $logName -ExpectedExecutable $pythonPath -CommandPattern $pattern -RuntimeDirectory $runtimeDirectory | Out-Null
}
$env:HF_HOME=Join-Path $projectServer 'embedding/cache'
$env:HF_HUB_DISABLE_XET='1'
$embeddingPython=Join-Path $projectServer 'embedding/.venv/Scripts/python.exe'
$env:EMBEDDING_DEVICE='cpu'
$embeddingConfig=Join-Path $runtimeDirectory 'embedding-runtime.json'
if(Test-Path -LiteralPath $embeddingConfig) {
    $embeddingSettings=Get-Content -LiteralPath $embeddingConfig -Raw | ConvertFrom-Json
    if($embeddingSettings.device -notin @('cpu','cuda')) {throw 'Invalid embedding runtime device'}
    $embeddingPython=[string]$embeddingSettings.python
    $env:EMBEDDING_DEVICE=[string]$embeddingSettings.device
}
Start-LocalApi 8766 $embeddingPython @('-m','uvicorn','service:app','--app-dir','embedding','--host','127.0.0.1','--port','8766','--no-access-log') 'embedding' 'embedding'
Start-LocalApi 8765 (Join-Path $projectServer '../.venv/Scripts/python.exe') @('-m','uvicorn','app:app','--host','127.0.0.1','--port','8765','--no-access-log') 'backend' 'backend'
& (Join-Path $PSScriptRoot 'start-admin.ps1')
if(-not $SkipReranker) { & (Join-Path $PSScriptRoot 'start-reranker.ps1') }
Write-Output 'Backend and embedding service launched on localhost. LM Studio requires its local server and the selected model. Logs are in ignored infra/runtime.'
