# Таймзоны и DST

`chronoset` работает и с naive, и с aware `datetime`, но с чёткими правилами (§10,
ADR-005). Рекомендация — **aware-время** через `zoneinfo`: только оно корректно
переживает переходы летнего времени (DST).

## Правило 1. Согласованность внутри `Schedule`

В пределах одного `Schedule` все `datetime` либо **все naive**, либо **все aware**.
Смешение — ошибка `TimezoneMismatchError` (§17.6): это защита от «голого»
`TypeError: can't compare offset-naive and offset-aware`, который иначе всплыл бы
где-нибудь в глубине сравнения.

```python
from datetime import datetime
from zoneinfo import ZoneInfo
from chronoset import Schedule, Span, TimezoneMismatchError

ams = ZoneInfo("Europe/Amsterdam")

Schedule([
    Span(datetime(2026, 6, 8, 9, tzinfo=ams), datetime(2026, 6, 8, 10, tzinfo=ams)),
    Span(datetime(2026, 6, 8, 11), datetime(2026, 6, 8, 12)),   # naive!
])
# -> TimezoneMismatchError
```

Та же проверка распространяется на **аргументы** запросов и трансформаций: `at(t)`,
`overlapping(start, end)`, `free_slots(within=...)`, `with_span`/`with_spans`/`can_add`
при несовпадении awareness аргумента с режимом расписания бросают `TimezoneMismatchError`,
а не `TypeError`. Предикат `can_add(span)` сверяет awareness в **обоих** режимах — иначе
в `ALLOW` он вернул бы `True`, а последующий `with_span(span)` всё равно бросил бы
`TimezoneMismatchError`; предикат обязан совпадать с `with_span`. У пустого расписания
режим ещё не зафиксирован — его устанавливает первый добавленный span.

`expand(...)` из recurrence-слоя держит тот же контракт: окно `within` обязано совпадать
по awareness с `dtstart` (вхождения разворачиваются в зоне `dtstart`), иначе —
`TimezoneMismatchError`, а не «голый» `TypeError` из `dateutil`.

На уровне отдельного `Span` действует то же: `start` и `end` должны быть оба naive
или оба aware, иначе `TimezoneMismatchError` при создании.

## Правило 2. Сравнение — по моменту

Разные IANA-зоны среди aware-span'ов **допускаются**: сравнение идёт по абсолютному
моменту времени. Расписание с событиями в Амстердаме и Токио корректно, пока все они
aware.

```python
tokyo = ZoneInfo("Asia/Tokyo")
Schedule([
    Span(datetime(2026, 6, 8, 9, tzinfo=ams),   datetime(2026, 6, 8, 10, tzinfo=ams)),
    Span(datetime(2026, 6, 8, 18, tzinfo=tokyo), datetime(2026, 6, 8, 19, tzinfo=tokyo)),
])   # ок: разные зоны, но обе aware
```

## Правило 3. Повторения — по настенному времени

`expand` разворачивает правило в зоне `dtstart`, поэтому «09:00 ежедневно» сохраняет
**настенные** 09:00 через переход DST, а смещение меняется само (CET ↔ CEST). Конец
вхождения — `end = start + duration` **настенной арифметикой в зоне события**:

- настенная длительность всегда ровно `duration`;
- но если само вхождение **пересекает переход** (например, старт 01:30 и
  `duration=2h` при весеннем переходе в 02:00), его **абсолютная** длительность
  отличается от `duration`. Это зафиксированное поведение (§10.3).

Подробности и примеры — на странице [«Повторения»](recurrence.md).

## Правило 4. Никакой наивной арифметики дней

Над aware-датой `+ timedelta(days=1)` на весеннем переходе даёт реальные **23 часа**,
а не «тот же час следующего дня». Поэтому сдвиги «по дням/неделям» внутри `chronoset`
делаются **только** через recurrence-слой (настенная семантика), а не ручным сложением
`timedelta`.

## Практические рекомендации

- Предпочитайте aware-время (`zoneinfo`) — оно единственно корректно на переходах DST.
- Держите одно расписание однородным по awareness; не смешивайте источники.
- Для «следующего дня/недели» используйте [`expand`](recurrence.md), а не
  `+ timedelta(days=...)`.
- На Windows для `zoneinfo` может потребоваться пакет `tzdata` (входит в extra `dev`).

DST-корректность закреплена тестами на весеннем и осеннем переходах Europe/Amsterdam
(§12.2); граничные DST-кейсы — обязательная часть набора.
