$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'process-ownership.ps1')
. (Join-Path $PSScriptRoot 'service-probes.ps1')
$taskRoot = Split-Path $PSScriptRoot -Parent
$taskRuntime = Join-Path $PSScriptRoot 'runtime'
$taskPython = Join-Path $taskRoot '../.venv/Scripts/python.exe'
$taskOcrPython = Join-Path $taskRoot 'ocr/.env/python.exe'
$taskLegacyOcrPython = $taskOcrPython
$taskOcrDevice = 'auto'
$taskOcrConfig = Join-Path $taskRuntime 'ocr-runtime.json'
if (Test-Path -LiteralPath $taskOcrConfig) {
    $taskOcrSettings = Get-Content -LiteralPath $taskOcrConfig -Raw | ConvertFrom-Json
    if ($taskOcrSettings.device -notin @('cpu','cuda','auto') -or !(Test-Path -LiteralPath $taskOcrSettings.python)) { throw 'Invalid OCR runtime configuration' }
    $taskOcrPython = [string]$taskOcrSettings.python
    $taskOcrDevice = [string]$taskOcrSettings.device
}
& $taskPython (Join-Path $taskRoot 'admin_setup.py')
if ($LASTEXITCODE -ne 0) { throw 'Administrator setup failed' }
$adminListener=Get-NetTCPConnection -LocalPort 8767 -State Listen -ErrorAction SilentlyContinue
if($adminListener) {
    if(!(Test-LocalService -Port 8767 -Kind admin)) { throw 'Port 8767 is occupied by an unverified or stale service. Check the listener and restart it deliberately before retrying.' }
} else {
    $adminProcess=Start-Process -FilePath $taskPython -ArgumentList @('-m','uvicorn','admin_app:app','--host','127.0.0.1','--port','8767','--no-access-log') -WorkingDirectory $taskRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $taskRuntime 'admin.out.log') -RedirectStandardError (Join-Path $taskRuntime 'admin.err.log') -PassThru
    Wait-LocalServiceReady -Process $adminProcess -Port 8767 -Kind admin -ServiceName 'admin' -TimeoutMilliseconds 60000 | Out-Null
}
Register-ProjectListener -Port 8767 -Service 'admin' -ExpectedExecutable $taskPython -CommandPattern '-m\s+uvicorn.*--port\s+8767' -RuntimeDirectory $taskRuntime | Out-Null
$taskPidFile = Join-Path $taskRuntime 'admin-worker.pid'
$taskRunning = $false
if (Test-Path $taskPidFile) {
    $taskWorkerId = [int](Get-Content $taskPidFile -Raw)
    $taskProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $taskWorkerId" -ErrorAction SilentlyContinue
    # Keep an existing legacy worker until its document finishes; do not launch
    # a second worker or truncate its logs after changing the selected runtime.
    $taskRunning = $taskProcess -and $taskProcess.ExecutablePath -in @($taskOcrPython,$taskLegacyOcrPython) -and $taskProcess.CommandLine -match 'admin_worker.py'
}
if (-not $taskRunning) {
    Remove-Item -LiteralPath (Join-Path $taskRuntime 'admin-worker.stop') -Force -ErrorAction SilentlyContinue
    $env:DOCLING_DEVICE = $taskOcrDevice
    $taskWorker = Start-Process -FilePath $taskOcrPython -ArgumentList @('admin_worker.py') -WorkingDirectory $taskRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $taskRuntime 'admin-worker.out.log') -RedirectStandardError (Join-Path $taskRuntime 'admin-worker.err.log')
    $taskWorker.Id | Set-Content $taskPidFile -Encoding ascii
    Register-ProjectLaunchedProcess -LauncherProcessId $taskWorker.Id -Service 'admin-worker' -ExpectedExecutable $taskOcrPython -CommandPattern 'admin_worker\.py' -RuntimeDirectory $taskRuntime | Out-Null
}
Write-Output 'Document administration: http://127.0.0.1:8767. Login details: infra/runtime/admin-access.txt'
