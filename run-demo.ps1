[CmdletBinding()]
param(
    [switch]$SkipBuild,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$appRoot = $PSScriptRoot
$serverRoot = Join-Path $appRoot 'server'
$androidRoot = Join-Path $appRoot 'android'
$serverInfra = Join-Path $serverRoot 'infra'
$startProject = Join-Path $serverInfra 'start-project.ps1'
$apk = Join-Path $androidRoot 'app/build/outputs/apk/debug/app-debug.apk'
$sdkRoot = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $env:LOCALAPPDATA 'Android/Sdk' }
$adb = Join-Path $sdkRoot 'platform-tools/adb.exe'
$emulator = Join-Path $sdkRoot 'emulator/emulator.exe'
$lms = Join-Path $env:USERPROFILE '.lmstudio/bin/lms.exe'
$lmStudio = Join-Path $env:LOCALAPPDATA 'Programs/LM Studio/LM Studio.exe'
$avdName = 'DATN_API36_Test'
$modelId = 'gemma-4-e2b-it'

function Write-Step([string]$Message) {
    Write-Host "`n==> $Message" -ForegroundColor Cyan
}

function Test-TcpPort([int]$Port, [int]$TimeoutMilliseconds = 700) {
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        $pending = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
        if (-not $pending.AsyncWaitHandle.WaitOne($TimeoutMilliseconds, $false)) { return $false }
        $client.EndConnect($pending)
        return $true
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Wait-TcpPort([int]$Port, [int]$TimeoutSeconds, [string]$ServiceName) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-TcpPort $Port) { return }
        Start-Sleep -Seconds 1
    }
    throw "$ServiceName did not open localhost port $Port within $TimeoutSeconds seconds."
}

function Get-ReadyAdbDevice {
    $lines = @(& $adb devices)
    foreach ($line in $lines | Select-Object -Skip 1) {
        if ($line -match '^([^\s]+)\s+device(?:\s|$)') {
            return $Matches[1]
        }
    }
    return $null
}

function Wait-AdbDevice([int]$TimeoutSeconds) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $serial = Get-ReadyAdbDevice
        if ($serial) { return $serial }
        Start-Sleep -Seconds 2
    }
    throw 'No authorized Android device became available. Unlock the phone and accept its USB debugging prompt.'
}

