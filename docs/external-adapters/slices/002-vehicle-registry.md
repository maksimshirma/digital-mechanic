# 002 Vehicle registry

## Source

- [Decisions](../spec.md#decisions)
- [Acceptance criteria](../spec.md#acceptance-criteria)

## Aspect boundary

Расширение существующего загрузчика `vehicles.json` (`load_vehicles`): поля карточки, дубли, сортировка, поиск карточки и проверок ТС. Импорт в историю уже сделан и не меняется; выдача проверки — 005.

## Summary

Реестр — существующий загрузчик: читает `vehicles.json` по `VEHICLES_PATH` один раз при старте, проверяет схемой и держит в памяти; второго загрузчика нет. Ошибка останавливает бэкенд с сообщением «файл и поле». Отдаёт список ТС, карточку по `vehicle_id` и записанные проверки ТС.

## Details/contract

- Карточка: `vehicle_id`, `garage_no`, `make`, `model` (может быть `null`), `vehicle_type`, `engine_model`, `fuel`.
- Проверка: `session_id`, `checked_at`, `status`, `anomaly_type`, `anomaly_title`, `anomaly_score`, `confidence`, `signal_quality`, `description`, `model_version`.
- `vehicle_id` — госномер латиницей, регистр важен.

## Decisions

- **Записанные проверки проверяются только схемой (поля и типы)** — правила контракта ML применяет адаптер ML к ответу сервиса.
- **Проверки сортируются по `checked_at` при загрузке** — порядку в файле не доверяем.
- **Повтор `vehicle_id` в файле или `session_id` внутри ТС — ошибка старта «файл и поле».**

## Open questions

## Acceptance criteria

- [ ] Битый `vehicles.json` или дубль останавливает бэкенд с сообщением: файл и поле.
- [ ] Карточка отдаёт все поля карточки; проверки ТС идут по `checked_at`.
- [ ] Карточка находится по `vehicle_id`; неизвестный `vehicle_id` даёт «не найдено».

## Tasks

- T3 — Реестр ТС на существующем загрузчике
