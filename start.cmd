@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
if not exist frontend\dist\index.html (
  echo Build the frontend first: cd frontend then npm.cmd ci and npm.cmd run build
  exit /b 1
)
echo Student Voice Defense: http://127.0.0.1:8010
echo Starting the local PostgreSQL and app containers. Press Ctrl+C to stop.
docker compose up --build
if errorlevel 1 exit /b 1