try {
    Write-Host 'DATN demo launcher' -ForegroundColor Green
    if (-not (Test-Path -LiteralPath $startProject)) { throw "Backend launcher not found: $startProject" }
    if (-not (Test-Path -LiteralPath $adb)) { throw "ADB not found: $adb. Install Android platform-tools or set ANDROID_HOME." }
    if (-not (Test-Path -LiteralPath $lms)) { throw "LM Studio CLI not found: $lms. Install LM Studio and download $modelId first." }

    if (-not $SkipBuild) {
        Write-Step 'Build the Android demo APK'
        $javaHome = if ($env:JAVA_HOME -and (Test-Path (Join-Path $env:JAVA_HOME 'bin/java.exe'))) { $env:JAVA_HOME } else { 'C:\Program Files\Android\Android Studio\jbr' }
        if (-not (Test-Path (Join-Path $javaHome 'bin/java.exe'))) { throw "Android Studio JBR not found: $javaHome. Set JAVA_HOME to the installed JBR." }
        $env:JAVA_HOME = $javaHome
        $env:ANDROID_HOME = $sdkRoot
        Push-Location $androidRoot
        try {
            & (Join-Path $androidRoot 'gradlew.bat') --no-daemon :app:assembleDebug
            if ($LASTEXITCODE -ne 0) { throw 'Android debug build failed.' }
        } finally {
            Pop-Location
        }
    }
    if (-not (Test-Path -LiteralPath $apk)) { throw "Demo APK not found: $apk" }

    Write-Step 'Start LM Studio and load the configured local model'
    Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
    if ((Test-Path -LiteralPath $lmStudio) -and -not (Get-Process -Name 'LM Studio' -ErrorAction SilentlyContinue)) {
        Start-Process -FilePath $lmStudio
    }
    if (-not (Test-TcpPort 1234)) {
        & $lms server start --port 1234 --bind 127.0.0.1
        if ($LASTEXITCODE -ne 0 -and -not (Test-TcpPort 1234)) { throw 'LM Studio local server failed to start.' }
    }
    Wait-TcpPort 1234 45 'LM Studio local server'
    $loadedModels = @((& $lms ps --json | Out-String).Trim() | ConvertFrom-Json)
    if (-not ($loadedModels | Where-Object { $_.identifier -eq $modelId })) {
        & $lms load $modelId --gpu max --context-length 4096 --parallel 1
        if ($LASTEXITCODE -ne 0) { throw "LM Studio could not load $modelId. Check available VRAM and LM Studio model files." }
    } else {
        Write-Host "$modelId is already loaded."
    }

    Write-Step 'Start PostgreSQL, Qdrant, embedding, backend, admin, worker, and reranker'
    & $startProject

    Write-Step 'Verify the backend and active knowledge base'
    $health = $null
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline) {
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8765/api/health' -TimeoutSec 10
            if ($health.chat_ready -eq $true) { break }
        } catch { }
        Start-Sleep -Seconds 3
    }
    if (-not $health) { throw 'Backend API did not return /api/health. See server/infra/runtime/backend.err.log.' }
    if ($health.chat_ready -ne $true) {
        $blockers = @($health.not_ready_reasons) -join ', '
        throw "API is running but chat is not ready: $blockers. Check active KB, model authentication, and server status."
    }
    $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8767/health' -TimeoutSec 10
    $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8766/health' -TimeoutSec 10
    $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8768/health' -TimeoutSec 10
    Write-Host "API ready; active KB has $($health.kb_chunks) chunks; model $($health.model)." -ForegroundColor Green

    Write-Step 'Connect Android over USB or start the project AVD'
    $serial = Get-ReadyAdbDevice
    if (-not $serial) {
        if (-not (Test-Path -LiteralPath $emulator)) { throw "No authorized phone and Android emulator not found: $emulator" }
        $avds = @(& $emulator -list-avds)
        if ($avds -notcontains $avdName) { throw "No authorized phone and AVD '$avdName' is unavailable. Connect an Android phone with USB debugging enabled." }
        Write-Host "No authorized phone found. Starting AVD '$avdName'. Keep its window open." -ForegroundColor Yellow
        Start-Process -FilePath $emulator -ArgumentList @('-avd', $avdName)
        $serial = Wait-AdbDevice 240
        $bootDeadline = (Get-Date).AddMinutes(3)
        do {
            $bootState = (& $adb -s $serial shell getprop sys.boot_completed 2>$null | Out-String).Trim()
            if ($bootState -eq '1') { break }
            Start-Sleep -Seconds 3
        } while ((Get-Date) -lt $bootDeadline)
        if ($bootState -ne '1') { throw "Android device $serial did not finish booting." }
    }
    Write-Host "Using Android device $serial."
    & $adb -s $serial reverse tcp:8765 tcp:8765
    if ($LASTEXITCODE -ne 0) { throw 'ADB reverse for backend port 8765 failed.' }
    & $adb -s $serial install -r $apk
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the DATN demo APK.' }
    & $adb -s $serial shell am start -n 'vn.datn.skindiary/.MainActivity'
    if ($LASTEXITCODE -ne 0) { throw 'Could not launch the DATN Android app.' }

    if (-not $NoBrowser) {
        Start-Process 'http://127.0.0.1:8767'
    }

    Write-Host ''
    Write-Host 'DATN demo is running.' -ForegroundColor Green
    Write-Host 'Android app: open on the connected phone/AVD.'
    Write-Host 'Document admin: http://127.0.0.1:8767'
    Write-Host 'API health: http://127.0.0.1:8765/api/health'
    Write-Host 'Admin login bootstrap: server/infra/runtime/admin-access.txt (keep private).'
    Write-Host 'Use synthetic/test data only. The launcher leaves services running when you close this window.'
    exit 0
} catch {
    Write-Host "`nLAUNCH FAILED: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'No process was force-killed. Inspect server/infra/status-project.ps1 and the ignored logs in server/infra/runtime.' -ForegroundColor Yellow
    exit 1
}
