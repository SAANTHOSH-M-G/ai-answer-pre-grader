@echo off
cd /d "%~dp0"
"%~dp0venv\Scripts\python.exe" -m pytest -q -p no:cacheprovider
pause
