# Руководство

Пошаговое введение в модель и операции `chronoset`. Полный референс — в разделе
[API](reference/index.md); эта страница объясняет, **как** пользоваться библиотекой.

## Модель данных

Два типа-значения (§4):

- **`Span[T]`** — иммутабельный полуоткрытый интервал `[start, end)` с метаданными
  `data: T`. Инвариант: `end > start`, awareness `start`/`end` согласованы.
- **`Schedule[T]`** — иммутабельная коллекция `Span[T]`, хранящая перекрытия как
  **мультимножество** (перекрытие — нормальное состояние, а не ошибка).

Полуоткрытость (`[start, end)`, ADR-001) — сквозное решение: конец не входит в
интервал, поэтому смежные `[09,10)` и `[10,11)` **не** пересекаются и **не**
конфликтуют. Это избавляет от двойного учёта на стыках.

```python
from datetime import datetime
from chronoset import Span

a = Span(datetime(2026, 6, 8, 9), datetime(2026, 6, 8, 10), "standup")
a.duration            # timedelta(seconds=3600)
a.contains_point(datetime(2026, 6, 8, 9))    # True  (начало включено)
a.contains_point(datetime(2026, 6, 8, 10))   # False (конец исключён)
```

## Создание расписания

`Schedule` принимает любой iterable `Span` и сортирует их по ключу `(start, end)`;
при равных границах сохраняется порядок добавления (§17.4).

```python
from chronoset import Schedule, Span

s = Schedule([
    Span(datetime(2026, 6, 8, 9),  datetime(2026, 6, 8, 10), "standup"),
    Span(datetime(2026, 6, 8, 14), datetime(2026, 6, 8, 15), "1:1"),
])
len(s)          # 2
s.bounds()      # (09:00, 15:00) — (мин start, макс end); None для пустого
list(s)         # span'ы в порядке (start, end)
```

## Политика конфликтов

`Schedule` создаётся с [`ConflictPolicy`](reference/schedule.md) — по умолчанию `ALLOW`
(перекрытия допустимы, мультимножество). Режим `FORBID` строит бесконфликтное
расписание: пересечения во входных данных отклоняются уже при конструировании, а
`with_span`/`with_spans` отклоняют пересекающийся слот (ADR-009).

```python
from chronoset import ConflictPolicy, ConflictError

room = Schedule([Span(datetime(2026, 6, 8, 9), datetime(2026, 6, 8, 10), "Standup")],
                policy=ConflictPolicy.FORBID)

room.can_add(Span(datetime(2026, 6, 8, 10), datetime(2026, 6, 8, 11)))    # True (смежный)
room.can_add(Span(datetime(2026, 6, 8, 9, 30), datetime(2026, 6, 8, 10, 30)))  # False
```

`can_add(span)` — предикат-двойник: в `FORBID` он истинен тогда и только тогда, когда
`with_span(span)` не бросит `ConflictError`.

## Иммутабельные трансформации

Все трансформации возвращают **новый** `Schedule` с той же политикой; исходный не
меняется (иммутабельность, ADR-002):

| Метод | Действие |
|---|---|
| `with_span(span)` | добавить один span (в `FORBID` — с проверкой) |
| `with_spans(spans)` | добавить пакет; в `FORBID` — атомарно, всё-или-ничего |
| `without(span)` | удалить **все** вхождения, равные `span` (§17.1) |
| `filter(predicate)` | оставить span'ы, для которых предикат истинен |

```python
backend = s.filter(lambda sp: sp.data == "standup")   # запрос по метаданным
bigger  = s.with_span(Span(datetime(2026, 6, 8, 16), datetime(2026, 6, 8, 17), "review"))
```

## Запросы

- **`at(t)`** — все span'ы, содержащие точку `t` (`start <= t < end`); при перекрытии
  возвращаются все совпавшие, поэтому конфликт виден как данные.
- **`overlapping(start, end)`** — span'ы, пересекающие диапазон `[start, end)`.

```python
[sp.data for sp in s.at(datetime(2026, 6, 8, 9, 30))]
[sp.data for sp in s.overlapping(datetime(2026, 6, 8, 9), datetime(2026, 6, 8, 12))]
```

Оба запроса сужают кандидатов бинарным поиском по началам (`bisect`, ADR-007).

## Анализ: конфликты, занятость, свободные окна

Три проекции над расписанием — заметающая прямая за O(n log n) (ADR-007):

- **`conflicts()`** — все пары пересекающихся span'ов; смежные не конфликтуют.
- **`busy(data_reducer=None)`** — слияние пересекающихся **и смежных** интервалов в
  непересекающиеся блоки занятости. Без reducer'а метаданные отброшены
  (`Schedule[None]`); с reducer'ом слитые блоки комбинируются, одиночные сохраняют своё.
- **`free_slots(within, min_duration=None)`** — дополнение занятости внутри окна
  `within`; порог `min_duration` **включителен**, окна обрезаются по границам окна.

```python
s.conflicts()                                   # [(earlier, later), ...]
s.is_conflict_free()                            # bool
s.busy()                                        # Schedule[None] блоков занятости
s.free_slots((datetime(2026, 6, 8, 9), datetime(2026, 6, 8, 18)))   # [Span[None], ...]
```

При `min_duration=None` свободные окна и обрезанная занятость образуют партицию окна:
`free_slots ∪ (busy ∩ within) = within`.

## Отношения Аллена

`Span.relation(other)` возвращает ровно одно из 13 [отношений
Аллена](reference/relations.md) — формальный словарь взаимного расположения интервалов.
`overlaps` истинно ровно для девяти из них (все, кроме `BEFORE`, `MEETS`, `MET_BY`,
`AFTER`).

```python
from chronoset import AllenRelation

a = Span(datetime(2026, 6, 8, 9),  datetime(2026, 6, 8, 11))
b = Span(datetime(2026, 6, 8, 10), datetime(2026, 6, 8, 12))
a.relation(b)           # AllenRelation.OVERLAPS
a.relation(b).inverse   # AllenRelation.OVERLAPPED_BY == b.relation(a)
```

## Сериализация

`Schedule.to_json()`/`from_json()` дают round-trip без потерь для JSON-точных
метаданных (§8). Политика сохраняется отдельным полем, awareness времён — тоже.

```python
raw = s.to_json(indent=2)
s == Schedule.from_json(raw)     # True для JSON-точных data
```

Для не-JSON-точных `data` (кортежи, `datetime`, `set`, dataclass) передайте парные
`data_encoder`/`data_decoder`. Подробности — на страницах
[«Таймзоны и DST»](timezones.md) и в [референсе](reference/serialization.md).

## Дальше

- [Таймзоны и DST](timezones.md) — правила naive/aware и корректность переходов.
- [Повторения](recurrence.md) — RRULE → `Schedule` (extra `[recurrence]`).
- [API-референс](reference/index.md) — полные сигнатуры и контракты.
