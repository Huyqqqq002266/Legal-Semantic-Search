@echo off
setlocal
set "PORT=8530"
if not "%~1"=="" set "PORT=%~1"

echo Dang tim tien trinh demo tren cong %PORT%...
set "FOUND=0"
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":%PORT%" ^| findstr "LISTENING"') do (
  if not "%%a"=="0" (
    set "FOUND=1"
    echo Dang dung PID %%a...
    taskkill /F /T /PID %%a >nul 2>&1
    if errorlevel 1 (
      echo [CANH BAO] Khong the dung PID %%a.
    ) else (
      echo [OK] Da dung thanh cong PID %%a tren cong %PORT%.
    )
  )
)

if "%FOUND%"=="0" (
  echo Khong co tien trinh nao dang chay tren cong %PORT%.
)
