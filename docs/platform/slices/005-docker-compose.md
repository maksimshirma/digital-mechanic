# 005 Docker compose

## Source

- [Scope](../spec.md#scope)
- [How it works](../spec.md#how-it-works)
- [Decisions](../spec.md#decisions)
- [Acceptance criteria](../spec.md#acceptance-criteria)

## Aspect boundary

Образы мока, бэкенда и фронта, `docker-compose.yml` с 4 сервисами и профилем `tunnel`, переопределение адресов и путей, тома, раздел запуска в README. Код бэкенда и фронта — 001–004.

## Summary

`docker compose up` собирает и поднимает Mock ML, Mock ТОиР, бэкенд и фронт. Образ мока собирается `docker/mock.Dockerfile` из `MOCK_DIR`, оба мока — из одного образа. Фронт — статика за nginx, nginx проксирует `/api` на бэкенд. Профиль `tunnel` добавляет cloudflared с HTTPS-адресом на nginx.

## Details/contract

- Файлы: `docker-compose.yml`, Dockerfile мока, бэкенда, фронта, конфиг nginx.
- Сервисы и порты хоста: `frontend` `0.0.0.0:8080`, `mock-ml` `127.0.0.1:8001`, `mock-toir` `127.0.0.1:8002`, `backend` не публикуется; `cloudflared` — профиль `tunnel`.
- Бэкенду: `MOCK_ML_URL=http://mock-ml:8001`, `MOCK_TOIR_URL=http://mock-toir:8002`, пути — в `/mock`; в контейнере слушает `0.0.0.0:8000`.
- Тома: `MOCK_DIR` → `/mock:ro`, `config/` → `/app/config:ro`, `data/` → `/app/data`.
- Healthcheck `/health` (бэкенд `/api/health`): интервал 5 с, таймаут 3 с, 10 попыток; `depends_on: service_healthy`: бэкенд ждёт моки, фронт — бэкенд.
- Образы: бэкенд — многоэтапный с `uv sync --frozen`; фронт — `node:22`, `npm ci && npm run build`, `nginx:alpine`; мок — `python:3.12-slim`, `pip install -r requirements.txt`, сервисы различаются командой.
- nginx: SPA fallback на `index.html`, `/api` → `backend:8000`, `sw.js` и `index.html` с `Cache-Control: no-cache`.
- cloudflared: `cloudflare/cloudflared` закреплённой версии, `tunnel --no-autoupdate --url http://frontend:80`.
- restart: `frontend` — `unless-stopped`, остальные — без перезапуска.
- README: compose, профиль `tunnel` (адрес в логах, ссылкой не делиться до кодов доступа), запуск без Docker.

## Decisions

- **Бэкенд наружу не публикуется, моки — только на `127.0.0.1`** — один вход через nginx, моки для отладки.
- **Готовность через healthcheck с лимитом попыток** — `up` не висит вечно.
- **`config/` монтируется, а не копируется** — правка конфигурации без пересборки.
- **Бэкенд не перезапускается автоматически** — ошибка конфигурации видна в логах, а не теряется в цикле перезапусков.

## Open questions

## Acceptance criteria

- [ ] На чистой машине `cp .env.example .env && docker compose up` поднимает 4 сервиса; фронт открывается с телефона в локальной сети.
- [ ] Бэкенд в compose достаёт моки по именам сервисов; `.env` не правится.
- [ ] С профилем `tunnel` страница открывается с телефона по HTTPS, PWA ставится и запускается с иконки.
- [ ] Без профиля `tunnel` cloudflared не запускается.
- [ ] README описывает запуск compose, туннель и запуск без Docker.

## Tasks

- T9 — Образы
- T10 — docker-compose.yml и профиль tunnel
- T11 — README запуска
