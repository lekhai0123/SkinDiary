param(
    [Parameter(Mandatory=$true)][string]$Pdf,
    [Parameter(Mandatory=$true)][string]$Output,
    [ValidateSet('auto','off','force')][string]$Mode = 'auto',
    [string]$Metadata,
    [string]$CondaEnv,
    [ValidateSet('cpu','cuda','auto')][string]$Device = 'auto'
)
$ErrorActionPreference = 'Stop'
$taskPython = Join-Path $PSScriptRoot '.env/python.exe'
if ($CondaEnv) {
    $taskPython = (& conda run -n $CondaEnv python -c 'import sys; print(sys.executable)' | Select-Object -Last 1).Trim()
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $taskPython)) { throw 'Conda environment not found' }
}
$env:DOCLING_DEVICE = $Device
$taskArgs = @((Join-Path $PSScriptRoot 'parse_pdf.py'), $Pdf, '--output', $Output, '--mode', $Mode)
if ($Metadata) { $taskArgs += @('--metadata', $Metadata) }
& $taskPython @taskArgs
if ($LASTEXITCODE -ne 0) { throw 'PDF parsing failed; draft was not published.' }
