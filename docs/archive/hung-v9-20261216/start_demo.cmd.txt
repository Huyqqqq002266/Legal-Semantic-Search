@echo off
setlocal
cd /d "%~dp0"

if not defined VTLS_PYTHON (
  if exist ".venv-v9\Scripts\python.exe" (
    set "VTLS_PYTHON=%CD%\.venv-v9\Scripts\python.exe"
  ) else (
    echo [LOI] Khong tim thay .venv-v9\Scripts\python.exe. Hay xem RUN.md de tao moi truong.
    exit /b 1
  )
)

set "MODEL_STORE=G:\AI_Cache\v9-models"
if not exist "%MODEL_STORE%" set "MODEL_STORE=%CD%\.model-cache-v9"

if not defined VTLS_RERANKER_SNAPSHOT (
  set "VTLS_RERANKER_SNAPSHOT=%MODEL_STORE%\reranker\953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
)

if not exist ".runtime\v9\hf-home" mkdir ".runtime\v9\hf-home"
set "HF_HOME=%CD%\.runtime\v9\hf-home"
set "HF_HUB_CACHE=%MODEL_STORE%\hub"
set "HF_TOKEN_PATH=%HF_HOME%\no_token_used"
set "HF_HUB_DISABLE_IMPLICIT_TOKEN=1"

echo Khoi dong Legal Semantic Search (Demo v9) tai http://127.0.0.1:8530/ ...
echo Cho den khi ca 4 che do bao "San sang" tren giao dien web.
"%VTLS_PYTHON%" -X utf8 -B demo_v9\launch.py --port 8530 --hf-home "%HF_HOME%" --reranker-snapshot "%VTLS_RERANKER_SNAPSHOT%" %*
