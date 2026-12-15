FROM python:3.11.9-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
COPY requirements-bm25.txt requirements-model.txt constraints-bm25.txt constraints-model.txt /tmp/
RUN python -m pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r /tmp/requirements-model.txt \
    && python -m pip check \
    && python -c 'import torch; print(torch.__version__)'
COPY api.py backend.py pins.json query.py vector_store.py /app/v6_demo/
COPY web /app/v6_demo/web
USER 65534:65534
CMD ["python", "-B", "-X", "utf8", "-m", "uvicorn", "v6_demo.api:app", "--host", "0.0.0.0", "--port", "8502"]
