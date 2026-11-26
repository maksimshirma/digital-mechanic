# 002 Cost calculation

## Source

- [Decisions](../spec.md#decisions)
- [Acceptance criteria](../spec.md#acceptance-criteria)

## Aspect boundary

Цена шага, накопленная цена, доля входа из кэша, порог бюджета и его тревога. Запись шага и форма журнала — 001, учёт расходов подписчика — отдельная спека.

## Summary

Цена шага LLM берётся из `usage.cost` OpenRouter, при отсутствии считается по токенам и прайсу из конфига. Вызов ML стоит `ml_call_price`. Накопленная цена — сумма цен шагов. Доля входа из кэша — `cached_tokens / prompt_tokens`. Когда накопленная цена одного обращения к агенту превышает `step_budget_usd`, пишется тревога; цикл не прерывается.

## Details/contract

- LLM: цена шага — формула `llm_cost` спеки `access-and-subscription`: `Usage.cost_usd`, если `None` — прайс `llm_price`; пока та ветка не слита, копия в `app/journal/pricing.py`.
- ML: `ml_call_price` из `config/limits.yaml`.
- Доля кэша: `Usage.cached_share` (`backend/app/llm/types.py`).
- Прайс LLM: `llm_price` с `input_per_1m`, `output_per_1m`, `cached_input_per_1m`, USD за 1M токенов; задан в `config/limits.yaml` той же спекой.
- Порог: `step_budget_usd` в `config/limits.yaml`, по умолчанию 0.05 USD; сравнение с накопленной ценой обращения.
- В шаге две накопленные цены: за обращение и за сессию.
- Тревога `budget` пишется один раз за обращение, на первом превышении.

## Decisions

- **`limits.yaml`, `LimitsConfig`, прайс и `llm_cost` берутся из спеки `access-and-subscription`; здесь добавляется только `step_budget_usd`** — один файл и один расчёт цены, без дубля.
- **Бюджет только пишет тревогу, цикл не прерывает** — отсечка по лимиту подписки в отдельной спеке.
- **В шаге две накопленные цены: за обращение (для бюджета) и за сессию** — бюджет считается на обращение, ленте удобна сумма по сессии.
- **`step_budget_usd` по умолчанию 0.05 USD; тревога один раз за обращение** — повтор на каждом шаге засорил бы ленту.

## Open questions

## Acceptance criteria

- [ ] При `usage.cost` цена шага равна ему; без него считается по прайсу из конфига.
- [ ] Вызов ML добавляет `ml_call_price` к накопленной цене.
- [ ] Доля входа из кэша считается по токенам шага.
- [ ] Превышение `step_budget_usd` даёт тревогу, цикл доходит до конца.

## Tasks

- T6 — Цена шага и доля кэша
- T7 — Накопленная цена в записях
- T8 — Порог бюджета
