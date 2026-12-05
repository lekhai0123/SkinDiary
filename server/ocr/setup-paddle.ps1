$ErrorActionPreference = 'Stop'
$taskPython = Join-Path $PSScriptRoot '.env/python.exe'
$taskPaddleEnv = Join-Path $PSScriptRoot '.paddle-env'
if (-not (Test-Path (Join-Path $taskPaddleEnv 'Scripts/python.exe'))) {
    & $taskPython -m venv $taskPaddleEnv
    if ($LASTEXITCODE -ne 0) { throw 'Paddle environment creation failed' }
}
& (Join-Path $taskPaddleEnv 'Scripts/python.exe') -m pip install -r (Join-Path $PSScriptRoot 'requirements-paddle-lock.txt')
if ($LASTEXITCODE -ne 0) { throw 'Paddle install failed' }
