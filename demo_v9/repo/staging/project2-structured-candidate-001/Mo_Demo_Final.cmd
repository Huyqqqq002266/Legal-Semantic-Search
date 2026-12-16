@echo off
setlocal
cd /d "%~dp0..\.."
set "HF_HOME=%CD%\staging\huy-hybrid-v6-qa-001\model-cache"
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
echo Demo ung vien Project 2: http://127.0.0.1:8529/
echo Khong cai thu vien hay tai model. Neu cong ban, khong dung tien trinh khac.
"%CD%\.venv-v6-model\Scripts\python.exe" -X utf8 -B "%~dp0app.py" %*
if errorlevel 1 pause
