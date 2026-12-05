param([switch]$InstallPhone)
$ErrorActionPreference='Stop'
$taskServer=Split-Path $PSScriptRoot -Parent
& (Join-Path $PSScriptRoot 'start-project.ps1')
$taskLms=Join-Path $env:USERPROFILE '.lmstudio/bin/lms.exe'
if(Test-Path -LiteralPath $taskLms) {
    # Electron apps must not inherit the editor's Node-only launch flag.
    Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
    $taskLmApp=Join-Path $env:LOCALAPPDATA 'Programs/LM Studio/LM Studio.exe'
    if((Test-Path -LiteralPath $taskLmApp) -and -not (Get-Process -Name 'LM Studio' -ErrorAction SilentlyContinue)) {
        Start-Process -FilePath $taskLmApp -WindowStyle Hidden
    }
    & $taskLms server start --port 1234 --bind 127.0.0.1
    if($LASTEXITCODE -ne 0) {throw 'Could not start the LM Studio server'}
    $taskModels=& $taskLms ps --json | ConvertFrom-Json
    if(-not ($taskModels | Where-Object identifier -eq 'gemma-4-e2b-it')) {
        & (Join-Path $taskServer '../.venv/Scripts/python.exe') (Join-Path $PSScriptRoot 'load-report-model.py')
        if($LASTEXITCODE -ne 0) {throw 'Could not load the report model'}
    }
}
$taskAdb=Join-Path $env:LOCALAPPDATA 'Android/Sdk/platform-tools/adb.exe'
if(Test-Path -LiteralPath $taskAdb) {
    $taskDevices=& $taskAdb devices
    if($taskDevices -match '\sdevice$') {
        & $taskAdb reverse tcp:8765 tcp:8765
        if($InstallPhone) {
            & $taskAdb install -r (Join-Path $taskServer '../android/app/build/outputs/apk/debug/app-debug.apk')
            if($LASTEXITCODE -ne 0) {throw 'APK installation failed'}
        }
        & $taskAdb shell am start -n vn.datn.skindiary/.MainActivity
    }
}
Write-Output 'Report services started. Use the explicit unpublished-candidate option in the phone assistant.'
