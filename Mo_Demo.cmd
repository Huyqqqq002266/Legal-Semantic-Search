@echo off
setlocal
cd /d "%~dp0" || exit /b 1
for %%E in (.venv-v10 .venv-v6-model .venv-stage1 .venv) do if not defined VTLS_PYTHON if exist "%%E\Scripts\python.exe" set "VTLS_PYTHON=%CD%\%%E\Scripts\python.exe"
if not defined VTLS_PYTHON goto :missing
if not exist "%VTLS_PYTHON%" goto :missing
"%VTLS_PYTHON%" -X utf8 -B "%~dp0demo_v10\launch.py" %*
set "code=%ERRORLEVEL%"
if "%code%"=="0" exit /b 0
echo Demo startup failed. See docs\RUNNING_DEMO.md
goto :wait
:missing
set "code=1"
echo Missing Python 3.11 x64. Set VTLS_PYTHON or create .venv-v10. See docs\RUNNING_DEMO.md
:wait
if not defined VTLS_NO_PAUSE echo Press a key to close.
if not defined VTLS_NO_PAUSE pause >nul
exit /b %code%
