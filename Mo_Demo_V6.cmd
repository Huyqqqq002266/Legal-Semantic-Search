@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv-v6-model\Scripts\python.exe"
if not exist "%PY%" set "PY=%~dp0staging\huy-hybrid-v6-qa-001\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Missing project Python 3.11 venv. See v6_demo\README.md.
  pause
  exit /b 2
)
set "VTLS_VECTOR_BACKEND=local"
"%PY%" -X utf8 -B -m v6_demo.launch --profile full --open-browser --port 8501 %*
set "EXITCODE=%ERRORLEVEL%"
if not "%EXITCODE%"=="0" pause
exit /b %EXITCODE%
