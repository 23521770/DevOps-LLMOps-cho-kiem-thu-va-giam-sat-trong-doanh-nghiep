# Stage 1: build static assets with an immutable Node base.
FROM node:22-alpine@sha256:0e1754758c2df4cfa3e68d59e2e1b7374bb7fd9ea6328eaaacf15cc934af8202 AS builder

WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY . .
RUN npm run build

# Stage 2: serve with the smaller, scanned Nginx image.
FROM nginx:alpine-slim@sha256:4c734d33ee731135dc9f2349914a34551c920f4451fca8bb05bf5880eb9079e8

# Vá BusyBox/OpenSSL theo report Trivy; review lại khi nâng image nền.
RUN apk add --no-cache --upgrade \
    busybox=1.37.0-r35 busybox-binsh=1.37.0-r35 ssl_client=1.37.0-r35 \
    libcrypto3=3.5.10-r0 libssl3=3.5.10-r0

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/templates/default.conf.template

# Official Nginx entrypoint substitutes only this variable. Nginx variables
# such as $host and $uri therefore remain intact in the generated config.
ENV RAG_API_UPSTREAM=rag-api:8000 \
    NGINX_ENVSUBST_FILTER=RAG_API_UPSTREAM

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
