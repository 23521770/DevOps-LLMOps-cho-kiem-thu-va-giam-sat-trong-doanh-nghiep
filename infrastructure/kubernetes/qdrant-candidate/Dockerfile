# Thử nghiệm CI: giữ Qdrant 1.19.2, binary/config/SBOM gốc; chưa phát hành.
FROM docker.io/qdrant/qdrant@sha256:390ca16351185f9913c23d0c95ded0cdf2ce17e525dd7fbe58d3339c9c80e633 AS upstream
FROM cgr.dev/chainguard/wolfi-base@sha256:f28c0a43817d79c03c1c12032190bf34834cf6da8c5d1b8cfa4df0bd3a65d099

USER root
# Qdrant binary cần libunwind; entrypoint gốc cần bash. APK kiểm chữ ký repo.
RUN apk add --no-cache bash=5.3-r15 libunwind=1.8.3-r10 \
    && mkdir -p /qdrant/storage /qdrant/snapshots /qdrant/init \
    && chown -R 1000:2000 /qdrant
COPY --from=upstream --chown=1000:2000 /qdrant/qdrant /qdrant/qdrant
COPY --from=upstream --chown=1000:2000 /qdrant/qdrant.spdx.json /qdrant/qdrant.spdx.json
COPY --from=upstream --chown=1000:2000 /qdrant/config /qdrant/config
COPY --from=upstream --chown=1000:2000 /qdrant/entrypoint.sh /qdrant/entrypoint.sh
# Không copy /qdrant/static: bản thử nghiệm chỉ phục vụ API, không có dashboard Qdrant.
WORKDIR /qdrant
ENV TZ=Etc/UTC \
    RUN_MODE=production \
    QDRANT_INIT_FILE_PATH=/qdrant/init/.qdrant-initialized \
    QDRANT__SERVICE__ENABLE_STATIC_CONTENT=false \
    QDRANT__TELEMETRY_DISABLED=true
USER 1000:2000
EXPOSE 6333 6334
ENTRYPOINT ["/qdrant/entrypoint.sh"]
