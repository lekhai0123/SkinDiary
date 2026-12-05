$ErrorActionPreference = 'Stop'
$taskEnv = Join-Path $PSScriptRoot '.env'
if (-not (Test-Path (Join-Path $taskEnv 'python.exe'))) {
    conda create --prefix $taskEnv --override-channels -c conda-forge python=3.11 tesseract=5.5 -y
    if ($LASTEXITCODE -ne 0) { throw 'Conda environment creation failed' }
}
$taskPython = Join-Path $taskEnv 'python.exe'
& $taskPython -m ensurepip
if ($LASTEXITCODE -ne 0) { throw 'Pip bootstrap failed' }
& $taskPython -m pip install --upgrade 'pip>=26.2,<27' 'setuptools>=83,<84'
if ($LASTEXITCODE -ne 0) { throw 'Python packaging tools update failed' }
& $taskPython -m pip install torch==2.14.1 torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw 'CPU torch install failed' }
& $taskPython -m pip install -r (Join-Path $PSScriptRoot 'requirements-lock.txt') --extra-index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw 'Docling install failed' }
$taskManifest = Get-Content (Join-Path $PSScriptRoot 'tessdata/manifest.json') -Raw | ConvertFrom-Json
foreach ($taskFile in $taskManifest.files) {
    $taskTarget = Join-Path $PSScriptRoot ('tessdata/' + $taskFile.name)
    if (-not (Test-Path $taskTarget)) {
        Invoke-WebRequest "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/$($taskManifest.revision)/$($taskFile.name)" -OutFile $taskTarget
    }
    if ((Get-FileHash $taskTarget -Algorithm SHA256).Hash.ToLower() -ne $taskFile.sha256) { throw 'Language model hash mismatch' }
}
