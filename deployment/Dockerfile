# Image RAG API dùng chung cho dev/staging/production: build một lần, khác biệt giữa
# các môi trường chỉ nằm ở biến môi trường (mock hay BKAI thật, LLM provider, Qdrant).
# Build từ gốc repo:  docker build -f deployment/Dockerfile -t rag-api:local .
# Base image ghim digest để build tái lập; Dependabot đề xuất cập nhật qua PR.
FROM python:3.11-slim@sha256:b7a9e5f6a93d6d4a31f129bbd4bdee69efccb6ded0fb230d78aafaf37af98377

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PYTHONPATH=/app

WORKDIR /app

COPY llmops-model-eval-db-design/rag_prototype/requirements_runtime.txt /tmp/requirements_runtime.txt
# Torch bản CPU (~200 MB) thay cho bản CUDA mặc định trên PyPI (~2,5 GB): BKAI chạy CPU theo baseline.
# Version lấy từ chính pin trong requirements_runtime.txt, nên lệnh thứ hai thấy torch đã thỏa và không tải bản CUDA.
RUN python -m pip install --index-url https://download.pytorch.org/whl/cpu "$(grep '^torch==' /tmp/requirements_runtime.txt)" \
    && python -m pip install -r /tmp/requirements_runtime.txt \
    && rm /tmp/requirements_runtime.txt

# Chạy bằng user không phải root; chỉ thư mục cache được ghi (Kubernetes mount emptyDir/PVC vào đây).
RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /var/cache/rag \
    && chown app:app /var/cache/rag

COPY llmops-model-eval-db-design/rag_prototype/ /app/rag_prototype/
COPY llmops-model-eval-db-design/datasets_raw/bidding_knowledge_corpus.jsonl /app/datasets_raw/bidding_knowledge_corpus.jsonl

ARG SOURCE_COMMIT=unknown
LABEL org.opencontainers.image.title="nt548-rag-api" \
      org.opencontainers.image.revision="${SOURCE_COMMIT}" \
      org.opencontainers.image.source="https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep"

# RELEASE_ID mặc định là commit build; deployment binding của từng môi trường có thể ghi đè.
# HOME trỏ vào thư mục cache vì root filesystem read-only: thư viện ghi ~/.cache vẫn chạy được.
ENV CORPUS_PATH=/app/datasets_raw/bidding_knowledge_corpus.jsonl \
    HOME=/var/cache/rag \
    EMBEDDING_CACHE_PATH=/var/cache/rag/hf \
    HF_HOME=/var/cache/rag/hf \
    QDRANT_LOCAL_PATH=/var/cache/rag/qdrant \
    RELEASE_ID=${SOURCE_COMMIT}

USER 10001:10001
EXPOSE 8000

# Kubernetes dùng probe riêng; healthcheck này phục vụ docker/compose. start-period dài vì
# khởi động có thể phải tải model BKAI và nạp corpus trước khi server nhận request.
HEALTHCHECK --interval=30s --timeout=3s --start-period=600s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2).status == 200 else 1)"]

CMD ["uvicorn", "rag_prototype.service:app", "--host", "0.0.0.0", "--port", "8000"]
