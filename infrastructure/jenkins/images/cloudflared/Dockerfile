# cloudflared chính thức, thay lớp distroless để nhận bản vá Debian.
FROM cloudflare/cloudflared@sha256:cfe98613e211b393c5dd7dfd7adc4d302a16d87d7601b5f193edf343cc1e0254 AS cloudflared
FROM gcr.io/distroless/base-debian13@sha256:b3ad66008b92865440cee1e6b792346619808497651ae660567e41b99a59514e
COPY --from=cloudflared --chown=65532:65532 /usr/local/bin/cloudflared /usr/local/bin/cloudflared
USER 65532:65532
ENV NO_AUTOUPDATE=true
ENTRYPOINT ["cloudflared"]
CMD ["version"]