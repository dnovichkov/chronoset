# ADR-0007: Повторения — опциональный extra `[recurrence]`, в составе релиза V1.0

- **Статус:** Accepted
- **Дата:** 2026-07-03
- **Источник спецификации:** `docs/spec/chronoset-v1.md` §6 (решение **ADR-006**), §9, §5
- **Финализация:** переведён в `Accepted` в Task 20 (этап Э6): ядро `expand()`
  реализовано в `src/chronoset/recurrence.py` как обёртка над `dateutil.rrule` с
  **ленивым** импортом (dateutil тянется лишь при вызове, ядро остаётся без зависимости).
  Покрыто `tests/test_recurrence_core.py`: разворачивание строки RRULE и готового
  `rruleset` (`::test_expand_accepts_rruleset_and_honors_exdate`); обязательный предел
  материализации (`::test_expand_unbounded_rule_without_limit_raises_recurrence_error`);
  понятная ошибка при отсутствии extra
  (`::test_expand_without_dateutil_raises_recurrence_error_with_hint`); политика результата
  `ALLOW`/`FORBID` (`::test_expand_forbid_policy_rejects_overlapping_occurrences`). Граница
  «ядро без dateutil» защищена CI-job «core-only» (`-m "not recurrence"`). DST-семантика и
  окно `within` по пересечению доводятся в Task 21.

## Контекст

RRULE — это RFC 5545; переизобретать его нельзя. Эталонная реализация —
`dateutil.rrule`. Но принцип «лёгкое ядро без зависимостей» (§5) запрещает тянуть
`python-dateutil` в ядро.

## Решение

Повторения — модуль `chronoset/recurrence.py`, обёртка над `dateutil.rrule`,
выделенная в extra `[recurrence]`. `python-dateutil` **не** зависимость ядра;
модуль импортируется **лениво** и при отсутствии пакета падает с понятной ошибкой
(`RecurrenceError`, подсказка `pip install chronoset[recurrence]`).

Ключевая задача модуля — превратить **точки** RRULE в **интервалы** (`Span`) с
длительностью и метаданными (`rrule` сам этого не делает). Фича-дифференциатор
остаётся в V1.0, ядро — без зависимостей.

## Последствия

- **Плюсы:** ядро остаётся stdlib + `typing_extensions`; повторения доступны как
  opt-in; отдельный CI-job «core-only без dateutil» защищает границу.
- **Минусы:** пользователю повторений нужен доп. install — приемлемо и явно.
- Связано с §10 (DST-корректное разворачивание) и §9 (семантика окна `within`).

## Альтернативы

- **Своя реализация RRULE** — дублирование RFC 5545, высокий риск багов. Отклонено.
- **`dateutil` в ядре** — нарушает «лёгкое ядро». Отклонено ради границы зависимостей.
