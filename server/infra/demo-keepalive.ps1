# Giữ dịch vụ demo luôn chạy: kiểm tra nhanh, thiếu dịch vụ nào thì bật lại dịch vụ đó.
# Chạy bởi tác vụ DATN-Demo-KeepAlive (xem demo-autostart.ps1). Không dừng hay xóa gì.
$ErrorActionPreference = 'Continue'
$runtime = Join-Path $PSScriptRoot 'runtime'
$log = Join-Path $runtime 'demo-keepalive.log'

function Write-Log($message) {
    $line = '{0:yyyy-MM-dd HH:mm:ss} {1}' -f (Get-Date), $message
    Add-Content -LiteralPath $log -Value $line -Encoding utf8
    # Giữ log gọn: tối đa khoảng 400 dòng.
    $lines = Get-Content -LiteralPath $log -ErrorAction SilentlyContinue
    if ($lines.Count -gt 400) { $lines | Select-Object -Last 300 | Set-Content -LiteralPath $log -Encoding utf8 }
}

function Test-Port($port) {
    [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

$ports = @{ postgres = 54329; qdrant = 6333; embedding = 8766; backend = 8765; admin = 8767; reranker = 8768; lmstudio = 1234 }
$missing = @($ports.GetEnumerator() | Where-Object { -not (Test-Port $_.Value) } | ForEach-Object { $_.Key })
$worker = [bool](Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'admin_worker\.py' })
if (-not $worker) { $missing += 'admin_worker' }

if (-not $missing) { exit 0 }   # mọi thứ đang chạy, không làm gì

Write-Log ('Thiếu: ' + ($missing -join ', ') + ' -> bật lại')

if ($missing | Where-Object { $_ -ne 'lmstudio' }) {
    try { & (Join-Path $PSScriptRoot 'start-project.ps1') | Out-Null; Write-Log 'start-project.ps1 xong' }
    catch { Write-Log ('start-project.ps1 lỗi: ' + $_.Exception.Message) }
}

if (-not (Test-Port 1234)) {
    try {
        $lms = Join-Path $env:USERPROFILE '.lmstudio/bin/lms.exe'
        $app = Join-Path $env:LOCALAPPDATA 'Programs/LM Studio/LM Studio.exe'
        Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
        if ((Test-Path $app) -and -not (Get-Process -Name 'LM Studio' -ErrorAction SilentlyContinue)) {
            Start-Process -FilePath $app -WindowStyle Hidden
            Start-Sleep -Seconds 20
        }
        & $lms server start --port 1234 --bind 127.0.0.1 | Out-Null
        $models = & $lms ps --json | ConvertFrom-Json
        if (-not ($models | Where-Object identifier -eq 'gemma-4-e2b-it')) {
            & (Join-Path $PSScriptRoot '../../.venv/Scripts/python.exe') (Join-Path $PSScriptRoot 'load-report-model.py') | Out-Null
        }
        Write-Log 'LM Studio đã bật lại'
    } catch { Write-Log ('LM Studio lỗi: ' + $_.Exception.Message) }
}
exit 0
