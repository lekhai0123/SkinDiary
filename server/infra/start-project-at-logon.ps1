$ErrorActionPreference = 'Stop'
Start-Sleep -Seconds 30
try {
    & (Join-Path $PSScriptRoot 'start-project.ps1')
} catch {
    exit 1
}
exit 0
