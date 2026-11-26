# 004 ToiR adapter

## Source

- [How it works](../spec.md#how-it-works)
- [Decisions](../spec.md#decisions)

## Aspect boundary

`POST /tickets`: отправка готового тела, таймаут без повтора, S43 с причиной. Сборка тела и повтор по кнопке — вне спеки.

## Summary

Адаптер шлёт тело заявки на `MOCK_TOIR_URL` один раз с таймаутом из `config/external-services.yaml` (10 с, `retries: 0`). 201 с `ticket_id` — успех. Иначе S43: `unavailable` или `rejected` с кодом и телом ответа; `rejected` пишется в лог как ошибка нашей стороны.

## Details/contract

| Ответ | Результат |
|---|---|
| 201 `{ticket_id, status}` | успех, `ticket_id` |
| 404, 422, 418, 400 | S43 `rejected` + код + тело |
| таймаут, 5xx, отказ в соединении | S43 `unavailable` |

418 — тело по прежней схеме, в ответе `legacy_fields`.

## Decisions

- **201 без `ticket_id` или с неожиданным телом — S43 `rejected`.**
- **`rejected` пишется через `logging` уровня ERROR: код, тело ответа, `vehicle_id`, `session_id`.**

## Open questions

## Acceptance criteria

- [ ] Остановленный ТОиР даёт S43 `unavailable`.
- [ ] Заявка по прежней схеме даёт S43 `rejected` с кодом 418.
- [ ] Таймаут не повторяется.

## Tasks

- T6 — Адаптер ТОиР
