# Stage 1: build static assets with an immutable Node base.
FROM node:22-alpine@sha256:0e1754758c2df4cfa3e68d59e2e1b7374bb7fd9ea6328eaaacf15cc934af8202 AS builder

WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY . .
RUN npm run build

# Stage 2: serve with the smaller, scanned Nginx image.
FROM nginx:alpine-slim@sha256:4c734d33ee731135dc9f2349914a34551c920f4451fca8bb05bf5880eb9079e8

# Vá CVE-2026-124709 trong OpenSSL; review lại khi nâng image nền.
RUN apk add --no-cache --upgrade libcrypto3=3.5.9-r2 libssl3=3.5.9-r2

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/templates/default.conf.template

# Official Nginx entrypoint substitutes only this variable. Nginx variables
# such as $host and $uri therefore remain intact in the generated config.
ENV RAG_API_UPSTREAM=rag-api:8000 \
    NGINX_ENVSUBST_FILTER=RAG_API_UPSTREAM

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
