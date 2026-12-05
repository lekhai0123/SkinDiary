$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'process-ownership.ps1')
. (Join-Path $PSScriptRoot 'service-probes.ps1')
. (Join-Path $PSScriptRoot 'model-control.ps1')
$taskRoot=Split-Path $PSScriptRoot -Parent
$taskRuntime=Join-Path $PSScriptRoot 'runtime'
$taskConfig=Join-Path $taskRuntime 'reranker-runtime.json'
if (!(Test-Path -LiteralPath $taskConfig)) { return }
$taskSettings=Get-Content -LiteralPath $taskConfig -Raw | ConvertFrom-Json
if (!$taskSettings.enabled) { return }
if (!(Test-Path -LiteralPath $taskSettings.python)) { throw 'Reranker Python environment missing' }
$taskDevice=[string]$taskSettings.device
if(!$taskDevice){$taskDevice='cuda'}
if($taskDevice -notin @('cpu','cuda')){throw 'Invalid reranker runtime device'}
$env:MODEL_CONTROL_TOKEN=Get-ProjectModelControlToken
$env:RERANKER_DEVICE=$taskDevice
$rerankerListener=Get-NetTCPConnection -LocalPort 8768 -State Listen -ErrorAction SilentlyContinue
if($rerankerListener) {
    if(!(Test-LocalService -Port 8768 -Kind reranker)) { throw 'Port 8768 is occupied by an unverified or stale service. Check the listener and restart it deliberately before retrying.' }
    Register-ProjectListener -Port 8768 -Service 'reranker' -ExpectedExecutable $taskSettings.python -CommandPattern '-m\s+uvicorn.*--port\s+8768' -RuntimeDirectory $taskRuntime | Out-Null
} else {
    $env:HF_HUB_DISABLE_XET='1'
    $env:HF_HUB_OFFLINE='1'
    $rerankerProcess=Start-Process -FilePath $taskSettings.python -ArgumentList @('-m','uvicorn','reranker.service:app','--host','127.0.0.1','--port','8768','--no-access-log') -WorkingDirectory $taskRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $taskRuntime 'reranker.out.log') -RedirectStandardError (Join-Path $taskRuntime 'reranker.err.log') -PassThru
    Wait-LocalServiceReady -Process $rerankerProcess -Port 8768 -Kind reranker -ServiceName 'reranker' -TimeoutMilliseconds 120000 | Out-Null
    Register-ProjectListener -Port 8768 -Service 'reranker' -ExpectedExecutable $taskSettings.python -CommandPattern '-m\s+uvicorn.*--port\s+8768' -RuntimeDirectory $taskRuntime | Out-Null
}
