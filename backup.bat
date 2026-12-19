@echo off
rem Saves a copy of all exams, marks and scans into the "backups" folder.
cd /d "%~dp0"
"%~dp0venv\Scripts\python.exe" backend\manage.py backup
pause
