@echo off
title SceneHunter AI Launcher
cd /d "%~dp0"

echo Starting SceneHunter AI Backend (http://127.0.0.1:8000)...
start "SceneHunter Backend (8000)" cmd /k "cd /d "%~dp0" && python -m uvicorn src.web.app:app --host 127.0.0.1 --port 8000"

if not exist "frontend\.next\BUILD_ID" (
    echo Building frontend first...
    pushd frontend
    call npm.cmd run build
    popd
)

echo Starting SceneHunter AI Frontend (http://localhost:3000)...
start "SceneHunter Frontend (3000)" cmd /k "cd /d "%~dp0frontend" && npm.cmd run start -- -p 3000"

echo Both servers launched!
echo   Backend : http://127.0.0.1:8000
echo   Frontend: http://localhost:3000
