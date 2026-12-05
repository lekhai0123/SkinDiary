[CmdletBinding()]
param([switch]$Remove)

$ErrorActionPreference = 'Stop'
$taskName = 'DATN-Local-Backend-At-Logon'
$serverRoot = Split-Path $PSScriptRoot -Parent
$startupScript = Join-Path $PSScriptRoot 'start-project-at-logon.ps1'
$powerShellExe = Join-Path $env:WINDIR 'System32/WindowsPowerShell/v1.0/powershell.exe'
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
$expectedArgument = "*-File `"$startupScript`"*"

if ($task) {
    $ownedAction = @($task.Actions | Where-Object { $_.Execute -ieq $powerShellExe -and $_.Arguments -like $expectedArgument })
    if (!$ownedAction.Count) {
        throw "Refusing to replace task '$taskName': it exists but is not owned by this project launcher."
    }
}

if ($Remove) {
    if ($task) {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
        Write-Output "Removed per-user startup task $taskName."
    } else {
        Write-Output "Startup task $taskName was not registered."
    }
    exit 0
}

if (!(Test-Path -LiteralPath $startupScript) -or !(Test-Path -LiteralPath $powerShellExe)) {
    throw 'Startup launcher or Windows PowerShell executable is missing.'
}

$userId = "$env:USERDOMAIN\$env:USERNAME"
$action = New-ScheduledTaskAction -Execute $powerShellExe `
    -Argument "-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$startupScript`"" `
    -WorkingDirectory $serverRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $userId
$principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 3) -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Description 'Starts DATN local backend services after this Windows user signs in. LM Studio remains user-managed.' -Force | Out-Null

$registered = Get-ScheduledTask -TaskName $taskName
$registeredAction = @($registered.Actions | Where-Object { $_.Execute -ieq $powerShellExe -and $_.Arguments -like $expectedArgument })
if (!$registeredAction.Count -or $registered.Principal.LogonType -ne 'Interactive' -or $registered.Principal.RunLevel -ne 'Limited') {
    throw 'Registered task failed post-registration ownership or privilege verification.'
}
Write-Output "Registered verified per-user startup task '$taskName' for $userId (interactive, limited privileges)."
