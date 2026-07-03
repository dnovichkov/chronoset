# API-референс

Полный референс публичного API, сгенерированный из docstring'ов
([mkdocstrings](https://mkdocstrings.github.io/)). Структура — по модулям (§5):

| Модуль | Содержимое |
|---|---|
| [`chronoset.span`](span.md) | `Span[T]` — интервал с метаданными |
| [`chronoset.schedule`](schedule.md) | `Schedule[T]`, `ConflictPolicy` — коллекция и политика |
| [`chronoset.relations`](relations.md) | `AllenRelation` — 13 отношений Аллена |
| [`chronoset.algorithms`](algorithms.md) | `conflicts`, `busy`, `free_slots` — sweep-line |
| [`chronoset.serialization`](serialization.md) | JSON round-trip |
| [`chronoset.recurrence`](recurrence.md) | `expand` — RRULE → `Schedule` (extra) |
| [`chronoset.exceptions`](exceptions.md) | иерархия исключений |

Ядро (`span`, `schedule`, `relations`, `algorithms`, `serialization`, `exceptions`)
зависит только от stdlib и `typing_extensions`. Модуль `recurrence` — опциональный
extra `[recurrence]` поверх `python-dateutil` с ленивым импортом.
