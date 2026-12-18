@echo off
setlocal
cd /d "%~dp0"
if not defined RESUM_REPO set /p "RESUM_REPO=Path to Resum repository (without quotes): "
if not exist "%RESUM_REPO%\ner\predict.py" (
 echo Invalid repository: ner\predict.py not found.
 pause
 exit /b 1
)
if not defined RESUM_PYTHON (
 if exist "%RESUM_REPO%\.venv\Scripts\python.exe" (
  set "RESUM_PYTHON=%RESUM_REPO%\.venv\Scripts\python.exe"
 ) else (
  set /p "RESUM_PYTHON=Python exe in Resum environment (without quotes): "
 )
)
if not exist "%RESUM_PYTHON%" (
 echo Resum Python executable not found.
 pause
 exit /b 1
)
if not defined RESUM_DEVICE set "RESUM_DEVICE=cpu"
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
"%RESUM_PYTHON%" -c "import fastapi, fitz, uvicorn, ultralytics, torch, transformers, multipart"
if errorlevel 1 (
 echo Missing dependencies. Install Resum dependencies and Studio requirements in that environment.
 pause
 exit /b 1
)
echo Start local Studio with Resum checkpoints. http://127.0.0.1:8765
"%RESUM_PYTHON%" server.py
pause
