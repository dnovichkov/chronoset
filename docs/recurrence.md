# Повторения (extra `[recurrence]`)

Модуль `chronoset.recurrence` превращает **точки** повторения (RFC 5545 RRULE) в
**интервалы** `Span` с длительностью и метаданными — то, чего `dateutil.rrule` сам не
делает (§9, ADR-006). Это фича-дифференциатор V1.0.

## Установка

```console
pip install chronoset[recurrence]
```

`python-dateutil` — зависимость **extra** `[recurrence]`, не ядра (§5). Импорт
`dateutil` — **ленивый**, внутри `expand`: сам модуль `chronoset.recurrence`
импортируется без dateutil, но вызов `expand` без установленного extra поднимает
`RecurrenceError` с подсказкой `pip install chronoset[recurrence]`. Ядро от dateutil не
зависит вообще.

## `expand`

```python
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from chronoset.recurrence import expand

ams = ZoneInfo("Europe/Amsterdam")
window = (datetime(2026, 6, 8, tzinfo=ams), datetime(2026, 6, 22, tzinfo=ams))

s = expand(
    "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
    dtstart=datetime(2026, 6, 8, 9, tzinfo=ams),
    duration=timedelta(hours=1),
    data={"label": "Standup"},
    within=window,
)   # -> Schedule[dict]: по одному Span 09:00–10:00 локального на каждый будний день
```

Каждая точка правила материализуется в `Span[start, start + duration)` с общими
метаданными `data`. Полный референс сигнатуры — [здесь](reference/recurrence.md).

## Обязательная граница материализации

Разворачивание бесконечного правила требует предела — иначе материализация не
завершилась бы. Границу задаёт **одно из**:

- `within=(start, end)` — окно материализации (приоритетно);
- `count=N` — число вхождений от `dtstart`;
- собственная граница правила — `COUNT=`/`UNTIL=` в самой RRULE.

Бесконечное правило без предела → `RecurrenceError` (§9).

## Семантика окна `within` — по пересечению

Вхождение попадает в результат, если его интервал `[start, start + duration)`
**пересекает** окно `within` — включая вхождения, **начавшиеся до окна** и
заканчивающиеся внутри него (§9, §18 №13). Это семантика занятости: `free_slots` по
результату `expand` не покажет ложно свободное время из-за брони, начавшейся до окна.

- «По точке старта» при необходимости выражается фильтром:
  `s.filter(lambda sp: sp.start >= window[0])`.
- Вхождения по границам окна **не обрезаются** (опция `clip` отложена в V1.x).

## Политика результата

Повторения могут порождать пересекающиеся вхождения (например, `FREQ=HOURLY` при
`duration=2h`), поэтому по умолчанию результат — `Schedule` с `policy=ALLOW`.
`policy=FORBID` запрашивает бесконфликтный результат: пересечение вхождений →
`ConflictError` (инвариант проверяет конструктор `Schedule`, ADR-009).

```python
from chronoset import ConflictPolicy

expand("FREQ=HOURLY", dtstart=..., duration=timedelta(hours=2),
       count=3, policy=ConflictPolicy.FORBID)
# -> ConflictError: вхождения перекрываются
```

## EXDATE / RDATE

Помимо строки RRULE, `expand` принимает готовый `dateutil.rrule.rrule` или
`rruleset` — последний несёт исключения (`EXDATE`) и добавочные даты (`RDATE`),
которые учитывает сам `dateutil`.

```python
from dateutil.rrule import rrule, rruleset, DAILY, WEEKLY

rs = rruleset()
rs.rrule(rrule(WEEKLY, byweekday=range(5), dtstart=datetime(2026, 6, 8, 9, tzinfo=ams)))
rs.exdate(datetime(2026, 6, 10, 9, tzinfo=ams))   # выходной в среду
s = expand(rs, dtstart=datetime(2026, 6, 8, 9, tzinfo=ams),
           duration=timedelta(hours=1), within=window)
```

## DST-корректность

`expand` разворачивает по **настенному** времени в зоне `dtstart`: «09:00 ежедневно»
сохраняет настенные 09:00 через переход, смещение меняется само (CET ↔ CEST).
Абсолютная длительность вхождения, пересекающего переход, отличается от `duration`, а
настенная — всегда ровно `duration` (§10.3). Правила таймзон и примеры переходов — на
странице [«Таймзоны и DST»](timezones.md).
