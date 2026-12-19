@echo off
rem ================================================================
rem  AI Answer Pre-Grader - one-time setup (run again after updates)
rem ================================================================
setlocal
cd /d "%~dp0"
set "ROOT=%~dp0"
set "LOG=%ROOT%setup_log.txt"
set "VPY=%ROOT%venv\Scripts\python.exe"
rem Keep pip's temporary files on this drive, not on C:
set "TMP=%ROOT%.tmp"
set "TEMP=%ROOT%.tmp"
if not exist "%TMP%" mkdir "%TMP%"
echo ==== Setup %date% %time% ==== > "%LOG%"

set "PY="
where python >nul 2>&1 && set "PY=python"
if not defined PY ( where py >nul 2>&1 && set "PY=py -3" )
if not defined PY (
  call :say "ERROR: Python 3.10 or newer is not installed. Install it from python.org and tick 'Add python.exe to PATH'."
  goto :end
)

if not exist "%VPY%" (
  call :say "[1/4] Creating the Python environment..."
  %PY% -m venv venv >> "%LOG%" 2>&1
)
if not exist "%VPY%" (
  call :say "ERROR: could not create the Python environment. See setup_log.txt"
  goto :end
)

call :say "[2/4] Installing PyTorch, CPU build - needed only for the EasyOCR fallback..."
"%VPY%" -m pip install --upgrade pip --no-cache-dir -q >> "%LOG%" 2>&1
"%VPY%" -m pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu >> "%LOG%" 2>&1

call :say "[3/4] Installing the app's packages..."
"%VPY%" -m pip install --no-cache-dir -r requirements-dev.txt >> "%LOG%" 2>&1
if errorlevel 1 (
  call :say "ERROR: installing packages failed - check your internet connection and run setup.bat again. Details in setup_log.txt"
  goto :end
)

call :say "[4/4] Running the self-tests..."
"%VPY%" -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
if errorlevel 1 (
  call :say "WARNING: some self-tests failed. Details in setup_log.txt"
) else (
  call :say "All self-tests passed."
)

where ollama >nul 2>&1
if errorlevel 1 (
  call :say "NOTE: Ollama is not installed. Install it from https://ollama.com and then run: ollama pull qwen3.5:9b"
) else (
  ollama list 2>nul | findstr /i "qwen3.5:9b" >nul
  if errorlevel 1 call :say "NOTE: the AI model is missing. Open a terminal and run: ollama pull qwen3.5:9b  - about 6.6 GB"
)

call :say "Setup finished. Double-click start.bat to open the app."

:end
echo.
pause
exit /b

:say
echo %~1
echo %~1>> "%LOG%"
exit /b
