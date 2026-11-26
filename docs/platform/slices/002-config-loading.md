# 002 Config loading

## Source

- [Scope](../spec.md#scope)
- [How it works](../spec.md#how-it-works)
- [Decisions](../spec.md#decisions)
- [Acceptance criteria](../spec.md#acceptance-criteria)

## Aspect boundary

Проверка `.env` через Pydantic Settings, загрузчик YAML из `config/` с реестром схем, схема таймаутов и повторов внешних сервисов, `.env.example`. Каркас приложения — 001, переопределение переменных в compose — 005.

## Summary

При старте бэкенд читает `.env` и все зарегистрированные YAML, проверяет их схемами и при ошибках останавливается, выводя все ошибки сразу: для `.env` — переменная, для YAML — файл и поле. Фича-владелец добавляет свой файл одной регистрацией схемы. Конфигурация читается один раз, дальше только перезапуск.

## Details/contract

- `.env` в корне репозитория; относительные пути (`VEHICLES_PATH`, `MANUALS_SOURCE_DIR`, `MOCK_DIR`, `DATABASE_URL`) — от корня.
- Переменные: `MOCK_DIR`, `MOCK_ML_URL`, `MOCK_TOIR_URL`, `VEHICLES_PATH`, `MANUALS_SOURCE_DIR`, `OPENROUTER_API_KEY` (может быть пустым), `LLM_MODEL`, `DATABASE_URL`, `ACCESS_CODE`, `CHIEF_ACCESS_CODE`, `SUBSCRIPTION_LIMIT_USD` (> 0), `DEMO_MODE` (bool, в примере `true`), `LOG_LEVEL` (по умолчанию `INFO`), `LOG_FORMAT` (`json`/`text`). URL проверяются как URL; `VEHICLES_PATH` — существующий файл, `MANUALS_SOURCE_DIR`, `MOCK_DIR` — существующие папки.
- Реестр `app/config/registry.py`: «имя файла → Pydantic-модель»; нет файла или лишний ключ (`extra="forbid"`) — ошибка.
- Ошибки все сразу, по строке: `config/<файл>: <путь.к.полю> — <причина>`, `.env: <ПЕРЕМЕННАЯ> — <причина>`; код выхода 1, без traceback.
- `config/external-services.yaml`: блоки `ml`, `toir` с `timeout_s` (> 0), `retries` (≥ 0), `retry_delay_s` (≥ 0); значения ML 10/2/1, ТОиР 5/2/1.

## Decisions

- **Пути от корня репозитория** — запуск из любого каталога и из compose даёт одно и то же.
- **Реестр схем одной строкой на файл, строгие схемы** — опечатка в ключе ловится при старте.
- **Все ошибки сразу, без traceback** — одна правка конфигурации вместо цикла «запуск — ошибка».
- **Значения таймаутов стартовые** — фича внешних сервисов может их поменять.

## Open questions

## Acceptance criteria

- [ ] Неверный YAML останавливает бэкенд с сообщением: файл и поле.
- [ ] Отсутствующая обязательная переменная `.env` останавливает бэкенд с сообщением: переменная.
- [ ] Пустой `OPENROUTER_API_KEY` не мешает старту.
- [ ] `.env.example` содержит все переменные из списка; `cp .env.example .env` даёт рабочий старт.
- [ ] Тесты pytest покрывают неверный YAML и отсутствующую переменную.

## Tasks

- T3 — Проверка .env через Settings
- T4 — Загрузчик YAML и реестр схем
