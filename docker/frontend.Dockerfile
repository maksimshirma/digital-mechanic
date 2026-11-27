# Фронт: сборка статики на Node 22, раздача через nginx
FROM node:22-slim AS build

WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM nginx:alpine

RUN apk add --no-cache openssl
# Скрипты из /docker-entrypoint.d образ nginx выполняет перед стартом
COPY --chmod=755 docker/tls-cert.sh /docker-entrypoint.d/10-tls-cert.sh
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/frontend/dist /usr/share/nginx/html
EXPOSE 80 443
