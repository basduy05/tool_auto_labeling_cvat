param([string]$RuntimeZip = '')
$ErrorActionPreference = 'Stop'
$taskRepo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Set-Location -LiteralPath $taskRepo
$taskPython = Join-Path $taskRepo '.venv-ace/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) {
    $taskLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($taskLauncher) {
        & py -3.12 -m venv .venv-ace
        if ($LASTEXITCODE -ne 0) { & py -3.13 -m venv .venv-ace }
    } else {
        & python -m venv .venv-ace
    }
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 or 3.13 and try again.' }
}
& $taskPython -c "import sys; assert sys.version_info[:2] in ((3,12),(3,13)), 'Use Python 3.12 or 3.13'"
if ($LASTEXITCODE -ne 0) { throw 'Existing .venv-ace needs Python 3.12 or 3.13; preserve it and create a compatible environment.' }
& $taskPython -m pip install torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw 'CPU PyTorch installation failed. Fix the pip error above and rerun.' }
& $taskPython -m pip install -r requirements/ace-web.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Fix the pip error above and rerun.' }
if ($RuntimeZip) { & $taskPython tools/ace_web_runtime.py --archive $RuntimeZip }
else { & $taskPython tools/ace_web_runtime.py }
if ($LASTEXITCODE -ne 0) { throw 'Runtime installation failed. See the instructions above.' }
Write-Host 'Ready. Start the web with:'
Write-Host '.\.venv-ace\Scripts\python.exe tools/start_ace_web.py'
Write-Host 'Open http://127.0.0.1:5001/m31/ace/app'
