# FinCycle launcher: creates .venv on first run, installs requirements, starts the app, opens the browser.
# Usage (from this folder):  powershell -ExecutionPolicy Bypass -File .\run.ps1   [-Port 8000]
param([int]$Port = 8000)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Creating virtual environment (first run only)..."

    $created = $false

    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($version in @("3.13", "3.12", "3.11", "3.10", "3")) {
            & py "-$version" -m venv --copies ".venv"
            if ($LASTEXITCODE -eq 0 -and (Test-Path $venvPython)) {
                $created = $true
                break
            }
            Remove-Item -Recurse -Force ".venv" -ErrorAction SilentlyContinue
        }
    }

    if (-not $created) {
        $python = Get-Command python -ErrorAction SilentlyContinue
        if (-not $python) {
            throw "Python was not found. Install Python 3.10 or newer from https://www.python.org/downloads/windows/ and enable 'Add Python to PATH'."
        }
        & $python.Source -m venv --copies ".venv"
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPython)) {
            throw "Could not create a virtual environment. Reinstall Python and include the 'pip' and 'venv' components."
        }
    }
}

Write-Host "Updating pip and application dependencies..."
& $venvPython -m pip install --disable-pip-version-check --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Could not update pip." }
& $venvPython -m pip install --upgrade -r (Join-Path $PSScriptRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Could not install requirements.txt." }

if (-not (Test-Path ".env")) {
    if (Test-Path ".env.example") {
        Copy-Item ".env.example" ".env"
        Write-Host "Created .env from .env.example. Leave LLM_API_KEY blank for evidence-only mode."
    }
}

Write-Host "FinCycle: http://127.0.0.1:$Port  (Ctrl+C to stop)"
Start-Job -ScriptBlock {
    param($p)
    Start-Sleep -Seconds 3
    Start-Process "http://127.0.0.1:$p"
} -ArgumentList $Port | Out-Null

& $venvPython -m uvicorn app.main:app --host 127.0.0.1 --port $Port
