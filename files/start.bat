@echo off
title Regain Clarity — Production Backend + Frontend
color 0A

echo.
echo  ================================================================
echo    REGAIN CLARITY — Free-Tier Optimised + Cached Gemini Stack
echo    Backend:  http://localhost:8000
echo    Frontend: http://localhost:3000
echo    API Docs: http://localhost:8000/docs
echo  ================================================================
echo.

cd /d "%~dp0"

echo [1/4] Verifying .env and Python environment...
if not exist ".env" (
    echo   Creating .env from .env.example...
    copy ".env.example" ".env" >nul
)

set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
)
echo   Using Python: %PY_EXE%

echo [2/4] Starting FastAPI backend (port 8000)...
start "Clarity-Backend" cmd /k "cd /d "%~dp0" && "%PY_EXE%" -m uvicorn main:app --reload --host 0.0.0.0 --port 8000 --log-level info"

timeout /t 6 /nobreak >nul

echo [3/4] Starting frontend HTTP server (port 3000)...
start "Clarity-Frontend" cmd /k "cd /d "%~dp0frontend" && "%PY_EXE%" -m http.server 3000"

timeout /t 2 /nobreak >nul

echo [4/4] Opening browser...
start http://localhost:3000
start http://localhost:8000/docs

echo.
echo  ================================================================
echo    SERVICES RUNNING
echo    Frontend :  http://localhost:3000
echo    Backend  :  http://localhost:8000
echo    Swagger  :  http://localhost:8000/docs
echo    Health   :  http://localhost:8000/api/health
echo  ================================================================
echo.
echo  Gemini: Primary=gemini-2.5-flash  Fallback=gemini-2.5-flash-lite
echo  Caching: L1=LRU-256  L2=SQLite(db/gemini_cache.sqlite3)
echo.
echo  Close this window to keep servers running.
echo  Close the Backend / Frontend windows to stop them.
echo.
pause
