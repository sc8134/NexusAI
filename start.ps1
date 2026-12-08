# NexusAI Dev Startup Script
# Run this from the nexus-ai folder: .\start.ps1

$root = $PSScriptRoot

Write-Host "Starting NexusAI backend..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\backend'; .venv\Scripts\uvicorn main:app --port 8000 --reload"

Start-Sleep -Seconds 3

Write-Host "Starting NexusAI frontend..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\frontend'; npm run dev"

Write-Host ""
Write-Host "Both servers starting in separate windows." -ForegroundColor Green
Write-Host "Backend: http://localhost:8000" -ForegroundColor Yellow
Write-Host "Frontend: http://localhost:5173" -ForegroundColor Yellow
