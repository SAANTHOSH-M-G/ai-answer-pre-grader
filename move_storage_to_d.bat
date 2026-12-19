@echo off
rem ================================================================
rem  Move AI models and download caches off the C: drive
rem  - Ollama models      -> <this drive>\Ollama\models
rem  - EasyOCR models     -> <this drive>\AI-cache\EasyOCR
rem  - pip download cache -> <this drive>\AI-cache\pip
rem  Run it from the pre-grader folder on D:. Safe to run again.
rem ================================================================
setlocal EnableExtensions
cd /d "%~dp0"
set "LOG=%~dp0move_log.txt"
set "DRIVE=%~d0"
set "NEW_MODELS=%DRIVE%\Ollama\models"
set "CACHE=%DRIVE%\AI-cache"
set "OLD_MODELS=%USERPROFILE%\.ollama\models"
echo ==== Move to %DRIVE% %date% %time% ==== > "%LOG%"

if /i "%DRIVE%"=="C:" (
  call :say "Put the pre-grader folder on D: first - this script moves things to the drive it is on."
  goto :end
)

call :say "This moves the AI models from C: to %NEW_MODELS%"
call :say "and deletes the unfinished qwen3:8b download - about 5 GB of junk."
echo.
echo Close the pre-grader window if it is open, then
pause

rem ---------- 1. stop Ollama ----------
call :say "[1/5] Stopping Ollama..."
taskkill /IM "ollama app.exe" /F >> "%LOG%" 2>&1
taskkill /IM ollama.exe /F /T >> "%LOG%" 2>&1
timeout /t 3 /nobreak >nul

rem ---------- 2. copy models (skip unfinished downloads) ----------
if exist "%OLD_MODELS%\manifests" (
  call :say "[2/5] Copying models to %NEW_MODELS% - this takes a few minutes..."
  robocopy "%OLD_MODELS%" "%NEW_MODELS%" /E /XF *-partial* /R:2 /W:2 /NP /NFL /NDL >> "%LOG%" 2>&1
  if errorlevel 8 (
    call :say "ERROR: copying failed. Nothing was deleted from C:. See move_log.txt"
    goto :restart
  )
) else (
  call :say "[2/5] No models found on C: - skipping copy."
)

rem ---------- 3. point Ollama at D: and check the models load ----------
call :say "[3/5] Telling Ollama to use %NEW_MODELS%..."
setx OLLAMA_MODELS "%NEW_MODELS%" >> "%LOG%" 2>&1
set "OLLAMA_MODELS=%NEW_MODELS%"
start "Ollama" /min ollama serve
timeout /t 8 /nobreak >nul
ollama list > "%TEMP%\ollama_list.txt" 2>&1
type "%TEMP%\ollama_list.txt" >> "%LOG%"
findstr /i "qwen3.5:9b" "%TEMP%\ollama_list.txt" >nul
if errorlevel 1 (
  if exist "%OLD_MODELS%\manifests" (
    call :say "WARNING: Ollama could not see the models on %DRIVE%. Keeping the copy on C: and switching back."
    reg delete HKCU\Environment /v OLLAMA_MODELS /f >> "%LOG%" 2>&1
    goto :restart
  )
  call :say "NOTE: qwen3.5:9b is not installed yet. It will download to %DRIVE% with: ollama pull qwen3.5:9b"
) else (
  call :say "Ollama sees the models on %DRIVE%."
  if exist "%OLD_MODELS%" (
    call :say "[4/5] Removing the old copy from C: - including the 5 GB unfinished download..."
    rd /s /q "%OLD_MODELS%" >> "%LOG%" 2>&1
  )
)

rem ---------- 4. EasyOCR models and pip cache ----------
call :say "[5/5] Moving EasyOCR models and pip cache to %CACHE%..."
if exist "%USERPROFILE%\.EasyOCR" (
  robocopy "%USERPROFILE%\.EasyOCR" "%CACHE%\EasyOCR" /E /MOVE /R:2 /W:2 /NP /NFL /NDL >> "%LOG%" 2>&1
)
setx EASYOCR_MODULE_PATH "%CACHE%\EasyOCR" >> "%LOG%" 2>&1
if exist "%~dp0venv\Scripts\python.exe" "%~dp0venv\Scripts\python.exe" -m pip cache purge >> "%LOG%" 2>&1
setx PIP_CACHE_DIR "%CACHE%\pip" >> "%LOG%" 2>&1

goto :done

:restart
start "Ollama" /min ollama serve

:done
echo.
powershell -NoProfile -Command "Get-PSDrive C,D | ForEach-Object { '{0}: free {1:N1} GB' -f $_.Name, ($_.Free/1GB) }" > "%TEMP%\free.txt" 2>&1
type "%TEMP%\free.txt"
type "%TEMP%\free.txt" >> "%LOG%"
call :say "Finished. Future Ollama models, EasyOCR models and pip downloads go to %DRIVE%."
call :say "If the Ollama tray icon was running, start Ollama again from the Start menu."

:end
echo.
pause
exit /b

:say
echo %~1
echo %~1>> "%LOG%"
exit /b
