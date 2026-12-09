# MOVA - Windows setup: creates .venv and installs pinned dependencies.
# Usage (from the project root):  .\scripts\setup_windows.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

Write-Host "MOVA setup - project root: $root"

# 1. Python 3.11
$py = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    try { & py -3.11 --version *> $null; if ($LASTEXITCODE -eq 0) { $py = @('py', '-3.11') } } catch {}
}
if (-not $py -and (Get-Command python -ErrorAction SilentlyContinue)) {
    $ver = (& python -c "import sys; print('%d.%d' % sys.version_info[:2])")
    if ($ver -in @('3.11', '3.12')) { $py = @('python') }
}
if (-not $py) {
    Write-Error "Python 3.11 was not found. Install it from https://www.python.org/downloads/ and re-run this script."
}

# 2. Virtual environment
$venvPython = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "Creating virtual environment (.venv) ..."
    & $py[0] $py[1..($py.Length - 1)] -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Error "Failed to create .venv." }
}

# 3. Dependencies
Write-Host "Installing dependencies from requirements.txt ..."
& $venvPython -m pip install --upgrade pip --quiet
& $venvPython -m pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) { Write-Error "Dependency installation failed. See the pip output above." }

# 4. Ollama + model check (non-fatal: setup can finish before Ollama is started)
Write-Host "Checking Ollama and the qwen3:4b-instruct model ..."
& $venvPython scripts\check_environment.py
if ($LASTEXITCODE -ne 0) {
    Write-Warning "Environment check reported problems (see above). Fix them before running .\run_mova.bat."
} else {
    Write-Host "Setup complete. Start MOVA with: .\run_mova.bat"
}
