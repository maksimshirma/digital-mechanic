# 003 ML adapter

## Source

- [How it works](../spec.md#how-it-works)
- [Decisions](../spec.md#decisions)
- [Acceptance criteria](../spec.md#acceptance-criteria)

## Aspect boundary

`POST /diagnose`: запрос, повторы, проверка ответа по контракту, перевод сбоев в S40–S42. Какую проверку запрашивать — 005.

## Summary

Адаптер шлёт `{vehicle_id, session_id}` на `MOCK_ML_URL`. Таймаут, 5xx и отказ в соединении повторяются по `config/external-services.yaml`, пауза удваивается (`retry_delay_s × 2^(n−1)`); остальное не повторяется. Ответ 200 проверяется по контракту; нарушение — S41.

## Details/contract

| Ответ | Результат |
|---|---|
| 200 по контракту | успех |
| 200 не по контракту, 400, 422 | S41 |
| 404 | S40 |
| таймаут, 5xx, отказ в соединении после повторов | S42 |

Не по контракту: `anomaly` без `anomaly_type`; `vehicle_id`/`session_id` не из запроса; код вне F01–F14; неизвестный `status` или `signal_quality`; score или confidence вне 0–1; `normal` с кодом; `check_failed` с score или confidence.

## Decisions

- **Лишние поля в ответе игнорируются, не S41** — рабочий сервис может добавлять поля.
- **Сбой S41 несёт список нарушенных правил** — для лога.
- **Адаптер возвращает итог и список попыток (время, код или «таймаут»); журнал пишет вызывающий код.**

## Open questions

## Acceptance criteria

- [ ] Поддельный ML с 404, 422, таймаутом и 500 даёт S40, S41, S42, S42.
- [ ] Поддельный ML с 400, с `vehicle_id` не из запроса и с `anomaly` без `anomaly_type` даёт S41.
- [ ] Таймаут повторяется 2 раза с паузами 1 с и 2 с; 422 не повторяется.

## Tasks

- T4 — ML: запрос, коды, повторы
- T5 — ML: проверка контракта
