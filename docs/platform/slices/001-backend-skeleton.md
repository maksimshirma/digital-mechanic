# 001 Backend skeleton

## Source

- [Scope](../spec.md#scope)
- [Decisions](../spec.md#decisions)
- [Acceptance criteria](../spec.md#acceptance-criteria)

## Aspect boundary

Проект бэкенда на uv, приложение FastAPI, `GET /api/health`, логирование, локальный запуск, pytest и ruff. Загрузка `.env` и YAML — 002, образ и compose — 005.

## Summary

`backend/` — Python-проект на uv с lock-файлом. Приложение FastAPI стартует через `uv run`, отдаёт `GET /api/health` и падает при старте, если конфигурация не прошла проверку (002). Smoke-тест pytest проверяет `/api/health`, ruff проверяет стиль и формат.

## Details/contract

- Python 3.12, `backend/pyproject.toml`, `backend/uv.lock`; код в `backend/app/`, точка входа `app/main.py` (`app`), тесты в `backend/tests/`.
- Все маршруты под префиксом `/api`: `GET /api/health` → `200 {"status":"ok"}`.
- Локально: `uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
- Логи: `logging` в stdout, уровень `LOG_LEVEL` (по умолчанию `INFO`), `LOG_FORMAT` `json` (по умолчанию) или `text`; поля JSON `ts`, `level`, `logger`, `msg`, `request_id`; логи uvicorn в том же формате.
- Middleware: строка на запрос — метод, путь, статус, длительность (мс), `request_id`; `request_id` из `X-Request-ID` или новый, возвращается в ответе; `/api/health` — уровень `DEBUG`.
- Не логируются тела запросов, значения `.env`, секреты; файлов и ротации нет.
- Тесты `uv run pytest`, линт `uv run ruff check`, формат `uv run ruff format --check`.

## Decisions

- **Префикс `/api` ставит сам бэкенд, прокси не переписывают пути** — один путь напрямую и через nginx/Vite.
- **Бэкенд локально слушает только `127.0.0.1`** — наружу смотрит Vite.
- **`/api/health` на `DEBUG`** — healthcheck compose раз в 5 с не забивает лог.
- **Только stdout, без файлов** — хранение логов на Docker.
- **Свежие стабильные версии, фиксация через `uv.lock`** — с моком зависимости не общие, он в своём образе.

## Open questions

## Acceptance criteria

- [ ] `uv run` в `backend/` поднимает приложение; `GET /api/health` отвечает 200 `{"status":"ok"}`.
- [ ] `uv run pytest` проходит со smoke-тестом `/api/health`.
- [ ] Запрос к бэкенду даёт в логе строку с методом, путём, статусом, длительностью и `request_id`; ответ содержит `X-Request-ID`.
- [ ] `LOG_FORMAT=text` переключает логи в читаемый вид.
- [ ] `uv run ruff check` и `uv run ruff format --check` проходят.

## Tasks

- T1 — Каркас бэкенда и `/api/health`
- T2 — Логирование и лог запросов
