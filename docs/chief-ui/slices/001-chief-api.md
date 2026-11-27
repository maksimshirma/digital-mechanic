# 001 Chief API

## Source

- [Scope](../spec.md#scope)
- [Decisions](../spec.md#decisions)
- [Acceptance criteria](../spec.md#acceptance-criteria)

## Aspect boundary

Роуты бэкенда под экраны главного механика над готовыми сервисами: парк, ТС, сессия, возврат из архива, поле `pages`. Экраны — слайсы 002–004; библиотека, расход и журнал уже есть в API.

## Summary

Экраны получают парк в порядке приоритета, карточку ТС с историей и рядом score, сводку сессии и возвращают документ из архива. Роуты только вызывают готовые сервисы (реестр, группы парка, история, журнал, учёт) и доступны роли `chief`. Исключение — возврат из архива: метод сервиса библиотеки возвращает документ в поиск агента.

## Details/contract

| Роут | Ответ |
|---|---|
| `GET /api/chief/fleet` | `[{vehicle_id, garage_no, make, model, engine_model, group, urgency, last_checked_at, defects, notify_chief}]` в порядке приоритета |
| `GET /api/chief/vehicles/{id}` | `{vehicle, group, history, scores}` |
| `GET /api/chief/sessions/{id}` | `{session_id, scenario, urgency, verdict, ticket, cost_usd}` |
| `POST /api/library/documents/{id}/restore` | 204; нет документа — 404 |

- `group`: `quarantine`, `attention`, `insufficient_data`, `normal`.
- `history` — до 20 проверок и заявок, новые сверху; `scores` — `anomaly_score` последних 5 валидных проверок `[{session_id, checked_at, anomaly_score}]`, старые первыми.
- `ticket` — `{ticket_id, status}` или `null`. Лента шагов — `GET /sessions/{id}/journal`.
- `GET /library/documents` получает поле `pages`.

## Decisions

- **Пути и ответы — по таблице; все `chief`-роуты за ролью `chief`, без пагинации** — механик получает отказ.
- **История ТС в карточке — 20 последних записей** — для анализа износа, у механика было 5.
- **Поле `pages` в списке документов** — число страниц известно после разбора PDF.

## Open questions

## Acceptance criteria

- [ ] Каждый новый роут покрыт pytest: успех, 404 по чужому id, отказ роли `mechanic`.
- [ ] Парк отдаёт ТС в порядке карантин → внимание → мало данных → норма.
- [ ] `scores` содержит не больше 5 валидных проверок, `check_failed` в ряд не входит.
- [ ] После `restore` документ находится поиском агента, после `archive` — нет.

## Tasks

- T1 — Парк
- T2 — Карточка ТС
- T3 — Сводка сессии
- T4 — Библиотека: возврат и страницы
