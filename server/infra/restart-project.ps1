[CmdletBinding(SupportsShouldProcess=$true, ConfirmImpact='High')]
param([ValidateRange(1,3600)][int]$WorkerGraceSeconds=30)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'process-ownership.ps1')

$runtime=Join-Path $PSScriptRoot 'runtime'
$serverRoot=Split-Path $PSScriptRoot -Parent
$backendPython=Join-Path $serverRoot '../.venv/Scripts/python.exe'
$embeddingPython=Join-Path $serverRoot 'embedding/.venv/Scripts/python.exe'
$embeddingConfig=Join-Path $runtime 'embedding-runtime.json'
if(Test-Path -LiteralPath $embeddingConfig) {
    $embeddingPython=[string](Get-Content -LiteralPath $embeddingConfig -Raw | ConvertFrom-Json).python
}
$ocrPython=Join-Path $serverRoot 'ocr/.env/python.exe'
$ocrConfig=Join-Path $runtime 'ocr-runtime.json'
if(Test-Path -LiteralPath $ocrConfig) {
    $ocrPython=[string](Get-Content -LiteralPath $ocrConfig -Raw | ConvertFrom-Json).python
}
$rerankerPython=''
$rerankerConfig=Join-Path $runtime 'reranker-runtime.json'
if(Test-Path -LiteralPath $rerankerConfig) {
    $rerankerSettings=Get-Content -LiteralPath $rerankerConfig -Raw | ConvertFrom-Json
    if($rerankerSettings.enabled) {$rerankerPython=[string]$rerankerSettings.python}
}

# A restart may only stop listeners created by this project's launcher. Refuse
# stale, legacy, or otherwise unowned processes instead of guessing by port.
$services=@(
    @{name='embedding';port=8766;exe=$embeddingPython;pattern='-m\s+uvicorn.*--port\s+8766'},
    @{name='backend';port=8765;exe=$backendPython;pattern='-m\s+uvicorn.*--port\s+8765'},
    @{name='admin';port=8767;exe=$backendPython;pattern='-m\s+uvicorn.*--port\s+8767'}
)
if($rerankerPython) {$services+=@{name='reranker';port=8768;exe=$rerankerPython;pattern='-m\s+uvicorn.*--port\s+8768'}}
foreach($service in $services) {
    $listeners=@(Get-NetTCPConnection -LocalPort $service.port -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
    if(!$listeners.Count) {continue}
    if($listeners.Count -ne 1) {throw "Restart refused: port $($service.port) has multiple listeners."}
    $record=Join-Path $runtime "$($service.name).owner.json"
    $ownership=Test-ProjectProcessOwnership -RecordPath $record -Service $service.name -ExpectedExecutable $service.exe -CommandPattern $service.pattern
    if(!$ownership.owned -or [int]$ownership.process_id -ne [int]$listeners[0]) {
        throw "Restart refused: port $($service.port) is held by an unowned or stale listener. Verify and stop it deliberately first."
    }
}

# A live parser worker must be owned and stoppable cooperatively; never restart
# PostgreSQL underneath an unverified legacy worker.
$workerOwner=Join-Path $runtime 'admin-worker.owner.json'
$workerProcesses=@(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.ExecutablePath -ieq $ocrPython -and $_.CommandLine -match 'admin_worker\.py'
})
foreach($worker in $workerProcesses) {
    $ownership=Test-ProjectProcessOwnership -RecordPath $workerOwner -Service 'admin-worker' -ExpectedExecutable $ocrPython -CommandPattern 'admin_worker\.py'
    if(!$ownership.owned -or [int]$ownership.process_id -ne [int]$worker.ProcessId) {
        throw 'Restart refused: a legacy/unowned OCR worker is running; it must finish and be managed deliberately first.'
    }
}

if($PSCmdlet.ShouldProcess('Managed local DATN services','Stop safely and start again')) {
    & (Join-Path $PSScriptRoot 'stop-project.ps1') -WorkerGraceSeconds $WorkerGraceSeconds -Confirm:$false
    & (Join-Path $PSScriptRoot 'start-project.ps1')
    Write-Output 'Restart sequence completed; run infra/status-project.ps1 to inspect service readiness.'
}
