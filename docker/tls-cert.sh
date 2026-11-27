#!/bin/sh
# Самоподписанный сертификат для HTTPS в локальной сети: создаётся при первом старте,
# лежит в томе data/certs и переживает пересборку — исключение в браузере телефона не слетает
set -eu

dir=/etc/nginx/certs
[ -s "$dir/cert.pem" ] && [ -s "$dir/key.pem" ] && exit 0
mkdir -p "$dir"
openssl req -x509 -newkey rsa:2048 -nodes -days 825 \
    -keyout "$dir/key.pem" -out "$dir/cert.pem" \
    -subj "/CN=digital-mechanic" \
    -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" >/dev/null 2>&1
echo "tls-cert: создан самоподписанный сертификат $dir/cert.pem"
