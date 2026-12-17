@echo off
setlocal
cd /d "%~dp0"
if defined VTLS_PYTHON (
  "%VTLS_PYTHON%" -X utf8 -B demo_v10\launch.py %*
) else if exist ".venv-v6-model\Scripts\python.exe" (
  ".venv-v6-model\Scripts\python.exe" -X utf8 -B demo_v10\launch.py %*
) else if exist ".venv-stage1\Scripts\python.exe" (
  ".venv-stage1\Scripts\python.exe" -X utf8 -B demo_v10\launch.py %*
) else if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -X utf8 -B demo_v10\launch.py %*
) else (
  py -3.11 -X utf8 -B demo_v10\launch.py %*
)
set "_VTLS_EXIT=%ERRORLEVEL%"
if not "%_VTLS_EXIT%"=="0" (
  echo.
  echo Demo v10 could not start. Read the error above.
  pause
)
exit /b %_VTLS_EXIT%
