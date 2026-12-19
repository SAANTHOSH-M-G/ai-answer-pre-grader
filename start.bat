@echo off
rem ================================================================
rem  AI Answer Pre-Grader - start the app
rem  Keep this window open while teachers are using it.
rem ================================================================
setlocal
cd /d "%~dp0"
title AI Answer Pre-Grader (keep this window open)
set "VPY=%~dp0venv\Scripts\python.exe"

if not exist "%VPY%" (
  echo The app is not installed yet. Double-click setup.bat first.
  pause
  exit /b
)

set "PORT=5000"
if exist ".env" for /f "tokens=1,2 delims==" %%a in ('findstr /b /i "PORT=" ".env"') do set "PORT=%%b"

netstat -ano | findstr /r /c:":%PORT% .*LISTENING" >nul
if not errorlevel 1 (
  echo Port %PORT% is already in use - the pre-grader may already be running.
  echo Close any older "Pre-Grader Backend" / "Pre-Grader Frontend" windows, then press a key.
  pause
)

curl -s -m 3 http://localhost:11434/api/tags >nul 2>&1
if errorlevel 1 (
  where ollama >nul 2>&1
  if not errorlevel 1 (
    echo Starting Ollama...
    start "Ollama" /min ollama serve
    timeout /t 6 /nobreak >nul
  ) else (
    echo WARNING: Ollama is not installed - answer sheets will wait in the queue until it is.
  )
)

start "" cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:%PORT%"
"%VPY%" backend\server.py
echo.
echo The pre-grader has stopped.
pause
