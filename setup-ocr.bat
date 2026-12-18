@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-ocr.ps1"
if errorlevel 1 echo OCR setup failed. Read the error above.
pause
