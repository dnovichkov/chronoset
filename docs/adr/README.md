# Архитектурные решения (ADR) и журнал вопросов

Каталог ведёт **Architecture Decision Records** и **журнал открытых/закрытых
вопросов** — обязательная практика проекта (спека `docs/spec/chronoset-v1.md` §13).
Практику формализует [ADR-0001](0001-record-architecture-decisions.md); форма записи
— [`TEMPLATE.md`](TEMPLATE.md).

## Жизненный цикл

`Proposed` → `Accepted` → при пересмотре `Superseded`/`Deprecated` (обязательна
двунаправленная ссылка на заменяющий/заменённый ADR). Заготовки решений §6 заводятся
как `Proposed` и переводятся в `Accepted` в этапе, который их реализует.

## Схема нумерации (разрешение коллизии §13 vs §6)

Спека содержит два независимых счётчика «ADR-N». Чтобы имена файлов были монотонны и
однозначны:

- `0001` — сама **практика** ведения ADR (§13);
- `0002…0011` — решения §6 (`ADR-001…010` по порядку, **сдвиг на +1**);
- `0012+` — решения §17 (семантика краёв).

Таблица-соответствие ниже — источник истины при связывании «файл ↔ решение спеки».

## Индекс ADR

| Файл | Решение | Источник спеки | Статус | Заводится/финализируется |
|---|---|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Практика ведения ADR | §13 | Accepted | Task 3 |
| [0002](0002-half-open-intervals.md) | Полуоткрытые `[start, end)` | §6 ADR-001 | Accepted | Task 7 |
| [0003](0003-immutability.md) | Иммутабельность (`Span`/`Schedule`) | §6 ADR-002 | Accepted | Task 6 (+13) |
| [0004](0004-datetime-only-position.md) | Позиция — только `datetime` | §6 ADR-003 | Accepted | Task 6 |
| [0005](0005-multiset-not-set.md) | Мультимножество, не множество | §6 ADR-004 | Accepted | Task 11 |
| [0006](0006-timezone-strategy.md) | Стратегия таймзон | §6 ADR-005 | Accepted | Task 11 (+21) |
| [0007](0007-recurrence-as-extra.md) | Повторения — extra `[recurrence]` | §6 ADR-006 | Proposed | Task 20 |
| [0008](0008-sweep-line-no-quadratic.md) | sweep-line, без O(n²) | §6 ADR-007 | Accepted | Task 15 |
| [0009](0009-license-mit.md) | Лицензия MIT | §6 ADR-008 | Accepted | Task 1 |
| [0010](0010-conflict-policy-on-schedule.md) | Политика конфликтов на `Schedule` | §6 ADR-009 | Accepted | Task 12 |
| [0011](0011-typing-extensions-pep696.md) | `typing_extensions` (PEP 696) | §6 ADR-010 | Accepted | Task 6 |
| [0012](0012-span-equality.md) | Равенство `Span` | §17.1 | Accepted | Task 8 |
| [0013](0013-span-hashability.md) | Хешируемость `Span` | §17.2 | Accepted | Task 8 |
| [0014](0014-allen-relation-table.md) | Таблица Аллена | §17.5 | Accepted | Task 10 |
| [0015](0015-storage-order-and-ties.md) | Порядок хранения / ничьи | §17.4 | Accepted | Task 11 |
| [0016](0016-timezones-in-schedule.md) | Таймзоны в `Schedule` | §17.6 | Accepted | Task 11 (+14) |
| [0017](0017-schedule-equality.md) | Равенство `Schedule` | §17.3 | Accepted | Task 14 |

Файлы `0015…0017` заводятся в задачах, которые реализуют соответствующее решение (см.
столбец «Заводится/финализируется» и таблицу в плане `docs/plans`).

## Журнал открытых/закрытых вопросов

Открытые вопросы регистрируются здесь и закрываются ссылкой на разрешивший их ADR, PR
или коммит. Пункты §17.7 — семантика, намеренно «оставленная тестам»: источник истины
для них — тест, а не документ; они закрываются по мере покрытия на этапах Э1/Э4.

| # | Вопрос | Источник | Статус | Закрытие |
|---|---|---|---|---|
| Q1 | `Span.intersection()` для смежных/непересекающихся интервалов → `None` | §17.7 | Закрыт | Task 7: `tests/test_span_geometry.py::test_intersection_of_adjacent_spans_is_none` (и `..._disjoint_...`); ADR-0002 `Accepted` |
| Q2 | `free_slots`: порог `min_duration` **включителен** (`>=`); окна обрезаются по границам `within` | §17.7 | Закрыт | Task 17: `tests/test_free_slots.py::test_free_slots_min_duration_is_inclusive` (+`..._drops_slot_below_min_duration`, `..._clips_to_within_boundaries`); golden §7.4 `tests/test_acceptance_meeting_room.py::test_free_slots_meeting_room` |
| Q3 | `busy()`: сливает не только пересекающиеся, но и **смежные** (contiguous) интервалы в единый блок | §17.7 | Закрыт | Task 16: `tests/test_busy.py::test_busy_merges_adjacent_into_single_block` (и `..._blocks_have_positive_gaps_property`) |
| Q4 | Порядок элементов внутри пары в `conflicts()` — раньше по `(start, end)`, затем второй | §17.7 | Закрыт | Task 15: `tests/test_conflicts.py::test_pair_ordered_earlier_by_start_end_first` (и `::test_conflicts_deterministic_pair_order`); ADR-0008 `Accepted` |
| Q5 | Пересмотр минимальной версии Python (EOL 3.10 — октябрь 2026) | §14 | Отложен | после релиза (V1.x); связано с ADR-0011 |

Закрыты **Q1** (Task 7, Э1) — семантика `intersection` зафиксирована тестами и ADR-0002;
**Q4** (Task 15, Э4) — порядок пары в `conflicts()` зафиксирован тестами и ADR-0008;
**Q3** (Task 16, Э4) — слияние смежных интервалов в `busy()` зафиксировано тестами; и
**Q2** (Task 17, Э4) — включительность `min_duration` и обрезка окон в `free_slots`
зафиксированы тестами (плюс golden §7.4). Тем самым **все** пункты семантики «под тест»
§17.7 закрыты. На старте (§18) открытых **проектных** вопросов нет — все решения
зафиксированы; единственный оставшийся открытый пункт — осознанно отложенное (Q5).
