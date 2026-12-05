[CmdletBinding(SupportsShouldProcess=$true, ConfirmImpact='High')]
param([ValidateRange(1,3600)][int]$WorkerGraceSeconds=30)
$ErrorActionPreference='Stop'
$serverRoot=Split-Path $PSScriptRoot -Parent
$runtime=Join-Path $PSScriptRoot 'runtime'
. (Join-Path $PSScriptRoot 'process-ownership.ps1')

$backendPython=Join-Path $serverRoot '../.venv/Scripts/python.exe'
$embeddingPython=Join-Path $PSScriptRoot '../embedding/.venv/Scripts/python.exe'
$embeddingConfig=Join-Path $runtime 'embedding-runtime.json'
if(Test-Path -LiteralPath $embeddingConfig) {
    try {$embeddingPython=[string](Get-Content -LiteralPath $embeddingConfig -Raw | ConvertFrom-Json).python} catch {$embeddingPython=''}
}
$rerankerConfig=Join-Path $runtime 'reranker-runtime.json'
$rerankerPython=''
if(Test-Path -LiteralPath $rerankerConfig) {
    try {$rerankerPython=[string](Get-Content -LiteralPath $rerankerConfig -Raw | ConvertFrom-Json).python} catch {$rerankerPython=''}
}
$ocrPython=Join-Path $serverRoot 'ocr/.env/python.exe'
$ocrConfig=Join-Path $runtime 'ocr-runtime.json'
if(Test-Path -LiteralPath $ocrConfig) {
    try {$ocrPython=[string](Get-Content -LiteralPath $ocrConfig -Raw | ConvertFrom-Json).python} catch {$ocrPython=''}
}
$services=@(
    @{name='embedding';port=8766;exe=$embeddingPython;pattern='-m\s+uvicorn.*--port\s+8766'},
    @{name='backend';port=8765;exe=$backendPython;pattern='-m\s+uvicorn.*--port\s+8765'},
    @{name='admin';port=8767;exe=$backendPython;pattern='-m\s+uvicorn.*--port\s+8767'},
    @{name='reranker';port=8768;exe=$rerankerPython;pattern='-m\s+uvicorn.*--port\s+8768'}
)
foreach($service in $services) {
    $record=Join-Path $runtime "$($service.name).owner.json"
    if(!(Test-Path -LiteralPath $record)) { Write-Output "SKIP $($service.name): no launcher ownership record"; continue }
    if(!$service.exe -or !(Test-Path -LiteralPath $service.exe)) { Write-Output "SKIP $($service.name): configured executable is unavailable"; continue }
    $state=Test-ProjectProcessOwnership -RecordPath $record -Service $service.name -ExpectedExecutable $service.exe -CommandPattern $service.pattern
    if(!$state.owned) { Write-Output "SKIP $($service.name): $($state.reason)"; continue }
    if($PSCmdlet.ShouldProcess("$($service.name) PID $($state.process_id)",'Stop verified project process')) {
        Stop-Process -Id $state.process_id -ErrorAction Stop
        $deadline=(Get-Date).AddSeconds(10)
        while((Get-Process -Id $state.process_id -ErrorAction SilentlyContinue) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 200 }
        if(Get-Process -Id $state.process_id -ErrorAction SilentlyContinue) { Write-Warning "$($service.name) PID $($state.process_id) has not exited; ownership record retained." }
        else {
            Remove-Item -LiteralPath $record -Force
            if($service.name -eq 'admin-worker') { Remove-Item -LiteralPath (Join-Path $runtime 'admin-worker.pid') -Force -ErrorAction SilentlyContinue }
            if($service.name -eq 'qdrant') { Remove-Item -LiteralPath (Join-Path $runtime 'qdrant.pid') -Force -ErrorAction SilentlyContinue }
            Write-Output "STOPPED $($service.name)"
        }
    }
}

