# Алгоритмы (sweep-line)

Заметающая прямая над отсортированным хранилищем `Schedule` (O(n log n), ADR-007):
конфликты, слияние занятости, свободные окна (модуль `chronoset.algorithms`, §7.2).

Функции принимают последовательность span'ов, **уже отсортированную** по ключу
`(start, end)` (инвариант хранения `Schedule`, §17.4), и обычно вызываются через
методы [`Schedule`](schedule.md) (`conflicts`, `is_conflict_free`, `busy`, `free_slots`),
а не напрямую.

::: chronoset.algorithms
    options:
      members:
        - conflicts
        - is_conflict_free
        - busy
        - free_slots
