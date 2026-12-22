# Cài hoặc gỡ tác vụ tự canh dịch vụ cho buổi bảo vệ.
#   Cài :  powershell -ExecutionPolicy Bypass -File demo-autostart.ps1
#   Gỡ  :  powershell -ExecutionPolicy Bypass -File demo-autostart.ps1 -Remove
# Tác vụ tên DATN-Demo-KeepAlive, tự hết hạn và tự xóa sau $Until nếu quên gỡ.
param([switch]$Remove, [datetime]$Until = '2026-12-25 12:00')
$ErrorActionPreference = 'Stop'
$name = 'DATN-Demo-KeepAlive'
$existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue

if ($Remove) {
    if ($existing) { Unregister-ScheduledTask -TaskName $name -Confirm:$false; 'Đã gỡ tác vụ ' + $name }
    else { 'Chưa có tác vụ ' + $name }
    exit 0
}

$script = Join-Path $PSScriptRoot 'demo-keepalive.ps1'
$powershell = Join-Path $env:WINDIR 'System32/WindowsPowerShell/v1.0/powershell.exe'
$user = "$env:USERDOMAIN\$env:USERNAME"
$action = New-ScheduledTaskAction -Execute $powershell -WorkingDirectory (Split-Path $PSScriptRoot -Parent) `
    -Argument "-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""

$end = $Until.ToString('s')
$every5 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 2) -RepetitionDuration ($Until - (Get-Date))
$every5.EndBoundary = $end
$atLogon = New-ScheduledTaskTrigger -AtLogOn -User $user
$atLogon.Delay = 'PT30S'
$atLogon.EndBoundary = $end

$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10) `
    -DeleteExpiredTaskAfter (New-TimeSpan -Days 1)
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($every5, $atLogon) -Settings $settings `
    -Principal $principal -Description 'Tự bật lại dịch vụ demo DATN nếu bị dừng. Gỡ: demo-autostart.ps1 -Remove' -Force | Out-Null
"Đã cài tác vụ $name cho $user, hết hạn $end. Gỡ bằng: demo-autostart.ps1 -Remove"
