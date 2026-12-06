@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
if not exist frontend\dist\index.html (
  echo Build the frontend first: cd frontend then npm.cmd ci and npm.cmd run build
  exit /b 1
)
.venv\Scripts\python.exe -m alembic upgrade head
if errorlevel 1 exit /b 1
echo Student Voice Defense: http://127.0.0.1:8010
.venv\Scripts\python.exe -m uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 8010
