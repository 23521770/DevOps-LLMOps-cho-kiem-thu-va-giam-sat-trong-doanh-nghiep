FROM python:3.11-slim@sha256:b7a9e5f6a93d6d4a31f129bbd4bdee69efccb6ded0fb230d78aafaf37af98377

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false \
    OMP_NUM_THREADS=2 \
    MKL_NUM_THREADS=2

WORKDIR /app

# Image CPU dùng chung laptop/EC2; không kéo CUDA runtime vào image.
COPY rag_prototype/requirements.cpu.lock /tmp/requirements.txt
RUN pip install --no-cache-dir torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r /tmp/requirements.txt

COPY rag_prototype/ /app/rag_prototype/
COPY datasets_raw/bidding_knowledge_corpus.jsonl /app/datasets_raw/bidding_knowledge_corpus.jsonl

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "rag_prototype.service:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
