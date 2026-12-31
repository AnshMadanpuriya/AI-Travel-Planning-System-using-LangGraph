@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  echo [VoyageGraph] Install uv: winget install --id astral-sh.uv -e
  exit /b 1
)
if not exist ".env" (
  copy /Y ".env.example" ".env" >nul
  echo [VoyageGraph] Created .env. Add provider keys when available.
)
echo [VoyageGraph] Synchronizing locked dependencies...
uv sync --locked
if errorlevel 1 exit /b 1
echo [VoyageGraph] Starting at http://localhost:8000
uv run --locked python frontend.py
