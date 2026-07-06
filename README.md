# chronoset

**Типобезопасные расписания на Python: интервалы времени с метаданными —
конфликты, занятость, свободные окна, повторения.**

*A typed Python library for time intervals with metadata — conflicts, free/busy,
free-slot finding, recurrence.*

[![Docs](https://img.shields.io/badge/docs-mkdocs-blue)](https://dnovichkov.github.io/chronoset)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

---

> ### ⚠️ Это НЕ планировщик задач
>
> `chronoset` **не запускает код по времени** (для этого есть APScheduler, Celery,
> `schedule`) и **не оптимизирует назначения** (для этого есть OR-Tools). Библиотека
> представляет **набор интервалов времени с метаданными** и отвечает на вопросы о
> пересечениях, занятости и свободном времени. Интервалы — это данные, а не запуск кода.

---

## Что это

`chronoset` решает один повторяющийся класс задач: представить набор временны́х
интервалов сущности с произвольными метаданными и отвечать на вопросы о пересечениях,
занятости и свободном времени. По отдельности это уже существует (алгебра — `portion`,
метаданные и конфликты — `intervaltree`, повторения — `dateutil.rrule`, табличные
запросы — `pandas`), но **вместе за одним эргономичным типобезопасным API — нигде**.
`chronoset` собирает именно эту связку, с двумя уникальными слоями: поиск свободных
окон как операция первого класса и корректная работа с таймзонами/DST.

**Главный принцип дизайна:** расписание хранит интервалы как **мультимножество** —
каждая бронь остаётся отдельным объектом со своими метаданными, перекрытия не сливаются
молча. Алгебра множеств (слияние, свободные окна) — это **отдельные операции-проекции**,
а не способ хранения. Так получаются и идентичность броней (для метаданных и конфликтов),
и алгебра (для свободных окон) одновременно.

**Целевой пользователь** — разработчик систем планирования (бронирование ресурсов,
смены, календарные события, производственные окна), которому нужны интервалы-как-данные,
а не запуск кода.

## Семь операций ядра

| Операция | Назначение |
|---|---|
| `conflicts` | все пары пересекающихся интервалов |
| `busy` | слияние занятости в непересекающиеся блоки |
| `free_slots` | поиск свободных окон (с порогом `min_duration`) |
| `at` | запрос по точке времени (все интервалы, содержащие точку) |
| `overlapping` | запрос по диапазону (пересекающие интервалы) |
| `filter` | запрос по метаданным (предикат над `data`) |
| `relation` | отношение Аллена между парой интервалов (одно из 13) |

## Установка

```console
pip install chronoset                  # ядро (stdlib + typing_extensions)
pip install chronoset[recurrence]      # + повторения (RRULE) поверх python-dateutil
```

Требуется Python ≥ 3.10. Ядро тянет единственную зависимость `typing_extensions`
(PEP 696); модуль повторений (`chronoset.recurrence`) — опциональный extra
`[recurrence]` с ленивым импортом `python-dateutil`. Пакет поставляется типизированным
(`py.typed`, PEP 561) и проверяется `mypy --strict`.

## Quickstart

Сценарий переговорки — одно расписание, семь операций (политика по умолчанию `ALLOW`:
пересечения допустимы и видны как данные):

```python
from datetime import datetime, timedelta
from chronoset import Schedule, Span

def dt(hour, minute=0):
    return datetime(2026, 6, 8, hour, minute)

s = Schedule([
    Span(dt(9),     dt(10), {"label": "Standup",       "team": "backend"}),
    Span(dt(9, 30), dt(11), {"label": "Design review", "team": "frontend"}),
    Span(dt(14),    dt(15), {"label": "1:1",           "team": "backend"}),
])

# Конфликты — пересекающиеся пары (Standup × Design review):
[(a.data["label"], b.data["label"]) for a, b in s.conflicts()]
# [('Standup', 'Design review')]

# Свободные окна внутри [09,18) с порогом 30 минут:
[(f.start.hour, f.end.hour) for f in s.free_slots((dt(9), dt(18)), timedelta(minutes=30))]
# [(11, 14), (15, 18)]

# Запрос по точке — оба пересекающихся события в 09:45:
[sp.data["label"] for sp in s.at(dt(9, 45))]
# ['Standup', 'Design review']

# Запрос по метаданным — только команда backend:
[sp.data["label"] for sp in s.filter(lambda sp: sp.data["team"] == "backend")]
# ['Standup', '1:1']
```

То же расписание в строгом режиме — пересечение отклоняется по построению:

```python
from chronoset import ConflictPolicy, ConflictError

room = Schedule([Span(dt(9), dt(10), {"label": "Standup"})], policy=ConflictPolicy.FORBID)

room.can_add(Span(dt(10), dt(11), {"label": "Sync"}))     # True — смежный, не пересекается
room2 = room.with_span(Span(dt(10), dt(11), {"label": "Sync"}))   # ок, новый Schedule

room.can_add(Span(dt(9, 30), dt(10, 30), {"label": "Review"}))    # False — пересекается
room.with_span(Span(dt(9, 30), dt(10, 30), {"label": "Review"}))  # -> ConflictError (room не изменён)
```

Повторения (extra `[recurrence]`) — RRULE в `Schedule`, DST-корректно (настенное время):

```python
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from chronoset.recurrence import expand

ams = ZoneInfo("Europe/Amsterdam")
standup = expand(
    "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
    dtstart=datetime(2026, 6, 8, 9, tzinfo=ams),
    duration=timedelta(hours=1),
    data={"label": "Standup"},
    within=(datetime(2026, 6, 8, tzinfo=ams), datetime(2026, 6, 22, tzinfo=ams)),
)   # -> Schedule[dict]: по одному Span 09:00–10:00 локального на каждый будний день
```

## Ключевые свойства

- **Полуоткрытые интервалы** `[start, end)` — смежные `[09,10)` и `[10,11)` не
  конфликтуют (нет двойного учёта на стыках).
- **Иммутабельность** — `Span` и `Schedule` неизменяемы; трансформации возвращают
  новый объект (потокобезопасность, предсказуемость).
- **Таймзоны и DST** — tz-aware время; запрет смешения naive/aware в одном расписании;
  повторения разворачиваются по настенному времени в зоне события.
- **JSON round-trip** — `Schedule.to_json`/`from_json` без потерь для JSON-точных
  метаданных (или через парные `data_encoder`/`data_decoder`).
- **Отношения Аллена** — все 13 качественно различных взаимных положений интервалов.

## Сравнение с альтернативами

`chronoset` не заменяет, а собирает связку из того, что раньше жило по частям:

| Библиотека | Что даёт | Чего не хватает для расписаний |
|---|---|---|
| [`portion`](https://github.com/AlexandreDecan/portion) | алгебра интервалов (объединение/пересечение) | нет метаданных-как-идентичности, нет tz/DST, нет свободных окон первого класса |
| [`intervaltree`](https://github.com/chaimleib/intervaltree) | быстрый индекс интервалов + данные | нет tz/DST, нет повторений, нет типобезопасного API расписаний |
| [`dateutil.rrule`](https://dateutil.readthedocs.io/en/stable/rrule.html) | повторения (RFC 5545) | выдаёт **точки**, а не интервалы; нет коллекции, конфликтов, занятости |
| [`pandas`](https://pandas.pydata.org/docs/reference/api/pandas.IntervalIndex.html) `IntervalIndex` | табличные интервальные запросы | тяжёлая зависимость; нет доменной модели расписаний, конфликтов и свободных окон |

Развёрнутое сравнение с конкурентами и обоснование дизайна — в [спецификации](docs/spec/chronoset-v1.md) (§1); руководство и API-референс — в [документации](https://dnovichkov.github.io/chronoset).

## Стабильность (политика pre-1.0)

Проект следует **SemVer**; старт — `0.1.0`. До версии `1.0.0` публичный API может
меняться: **ломающие изменения повышают minor-версию** (`0.x` → `0.(x+1)`), новые
возможности и исправления — patch. Чтобы получать только patch-обновления и не ловить
ломающие релизы, закрепляйте minor-версию — `chronoset~=0.1.0` (эквивалент `==0.1.*`;
`~=0.1` **не** годится: он допускает `0.2.0` и выше), пока не выйдет `1.0.0`. Отложенное в V1.x/V2 (pandas-интероп, iCal,
интервальное дерево, рабочие часы, мутабельный `Builder`) — см. дорожную карту в
[спецификации](docs/spec/chronoset-v1.md).

## Документация

Полное руководство, API-референс, страницы по таймзонам/DST и повторениям:
**[dnovichkov.github.io/chronoset](https://dnovichkov.github.io/chronoset)**.

## Лицензия

[MIT](LICENSE) © Dmitriy Novichkov.
