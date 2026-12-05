$ErrorActionPreference = 'Stop'
$taskEnvPath = Join-Path (Split-Path $PSScriptRoot -Parent) '.env'
$taskLine = Get-Content -LiteralPath $taskEnvPath -Encoding UTF8 | Where-Object { $_ -match '^DATABASE_URL=' } | Select-Object -First 1
if (-not $taskLine) { throw 'DATABASE_URL was not found in server/.env.' }
$taskUri = [uri]($taskLine.Substring('DATABASE_URL='.Length).Trim().Trim('"').Trim("'"))
if ($taskUri.Host -notin @('127.0.0.1','localhost')) { throw 'Expected the local project database.' }
$taskUserParts = $taskUri.UserInfo.Split(':',2)
if ($taskUserParts.Count -ne 2) { throw 'No database password in DATABASE_URL.' }
$taskPassword = [uri]::UnescapeDataString($taskUserParts[1])
Set-Clipboard -Value $taskPassword
Write-Host 'PostgreSQL password copied. Paste it into pgAdmin using Ctrl+V.'
Write-Host ('Host: {0} | Port: {1} | User: {2} | Database: {3}' -f $taskUri.Host,$taskUri.Port,[uri]::UnescapeDataString($taskUserParts[0]),$taskUri.AbsolutePath.TrimStart('/'))
Write-Host 'The password was not printed or changed.'
Remove-Variable taskPassword