# Request a cooperative worker exit. Never terminate a parser in the middle of
# a document; if it does not finish in time, leave PostgreSQL running as well.
$workerMayBeRunning=$false
$workerOwner=Join-Path $runtime 'admin-worker.owner.json'
$workerPidFile=Join-Path $runtime 'admin-worker.pid'
$workerStopFile=Join-Path $runtime 'admin-worker.stop'
$workerOwned=$null
if((Test-Path -LiteralPath $workerOwner) -and $ocrPython -and (Test-Path -LiteralPath $ocrPython)) {
    $workerOwned=Test-ProjectProcessOwnership -RecordPath $workerOwner -Service 'admin-worker' -ExpectedExecutable $ocrPython -CommandPattern 'admin_worker\.py'
}
if($workerOwned -and $workerOwned.owned) {
    if($PSCmdlet.ShouldProcess("admin-worker PID $($workerOwned.process_id)",'Request graceful stop after current document')) {
        Set-Content -LiteralPath $workerStopFile -Value 'stop-after-current-job' -Encoding ascii
        $deadline=(Get-Date).AddSeconds($WorkerGraceSeconds)
        while((Get-Process -Id $workerOwned.process_id -ErrorAction SilentlyContinue) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 250 }
        if(Get-Process -Id $workerOwned.process_id -ErrorAction SilentlyContinue) {
            $workerMayBeRunning=$true
            Write-Warning "admin-worker is still processing; stop marker remains and PostgreSQL will stay running. Rerun stop-project.ps1 after it exits."
        } else {
            Remove-Item -LiteralPath $workerOwner,$workerPidFile,$workerStopFile -Force -ErrorAction SilentlyContinue
            Write-Output 'STOPPED admin-worker cooperatively'
        }
    } else { $workerMayBeRunning=$true }
} elseif(Test-Path -LiteralPath $workerPidFile) {
    try {
        $legacyPid=[int](Get-Content -LiteralPath $workerPidFile -Raw)
        $legacy=Get-CimInstance Win32_Process -Filter "ProcessId = $legacyPid" -ErrorAction SilentlyContinue
        if($legacy -and $ocrPython -and (Test-Path -LiteralPath $ocrPython) -and $legacy.ExecutablePath -ieq $ocrPython -and $legacy.CommandLine -match 'admin_worker\.py') {
            $workerMayBeRunning=$true
            Write-Warning 'An older document worker has no launcher owner record; it is left running and PostgreSQL will not be stopped.'
        } elseif($legacy) {
            $workerMayBeRunning=$true
            Write-Warning 'A process still matches the legacy worker PID but its identity is not verifiable; PostgreSQL will not be stopped.'
        }
    } catch { $workerMayBeRunning=$true; Write-Warning 'Could not verify legacy worker state; PostgreSQL will not be stopped.' }
}

# PostgreSQL is stopped through pg_ctl against this project's exact data directory,
# never by killing the port listener or a postmaster PID.
$pgCtl=Join-Path $runtime 'postgres/pgsql/bin/pg_ctl.exe'
$pgData=Join-Path $PSScriptRoot 'postgres-data'
if((Test-Path -LiteralPath $pgCtl) -and (Test-Path -LiteralPath (Join-Path $pgData 'PG_VERSION'))) {
    & $pgCtl -D $pgData status *> $null
    if($LASTEXITCODE -eq 0) {
        if($workerMayBeRunning) { Write-Output 'SKIP postgresql: an admin worker may still be using the database' }
        elseif($PSCmdlet.ShouldProcess("PostgreSQL data directory $pgData",'Stop through pg_ctl with fast shutdown')) {
            & $pgCtl -D $pgData -m fast -w -t 30 stop
            if($LASTEXITCODE -ne 0) { throw 'PostgreSQL did not stop cleanly; inspect its project log.' }
            Write-Output 'STOPPED postgresql'
        }
    } else { Write-Output 'SKIP postgresql: this project data directory is not running' }
} else { Write-Output 'SKIP postgresql: project binaries or data directory are unavailable' }

# Qdrant is deliberately not terminated by port or PID alone. A safe native
# shutdown path is not available in this launcher yet; use its managed console
# only after adding verified process ownership and graceful-stop support.
Write-Output 'Qdrant is unchanged; no safe graceful-stop contract is configured.'
