# 003 Frontend shell

## Source

- [Scope](../spec.md#scope)
- [How it works](../spec.md#how-it-works)
- [Decisions](../spec.md#decisions)
- [Acceptance criteria](../spec.md#acceptance-criteria)

## Aspect boundary

Проект фронта на Vite + React + TypeScript, словари react-i18next, оболочка со строкой из словаря и статусом `/health`, прокси Vite на бэкенд, vitest и eslint. PWA — 004, nginx и образ — 005.

## Summary

`frontend/` — адаптивная страница-оболочка. Все строки берутся из `frontend/src/locales/ru.json` через react-i18next. Оболочка показывает название приложения и статус бэкенда по `/health`. Локально Vite проксирует `/api` на бэкенд, поэтому фронт всегда ходит на свой адрес.

## Details/contract

- Node 22 LTS, npm, `package-lock.json`. Скрипты: `npm run dev`, `npm run build`, `npm test` (vitest), `npm run lint` (eslint).
- Словарь `frontend/src/locales/ru.json`, ключи вложенные по экранам (`shell.title`, `shell.health.ok`); нет ключа — показывается ключ, в dev предупреждение в консоли.
- Статус: один запрос `GET /api/health` при загрузке, таймаут 5 с; состояния «проверяется», «работает», «недоступен» + кнопка «повторить».
- Прокси Vite: `/api` → `BACKEND_URL` (по умолчанию `http://127.0.0.1:8000`); dev-сервер на `0.0.0.0:5173`.
- Smoke-тест: vitest + Testing Library, текст из словаря и статус при замоканном `fetch`.

## Decisions

- **Статус без периодического опроса, с таймаутом и повтором вручную** — запрос не висит, лишней нагрузки нет.
- **Dev-сервер открыт в LAN** — оболочку видно с телефона без Docker.

## Open questions

## Acceptance criteria

- [ ] `npm run dev` открывает оболочку с названием из `ru.json` и статусом бэкенда.
- [ ] Правка строки в `ru.json` меняет текст на странице без правки компонентов.
- [ ] Вёрстка не ломается на ширине 360 px.
- [ ] `npm test` и `npm run lint` проходят.

## Tasks

- T5 — Каркас фронта
- T6 — Словари и оболочка со статусом
