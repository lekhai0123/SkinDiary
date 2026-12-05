$ErrorActionPreference = 'Stop'
$taskPython = (& conda run -n datn python -c 'import sys; print(sys.executable)' | Select-Object -Last 1).Trim()
if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $taskPython)) { throw 'Conda datn environment not found' }
& $taskPython -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt') -c (Join-Path $PSScriptRoot 'constraints-datn-gpu.txt')
if ($LASTEXITCODE -ne 0) { throw 'Docling installation failed' }
& $taskPython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Installed package dependencies conflict' }
& $taskPython -c "import torch; assert torch.cuda.is_available(); x=torch.randn(64,64,device='cuda'); y=x@x; torch.cuda.synchronize(); assert bool(torch.isfinite(y).all()); print(torch.__version__,torch.cuda.get_device_name(0))"
if ($LASTEXITCODE -ne 0) { throw 'CUDA computation failed' }
