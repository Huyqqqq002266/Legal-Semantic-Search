@echo off
setlocal
cd /d "%~dp0"
if not defined VTLS_PYTHON if exist ".venv-v10\Scripts\python.exe" set "VTLS_PYTHON=%CD%\.venv-v10\Scripts\python.exe"
call "%~dp0Mo_Demo_V10.cmd" %*
exit /b %ERRORLEVEL%
