FROM cgr.dev/chainguard/wolfi-base@sha256:833c48f1faf32c90e6f9501a2410a9aa28ceb2c594102edd4470053c30efa089 AS runtime-base

# Wolfi dùng glibc; Python 3.11 và libstdc++ pin từ APK index chính thức.
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca; fi; \
    apk add --no-cache python-3.11=3.11.18-r1 libstdc++=16.2.0-r4 \
        openssl-4.0-libcrypto=4.0.4-r0 openssl-4.0-libssl=4.0.4-r0 \
        'glibc-2.44>=2.44-r34' \
        'glibc-2.44-locale-posix>=2.44-r34' \
        'ld-linux-2.44>=2.44-r34' \
        'libcrypt1-2.44>=2.44-r34' \
    && python3.11 -m venv --without-pip /opt/venv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    HF_HUB_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false \
    OMP_NUM_THREADS=2 \
    MKL_NUM_THREADS=2 \
    PATH="/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

WORKDIR /app

FROM runtime-base AS dependencies
# Image CPU dùng chung laptop/EC2; không kéo CUDA runtime vào image.
COPY rag_prototype/requirements.cpu.lock /tmp/requirements.txt
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca PIP_CERT=/run/secrets/build_ca; fi; \
    python -m ensurepip --upgrade \
    && python -m pip install --no-cache-dir --upgrade pip==26.3 setuptools==84.2.1 wheel==0.48.0 \
    && python -m pip install --no-cache-dir --no-deps torch==2.10.0 --index-url https://download.pytorch.org/whl/cpu \
    && python -m pip install --no-cache-dir -r /tmp/requirements.txt \
    && python -m pip check \
    && python -c "import torch; from sentence_transformers import SentenceTransformer; assert torch.__version__ == '2.10.0+cpu'; assert not torch.cuda.is_available(); print('CPU_RUNTIME_IMPORT_OK')"

# Gom source nhỏ trước, tránh hai lần copy filesystem Torch lớn của snapshotter native.
FROM scratch AS app-source
COPY rag_prototype/ /app/rag_prototype/
COPY datasets_raw/bidding_knowledge_corpus.jsonl /app/datasets_raw/bidding_knowledge_corpus.jsonl

FROM dependencies AS checked-runtime
COPY --from=app-source /app/ /app/
# Regression trong đúng Python 3.11/image mới; chỉ fixture/mock, không tải BKAI/gọi Bedrock.
RUN python -m pip uninstall --yes pip \
    && USE_MOCK_EMBEDDING=true USE_PYVI=false LLM_PROVIDER=mock \
       python -m pytest -q -p no:cacheprovider rag_prototype/tests \
    && python -c "import importlib.util; assert importlib.util.find_spec('pip') is None; import torch; from sentence_transformers import SentenceTransformer; from rag_prototype.service import app; print('RUNTIME_WITHOUT_PIP_OK')"

# Chỉ đưa app/venv đã kiểm vào runtime; không mang các layer đã cài pip sang.
FROM runtime-base AS runtime
COPY --from=checked-runtime /opt/venv/ /opt/venv/
COPY --from=checked-runtime /app/ /app/

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "rag_prototype.service:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
