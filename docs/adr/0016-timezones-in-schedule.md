# ADR-0016: Таймзоны в пределах `Schedule`

- **Статус:** Accepted
- **Дата:** 2026-07-03
- **Источник спецификации:** `docs/spec/chronoset-v1.md` §17.6 (уточняет §6 ADR-005 / ADR-0006)
- **Финализация:** заведён и переведён в `Accepted` в Task 11 (этап Э3): проверка
  единообразия awareness при конструировании реализована и покрыта
  `tests/test_schedule_storage.py` (`::test_mixing_naive_then_aware_raises`,
  `::test_mixing_aware_then_naive_raises`, `::test_different_iana_zones_among_aware_are_allowed`,
  `::test_empty_schedule_fixes_no_tz_mode`). Проверка awareness **аргументов** «добавляющих»
  трансформаций (`with_span`/`with_spans`/`can_add`) добавлена в Task 13, запросов
  (`at`/`overlapping`) — в Task 14 (`tests/test_schedule_equality_queries.py`:
  `::test_at_aware_schedule_naive_arg_raises`, `::test_at_naive_schedule_aware_arg_raises`,
  `::test_overlapping_aware_schedule_naive_end_raises`, `::test_at_empty_schedule_accepts_any_awareness`).
  Тот же контракт распространяется на `free_slots(within=...)` на этапе Э4 (Task 17).

## Контекст

[ADR-0006](0006-timezone-strategy.md) (§6 ADR-005) задаёт общую стратегию таймзон;
§17.6 доводит её до конкретного контракта на уровне `Schedule`. Сравнение naive и aware
`datetime` бросает `TypeError: can't compare offset-naive and offset-aware` в самый
неожиданный момент — при сортировке хранилища, в `bisect`-поиске, в sweep-line. Нужен
единый режим расписания и предсказуемая доменная ошибка вместо «голого» `TypeError`.

## Решение

- **Единообразие.** В одном `Schedule` все span'ы либо все naive, либо все aware.
  Смешение → `TimezoneMismatchError` (§11). Проверка выполняется при конструировании
  **до** сортировки (иначе сравнение ключей `(start, end)` бросило бы `TypeError`).
  Awareness span'а определяется его `start`: `Span` гарантирует согласованность
  awareness `start`/`end` на span-уровне (§17.6), поэтому свериться достаточно по
  одному полю.
- **Разные IANA-зоны среди aware — допускаются.** Сравнение идёт по абсолютному моменту
  (§10), поэтому `Europe/Amsterdam` и `America/New_York` в одном расписании корректны.
  Ограничение — только на смешение naive/aware, не на набор зон.
- **Аргументы запросов/трансформаций.** Та же проверка распространяется на `at(t)`,
  `overlapping(start, end)`, `free_slots(within=...)`, `with_span`/`with_spans`/`can_add`:
  при несовпадении awareness аргумента с режимом расписания — `TimezoneMismatchError`, а не
  `TypeError`. Предикат `can_add` сверяет awareness в **обоих** режимах: иначе в `ALLOW` он
  вернул бы `True`, а последующий `with_span` при пересборке бросил бы `TimezoneMismatchError`
  — предикат обязан совпадать с `with_span` (§12.1, «`can_add(x)` истинно ⟺ `with_span(x)`
  не бросает»). Ранняя, более узкая трактовка (сверять только в `FORBID`, а в `ALLOW`
  всегда `True`) эту связку нарушала и исправлена.
- **Пустой `Schedule`.** Режим ещё не зафиксирован: конструирование пустого расписания
  проверок tz не требует; режим установит первый добавленный span. Аргументы запросов при
  пустом расписании проверяются только на внутреннюю согласованность.

## Последствия

- **Плюсы:** предсказуемость, отсутствие «голых» `TypeError` из сравнения `datetime`;
  инвариант защищён единой точкой проверки; поддержка мультизонных aware-расписаний.
- **Минусы:** нельзя держать naive и aware в одном расписании — принято осознанно как
  защита инварианта (локализация naive→aware отложена, ADR-0006).
- Конкретизирует контракт `TimezoneMismatchError` (§11) для `Schedule`; опирается на
  ADR-0006 (общая стратегия) и не противоречит ему.

## Альтернативы

- **Молчаливое приведение naive↔aware** — скрывает ошибки и ломает сравнение по моменту.
  Отклонено (как и в ADR-0006).
- **Запрет разных зон среди aware** — избыточен: сравнение по абсолютному моменту делает
  мультизонные расписания корректными. Отклонено.
- **Ленивая проверка (только при первом сравнении)** — дала бы `TypeError` из глубины
  алгоритма вместо ранней доменной ошибки при конструировании. Отклонено.
