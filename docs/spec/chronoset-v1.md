# Техническая спецификация V1: `chronoset` — библиотека расписаний на Python

> **Статус:** V1 — все решения зафиксированы, открытых вопросов нет (журнал §18). Семантика граничных случаев — §17. Версия документа: 0.9.
> **Имя:** `chronoset` (зафиксировано; свободно на PyPI на момент проверки). Приставка «chrono-» однозначно сигнализирует о времени.
> **Что это:** предметно-независимая библиотека для работы с расписаниями, где расписание — набор временны́х интервалов сущности с произвольными метаданными.
> **Что это НЕ:** не планировщик задач (не запускает код по времени — это APScheduler/Celery/`schedule`), не solver ограничений (не оптимизирует назначения — это OR-Tools).

---

## 1. Обзор и позиционирование

`chronoset` решает один повторяющийся класс задач: **представить набор интервалов с метаданными и отвечать на вопросы о пересечениях, занятости и свободном времени**. Разбор конкурентов показал, что по отдельности всё это существует (алгебра — `portion`, метаданные и конфликты — `intervaltree`, повторения — `dateutil.rrule`, табличные запросы — `pandas`), но **вместе за одним эргономичным типобезопасным API — нигде**. `chronoset` собирает именно эту связку, с двумя по-настоящему уникальными слоями: поиск свободных окон как операция первого класса и корректная работа с таймзонами/DST.

**Целевой пользователь** — разработчик систем планирования (бронирование ресурсов, смены, календарные события, производственные окна), которому нужны интервалы-как-данные, а не запуск кода.

**Главный принцип дизайна** (из разбора двух «лагерей»): `chronoset` хранит интервалы как **мультимножество** — каждая бронь остаётся отдельным объектом со своими метаданными, перекрытия не сливаются молча. Алгебра множеств (слияние, свободные окна) — это **отдельные операции-проекции**, а не способ хранения. Так мы получаем и идентичность броней (для метаданных и конфликтов), и алгебру (для свободных окон) одновременно.

**README-дисциплина:** первый экран README обязан содержать дисклеймер «это не планировщик задач» и таблицу из семи операций — иначе библиотеку найдут не те и поставят не за тем. Рабочий тэглайн: *«Типобезопасные расписания на Python: интервалы времени с метаданными — конфликты, занятость, свободные окна, повторения»* (EN: *«A typed Python library for time intervals with metadata — conflicts, free/busy, free-slot finding, recurrence»*).

---

## 2. Цели V1 и явные не-цели

Scope-дисциплина: ядро минимально и без тяжёлых зависимостей; всё «вширь» — отложено.

| В V1.0 (ядро + extra `[recurrence]`) | Отложено (V1.x / V2) |
|---|---|
| `Span[T]` — иммутабельный интервал с типизированными метаданными | Дженерик по типу позиции (числа, а не только `datetime`) |
| `Schedule[T]` — иммутабельная коллекция (хранит перекрытия) | Мутабельный `Builder` для массовой сборки |
| Перекрытие, конфликты (пары) | Кластеризация конфликтов (группы, а не пары) |
| Слияние/занятость (`busy`) | Индекс на интервальном дереве (O(log n + k) на больших объёмах) |
| Свободные окна (`free_slots`) с `min_duration` | Свободные окна с учётом рабочих часов/праздников (workalendar) |
| Запросы: по точке, по диапазону, по метаданным (`filter`) | Интероп с pandas `IntervalIndex` |
| Отношения Аллена (`relation`) | Импорт/экспорт iCal (RFC 5545 VEVENT) |
| Таймзоны: tz-aware время, запрет смешения naive/aware | Мгновенные интервалы (нулевая длительность) |
| Сериализация JSON (round-trip) | Привязка RRULE к существующему `Schedule` целиком |
| Повторения: RRULE → `Schedule` (extra `[recurrence]`, DST-корректно) | Асинхронные/потоковые источники интервалов |

**Явные не-цели V1 (повторно, чтобы не было соблазна):** запуск кода по расписанию; оптимизация назначений; UI/визуализация; персистентность/БД; сетевые источники.

---

## 3. Имя проекта и публикация

Слово «schedule/scheduler» в имени брать нельзя (коллизия с планировщиками задач, потеря находимости). Из свободных кандидатов выбран `chronoset` — приставка «chrono-» (хронология, хронометр, `std::chrono`) однозначно читается как время, имя отличительное и домен-независимое, без багажа «period = длительность». Проверка PyPI (июнь 2026):

| Имя | PyPI | Комментарий |
|---|---|---|
| **`chronoset`** | свободно ✅ | **выбрано**: «chrono» = время, брендируемо, без семантических ловушек |
| `periodset` | свободно ✅ | хорошая альтернатива, но `period` в Java/.NET = длительность |
| `spanset` | свободно ✅ | короткое, но «span» слабее сигналит про время |
| `freebusy` / `timeslots` / `slotset` | свободно ✅ | описательно, но уже по смыслу (уклон в календарь/слоты) |
| `intervalset` / `timegrid` / `timespan` / `timeline` | занято ❌ | — |

**Публикация:** `pip install chronoset` → `import chronoset`. Имена классов с именем пакета совпадать не обязаны (ср. `dateutil`→`rrule`): интервал — `Span`, коллекция — `Schedule` (см. §7).

**Репозиторий:** `https://github.com/dnovichkov/chronoset` (публичный; на момент фиксации — пустой, заполняется на Э0). Документация (GitHub Pages): `https://dnovichkov.github.io/chronoset`. Адрес входит в `[project.urls]` (§14), привязку Trusted Publishing (§13) и конфигурацию MkDocs (§15).

---

## 4. Терминология и модель данных

- **Span** (интервал) — полуоткрытый промежуток `[start, end)` с привязанными метаданными `data: T`. Инвариант: `end > start`, таймзоны `start` и `end` согласованы.
- **Schedule** (расписание) — упорядоченная иммутабельная коллекция `Span[T]`. Может содержать пересекающиеся интервалы (это нормальное состояние, а не ошибка).
- **Conflict** (конфликт) — два `Span`, чьё пересечение имеет положительную длину. Смежные `[09,10)` и `[10,11)` **не** конфликтуют (полуоткрытость).
- **Политика конфликтов** (`ConflictPolicy`) — режим `Schedule`: `ALLOW` (пересечения разрешены, мультимножество — **по умолчанию**) или `FORBID` (бесконфликтное расписание: добавление пересекающегося слота отклоняется). Задаётся при создании и неизменна (§7.2, ADR-009).
- **Busy** (занятость) — проекция расписания на множество непересекающихся интервалов (слияние перекрытий).
- **Free slot** (свободное окно) — промежуток внутри заданных границ, не покрытый занятостью.
- **Отношения Аллена** — 13 взаимоисключающих бинарных отношений между интервалами; формальный словарь для запросов и тестов.

---

## 5. Архитектура и модули

Принцип: **минимальное ядро** — stdlib (`datetime`, `zoneinfo`, `json`) плюс единственная зависимость `typing_extensions` (PEP 696, см. ADR-010) — для быстрых и простых юнит-тестов. Всё остальное, что тянет зависимости, — в опциональные extra-модули.

```
src/chronoset/
├── __init__.py          # публичный фасад: Span, Schedule, ConflictPolicy, AllenRelation, исключения
├── span.py              # Span[T]  (stdlib only)
├── schedule.py          # Schedule[T]  (stdlib only)
├── relations.py         # AllenRelation + вычисление  (stdlib only)
├── algorithms.py        # sweep-line: merge, conflicts, free_slots  (stdlib only)
├── serialization.py     # JSON round-trip  (stdlib only)
├── recurrence.py        # RRULE -> Schedule   [extra: recurrence -> python-dateutil]
├── py.typed             # маркер типизации (PEP 561)
└── exceptions.py
```

`recurrence.py` импортируется лениво и падает с понятной ошибкой, если `python-dateutil` не установлен (`pip install chronoset[recurrence]`). Ядро от наличия dateutil не зависит вообще.

Архитектурные решения фиксируются как ADR в `docs/adr/` — это обязательная практика, детали и гейт см. в §13.

---

## 6. Ключевые проектные решения (ADR)

**ADR-001. Полуоткрытые интервалы `[start, end)`, замкнутость не настраивается.**
Совпадает с `intervaltree`, Luxon, `threeten-extra`, pandas (`closed='left'`). Избегает двойного учёта на стыках: соседние `[09,10)` и `[10,11)` не пересекаются. В V1 единственная семантика замкнутости — меньше багов и проще API. Настраиваемая замкнутость (как в `portion`) сознательно отклонена.

**ADR-002. Иммутабельность; `Schedule` строго иммутабелен.**
`Span` — frozen dataclass (`frozen=True, slots=True`). `Schedule` иммутабелен: `with_span`/`without`/`filter` возвращают новый `Schedule`. Плюсы: потокобезопасность, предсказуемость, хешируемость при хешируемых метаданных (§17.2), стиль Luxon. Мутабельный `Builder` для массовой сборки — отложен (если упрётся производительность вставок).

**ADR-003. В V1 позиция — только `datetime`.**
`Span` дженерик **только по метаданным** (`Span[T]`), но `start`/`end` строго `datetime`. Причина: ценность библиотеки — «расписания времени», а tz/recurrence по своей природе datetime-специфичны. Дженерик по типу позиции (числа, `date`) — преждевременная абстракция, отложена в V2.

**ADR-004. Мультимножество, а не множество.**
Перекрытия хранятся, не сливаются (вывод из разбора `IntervalDict`, где перекрытие молча перезаписывалось). Слияние — отдельная операция `busy()`.

**ADR-005. Стратегия таймзон.**
Внутри одного `Schedule` все `datetime` единообразны: либо все naive, либо все aware. Смешение → `TimezoneMismatchError`. Рекомендуется aware (`zoneinfo`). Сравнения — по моменту времени. Разворачивание повторений — по настенному времени в зоне события (DST-корректно, см. §10). Хелпер локализации naive→aware — отложен.

**ADR-006. Повторения — опциональный extra, в составе релиза V1.0.**
RRULE — это RFC 5545; переизобретать нельзя, оборачиваем `dateutil.rrule`. Чтобы ядро осталось без зависимостей, модуль `recurrence` выделен в extra `[recurrence]`. Фича-дифференциатор остаётся в V1.

**ADR-007. Алгоритмы: sorted + sweep-line, без O(n²); интервальное дерево отложено.**
Хранение — список, отсортированный по ключу `(start, end)` (§17.4). Конфликты, слияние и свободные окна — заметающей прямой за O(n log n). Запрос по точке/диапазону — `bisect` по началам (O(log n) на поиск кандидатов; в худшем случае при сильном перекрытии — линейно). Индекс на интервальном дереве для гарантированного O(log n + k) — оптимизация V2, под реальные большие объёмы. Для типичных расписаний (сотни–тысячи интервалов) текущего достаточно.

**ADR-008. Лицензия — MIT.**
Решено: **MIT**. Пермиссивная лицензия, минимум трений и максимум корпоративного внедрения; в разборе видно, что копилефт LGPLv3 у `portion` коррелирует с отставанием по загрузкам от Apache-2.0 `intervaltree`.

**ADR-009. Политика конфликтов на уровне `Schedule`.**
`Schedule` создаётся с политикой `ConflictPolicy`: `ALLOW` (по умолчанию) — пересечения разрешены (мультимножество, как в ADR-004); `FORBID` — бесконфликтное расписание, где пересечения невозможны по построению. Политика — атрибут экземпляра, фиксируется при создании и сохраняется во всех трансформациях (иммутабельность, ADR-002). В режиме `FORBID` инвариант «нет пересечений» проверяется и при конструировании (пересечения во входных данных → `ConflictError`), и при добавлении (`with_span`/`with_spans` отклоняют пересекающийся слот). Удаление (`without`) от политики не зависит — оно не может создать конфликт. По умолчанию `ALLOW`, потому что библиотека домен-независима и пересечения — нормальное состояние (§1, §4), а строгий режим — осознанный opt-in (например, неделимый ресурс). ADR-009 не отменяет ADR-004: модель хранения остаётся мультимножеством-списком, поверх неё добавляется ограничение-инвариант.

**ADR-010. `typing_extensions` — единственная зависимость ядра.**
Решение №7 журнала (`data: T = None`, любой тип) в сочетании с `mypy --strict` и минимумом Python 3.10 требует TypeVar с default (PEP 696): `T = TypeVar("T", default=None)` даёт корректный вывод `Span(s, e) → Span[None]` и `Span(s, e, "x") → Span[str]`. В stdlib PEP 696 появился только в 3.13, поэтому на 3.10–3.12 нужен `typing_extensions` (нужен в рантайме — `TypeVar` из stdlib 3.10 не принимает `default`). Пакет повсеместен и не имеет транзитивных зависимостей, так что принцип «лёгкого ядра» сохраняется. Деталь реализации: дефолтное значение поля оформляется точечным `cast(T, None)` — типобезопасность для вызывающего кода обеспечивает именно default у TypeVar, а не присваивание. Пересмотр: при поднятии минимальной версии Python до ≥3.13 зависимость снимается, ADR помечается `Superseded`.

---

## 7. Публичный API

API ниже — **дизайн**, не готовый код. Сигнатуры под Python 3.10+ (`Generic[T]`/`TypeVar` для совместимости 3.10–3.11; на 3.12+ внутренне можно перейти на PEP 695). Точная семантика равенства, хеша, порядка и отношений Аллена — в §17.

### 7.1 `Span[T]`

```python
T = TypeVar("T", default=None)          # PEP 696 (typing_extensions, ADR-010)

@dataclass(frozen=True, slots=True)
class Span(Generic[T]):
    start: datetime
    end: datetime
    data: T = None                      # метаданные; любой тип; по умолчанию None

    # инвариант проверяется в __post_init__: end > start, tz согласованы

    @property
    def duration(self) -> timedelta: ...

    def overlaps(self, other: Span[Any]) -> bool: ...           # положительное пересечение
    def contains_point(self, t: datetime) -> bool: ...          # start <= t < end
    def abuts(self, other: Span[Any]) -> bool: ...              # стык без пересечения
    def intersection(self, other: Span[Any]) -> Span[None] | None: ...
    def relation(self, other: Span[Any]) -> AllenRelation: ...  # одно из 13 отношений
    def with_data(self, data: U) -> Span[U]: ...               # копия с новыми метаданными

    def to_dict(self, data_encoder: Callable[[T], Any] | None = None) -> dict: ...
    @classmethod
    def from_dict(cls, d: dict, data_decoder: Callable[[Any], T] | None = None) -> Span[T]: ...
```

### 7.2 `Schedule[T]`

```python
class ConflictPolicy(Enum):
    ALLOW = "allow"     # пересечения разрешены (мультимножество) — по умолчанию
    FORBID = "forbid"   # бесконфликтное расписание: пересекающийся слот отклоняется

class Schedule(Generic[T]):
    def __init__(
        self,
        spans: Iterable[Span[T]] = (),
        *,
        policy: ConflictPolicy = ConflictPolicy.ALLOW,
    ) -> None: ...   # sorted по (start, end); при FORBID пересечения во входе → ConflictError

    @property
    def policy(self) -> ConflictPolicy: ...

    # --- трансформации (возвращают новый Schedule с той же policy) ---
    def with_span(self, span: Span[T]) -> Schedule[T]: ...              # FORBID: пересечение → ConflictError
    def with_spans(self, spans: Iterable[Span[T]]) -> Schedule[T]: ...  # FORBID: всё-или-ничего
    def without(self, span: Span[T]) -> Schedule[T]: ...               # удаляет все равные (§17.1); от policy не зависит
    def filter(self, predicate: Callable[[Span[T]], bool]) -> Schedule[T]: ...   # запрос по метаданным
    def can_add(self, span: Span[T]) -> bool: ...                      # FORBID: поместится без пересечения? ALLOW: True

    # --- доступ / итерация ---
    def __iter__(self) -> Iterator[Span[T]]: ...
    def __len__(self) -> int: ...
    def __getitem__(self, i: int) -> Span[T]: ...
    def bounds(self) -> tuple[datetime, datetime] | None: ...         # (мин start, макс end) или None

    # --- запросы ---
    def at(self, t: datetime) -> list[Span[T]]: ...                  # ВСЕ интервалы, содержащие точку
    def overlapping(self, start: datetime, end: datetime) -> list[Span[T]]: ...  # пересекающие диапазон

    # --- анализ ---
    def conflicts(self) -> list[tuple[Span[T], Span[T]]]: ...        # все пересекающиеся пары
    def is_conflict_free(self) -> bool: ...
    def busy(self, data_reducer: Callable[[T, T], T] | None = None) -> Schedule[T] | Schedule[None]: ...
    #   без reducer'а  -> Schedule[None]: метаданные отброшены у ВСЕХ span'ов (и слитых, и одиночных)
    #   с reducer'ом   -> Schedule[T]: у слитых data комбинируются reducer'ом, одиночные сохраняют свои
    #   policy результата наследуется от исходного Schedule
    def free_slots(
        self,
        within: tuple[datetime, datetime],
        min_duration: timedelta | None = None,
    ) -> list[Span[None]]: ...

    # --- сериализация ---
    def to_json(self, *, data_encoder: Callable[[T], Any] | None = None, indent: int | None = None) -> str: ...
    @classmethod
    def from_json(cls, s: str, *, data_decoder: Callable[[Any], T] | None = None) -> Schedule[T]: ...
```

### 7.3 `AllenRelation`

```python
class AllenRelation(Enum):
    BEFORE = "before"; MEETS = "meets"; OVERLAPS = "overlaps"
    STARTS = "starts"; DURING = "during"; FINISHES = "finishes"; EQUALS = "equals"
    FINISHED_BY = "finished_by"; CONTAINS = "contains"; STARTED_BY = "started_by"
    OVERLAPPED_BY = "overlapped_by"; MET_BY = "met_by"; AFTER = "after"

    @property
    def inverse(self) -> "AllenRelation": ...
```

### 7.4 Целевой пользовательский код (acceptance-пример)

```python
from chronoset import Schedule, Span
from datetime import datetime, timedelta

def dt(h, m=0): return datetime(2026, 6, 8, h, m)

s = Schedule([                                       # политика по умолчанию ALLOW — конфликт допустим
    Span(dt(9),    dt(10), {"label": "Standup",       "team": "backend"}),
    Span(dt(9, 30), dt(11), {"label": "Design review", "team": "frontend"}),
    Span(dt(14),   dt(15), {"label": "1:1",           "team": "backend"}),
])

s.conflicts()
# [(Span[09:00–10:00 Standup], Span[09:30–11:00 Design review])]

s.free_slots((dt(9), dt(18)), min_duration=timedelta(minutes=30))
# [Span[11:00–14:00], Span[15:00–18:00]]

[sp.data["label"] for sp in s.at(dt(9, 45))]
# ['Standup', 'Design review']                      # оба, конфликт виден

s.filter(lambda sp: sp.data["team"] == "backend")   # Schedule из Standup и 1:1
```

То же расписание в строгом режиме — пересечение отклоняется:

```python
from chronoset import ConflictPolicy, ConflictError

room = Schedule([Span(dt(9), dt(10), {"label": "Standup"})], policy=ConflictPolicy.FORBID)

room.can_add(Span(dt(10), dt(11), {"label": "Sync"}))    # True  — смежный, не пересекается
room2 = room.with_span(Span(dt(10), dt(11), {"label": "Sync"}))   # ок, новый Schedule

room.can_add(Span(dt(9, 30), dt(10, 30), {"label": "Review"}))   # False — пересекается со Standup
room.with_span(Span(dt(9, 30), dt(10, 30), {"label": "Review"})) # -> ConflictError (room не изменён)
```

---

## 8. Сериализация (JSON, ядро)

Round-trip без потерь. `start`/`end` — ISO 8601 со смещением; `data` сериализуется как есть (должна быть JSON-совместима) либо через `data_encoder`/`data_decoder`. Политика `Schedule` сохраняется отдельным полем (`from_json` восстанавливает её; при отсутствии — `allow`).

**Границы round-trip.** Инвариант `from_json(to_json(s)) == s` гарантируется для **JSON-точных** `data` — значений, которые JSON представляет без искажения типа (`str`, числа, `bool`, `None`, а также `dict`/`list` из них). Контрпримеры: кортеж вернётся списком (`(1, 2)` → `[1, 2]` — равенство по §17.1 нарушено), `datetime`/`set`/dataclass внутри `data` без `data_encoder` не сериализуются вовсе. Для прочих типов round-trip обеспечивается **парными** `data_encoder`/`data_decoder` — это ответственность вызывающего кода.

```json
{
  "version": 1,
  "policy": "allow",
  "spans": [
    {"start": "2026-06-08T09:00:00+02:00", "end": "2026-06-08T10:00:00+02:00",
     "data": {"label": "Standup", "team": "backend"}}
  ]
}
```

Инвариант теста: `Schedule.from_json(s.to_json()) == s` (включая совпадение `policy`, см. §17.3) — для JSON-точных `data` либо при парных encoder/decoder.

---

## 9. Повторения (extra `[recurrence]`)

Обёртка над `dateutil.rrule`. Ключевая задача — превратить **точки** RRULE в **интервалы** с длительностью и метаданными (`rrule` сам этого не делает).

```python
from chronoset import ConflictPolicy
from chronoset.recurrence import expand   # требует python-dateutil
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

AMS = ZoneInfo("Europe/Amsterdam")
window = (datetime(2026, 6, 8, tzinfo=AMS), datetime(2026, 6, 22, tzinfo=AMS))

s = expand(
    "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
    dtstart=datetime(2026, 6, 8, 9, tzinfo=AMS),
    duration=timedelta(hours=1),
    data={"label": "Standup"},
    within=window,                  # окно материализации (обязателен лимит: count или within)
    policy=ConflictPolicy.ALLOW,    # политика результата; по умолчанию ALLOW
)   # -> Schedule[dict]: по одному Span на каждое вхождение, 09:00 локального, DST-корректно
```

**Политика результата.** Повторения могут порождать пересекающиеся вхождения (например, `FREQ=HOURLY` при `duration=2h`), поэтому по умолчанию результат — `Schedule` с `policy=ALLOW`. Параметр `policy=FORBID` запрашивает бесконфликтный результат: пересечение вхождений → `ConflictError`.

Поддержка `EXDATE`/`RDATE` через приём готового `dateutil.rrule.rruleset`. Бесконечные правила без `within`/`count` запрещены (ошибка) — материализация требует границы.

**Семантика окна `within` — по пересечению.** Вхождение попадает в результат, если его интервал `[start, start + duration)` **пересекает** окно `within` — включая вхождения, начавшиеся до окна и заканчивающиеся внутри него. Это семантика занятости: `free_slots` по результату `expand` не покажет ложно свободное время из-за брони, начавшейся до окна. Семантика «по точке старта» при необходимости выражается фильтром: `s.filter(lambda sp: sp.start >= window[0])`. Вхождения по границам окна **не обрезаются** (опция `clip` отложена в V1.x, §16.1). Подсказка реализации: у rrule берутся вхождения со стартом в `[within_start − duration, within_end)` (зафиксировано, §18 №13).

---

## 10. Таймзоны и DST

Правила (подтверждены прогоном на переходе Europe/Amsterdam 2026-03-29):

1. **Согласованность.** В пределах `Schedule` все `datetime` либо naive, либо aware. Смешение → `TimezoneMismatchError` (защита от `TypeError: can't compare offset-naive and offset-aware`).
2. **Сравнение — по моменту.** Два aware-времени из разных зон сравниваются корректно по абсолютному моменту.
3. **Повторения — по настенному времени.** `expand` разворачивает в зоне `dtstart`, поэтому «09:00 ежедневно» сохраняет настенные 09:00 через переход, а смещение само меняется (CET→CEST). Конец вхождения определяется как `end = start + duration` **настенной арифметикой в зоне события**: настенная длительность всегда ровно `duration`, но если само вхождение пересекает переход (например, старт 01:30 и `duration=2h` при переходе в 02:00), его **абсолютная** длительность отличается от `duration`. Это зафиксированное поведение, покрываемое отдельным тестом (§12.2).
4. **Никакой наивной арифметики `+timedelta(days=1)` для «следующего дня».** Прогон показал: над aware-датой это даёт реальные 23 часа на весеннем переходе. Внутри `chronoset` сдвиги «по дням/неделям» делаются только через recurrence-слой (настенная семантика), не ручным сложением.

Граничные DST-тесты — обязательная часть набора (см. §12).

---

## 11. Обработка ошибок и валидация

```python
class ChronosetError(Exception): ...
class InvalidSpanError(ChronosetError): ...       # end <= start
class TimezoneMismatchError(ChronosetError): ...  # naive/aware вперемешку в Schedule; аргумент запроса/добавления не совпадает по awareness (§17.6)
class ConflictError(ChronosetError): ...          # FORBID: добавляемый/входной слот пересекается с существующим
class RecurrenceError(ChronosetError): ...        # бесконечное правило без границы; нет dateutil
```

`ConflictError` несёт ссылки на конфликтующие span'ы (`incoming` — отклонённый, `existing` — пересекающийся с ним), чтобы вызывающий код мог отреагировать.

Инварианты, проверяемые при создании: `end > start` (`Span`); единообразие tz (`Schedule`); отсутствие пересечений при `policy=FORBID` (`Schedule`). Ошибки — с понятным сообщением и подсказкой.

---

## 12. План тестирования (TDD)

Подход — Red-Green-Refactor, как в твоих проектах. Раннер — `pytest`; property-based — **Hypothesis** (Python-аналог Kotest property testing). Цель покрытия — **≥95% по ядру** (`span.py`, `schedule.py`, `algorithms.py`, `relations.py`, `serialization.py`), измеряется `pytest-cov`, порог enforced в CI.

### 12.1 Property-based инварианты (Hypothesis)

- **Идемпотентность занятости:** `busy(busy(s)) == busy(s)`.
- **Занятость непротиворечива:** `busy(s).is_conflict_free() is True`.
- **Партиция границ** (при `min_duration=None`): `free_slots(s, within)` и `busy(s) ∩ within` не пересекаются и в объединении дают `within`.
- **Симметрия конфликтов:** пара `{a, b}` присутствует в `conflicts()` ровно один раз (с точностью до порядка) ⟺ `a.overlaps(b)` для различных вхождений; вхождение не конфликтует само с собой.
- **Отношения Аллена:** `a.relation(b)` и `b.relation(a)` — взаимно обратны; для любой пары выполняется ровно одно из 13 отношений.
- **Коммутативность пересечения:** `a.intersection(b) == b.intersection(a)`.
- **Round-trip JSON:** `from_json(to_json(s)) == s` для JSON-точных `data` (§8); Hypothesis-стратегия генерирует именно такие значения (без кортежей, `datetime`, `set` внутри `data`).
- **Корректность `at`:** каждый возвращённый `Span` содержит точку; ни один невозвращённый — не содержит.
- **`min_duration`:** ни одно свободное окно не короче `min_duration`.
- **Инвариант FORBID:** у `Schedule` с `policy=FORBID` всегда `is_conflict_free() is True`; добавление пересекающегося слота бросает `ConflictError`, а исходный `Schedule` остаётся неизменным (иммутабельность); `can_add(span)` истинно тогда и только тогда, когда `with_span(span)` не бросит.

### 12.2 Граничные кейсы (примерные тесты)

Смежные интервалы не конфликтуют; пустое расписание; один интервал; полностью вложенные интервалы; полностью совпадающие; `free_slots` на полностью занятом окне → `[]`; `free_slots` на пустом расписании → весь `within`; DST весенний/осенний переход в `expand`; вхождение `expand`, само пересекающее DST-переход (старт 01:30, `duration=2h`) — настенная длительность сохраняется (§10.3); вхождение `expand`, начавшееся до окна `within` и заканчивающееся внутри него, — включается в результат (семантика пересечения, §9); смешение naive/aware → `TimezoneMismatchError`; `FORBID`: добавление смежного слота проходит, пересекающегося — `ConflictError`; конструирование `FORBID` из пересекающихся данных → `ConflictError`; `without` одинаково работает в обоих режимах.

### 12.3 Acceptance / golden

Сценарий переговорки из §7.4 как зафиксированный ожидаемый результат (конфликт Standup×Design review; свободные окна `[11–14)`, `[15–18)`; `at(09:45)` → оба).

### 12.4 Первые циклы Red-Green-Refactor (план)

1. `test_span_rejects_non_positive_duration` → (Red) → `__post_init__` бросает `InvalidSpanError` → (Green).
2. `test_two_spans_overlap` → реализация `Span.overlaps`.
3. `test_free_slots_meeting_room` (golden) → реализация sweep-line `merge` → `free_slots`.
4. `test_conflicts_symmetry` (property) → реализация `conflicts`.

### 12.5 Прочее качество

`mypy --strict` (полная типизация, поставляется `py.typed`); `ruff check` + `ruff format`; опционально мутационное тестирование (`mutmut`) на ядре как разовый аудит.

---

## 13. Качество, CI/CD и процесс

- **Ветвление:** GitHub Flow. **Коммиты:** Conventional Commits. **Версионирование:** SemVer; старт `0.1.0`. До `1.0.0` ломающие изменения повышают **minor** (политика стабильности pre-1.0 фиксируется в README).

**Архитектурные решения и журнал вопросов — обязательное требование.** Фиксация решений и вопросов *по ходу* разработки обязательна, а не опциональна.

- **ADR.** Каждое архитектурное или сквозное решение оформляется отдельным файлом `docs/adr/NNNN-*.md` (формат MADR/Nygard) со статусом жизненного цикла: `Proposed` → `Accepted` → при пересмотре `Superseded`/`Deprecated` (с обязательной ссылкой на заменяющий ADR). Решения §6 и §17 заносятся как стартовые ADR; первый ADR (`0001`) формализует саму практику ведения ADR.
- **Журнал открытых/закрытых вопросов.** Любой возникший в разработке вопрос регистрируется (как `Proposed`-ADR либо запись в `docs/adr/README.md` / issue с меткой `decision`) и закрывается ссылкой на разрешивший его ADR, PR или коммит. Пункты §17.7 («оставлено тестам») — стартовые открытые вопросы; закрываются по мере покрытия тестами.
- **Гейт.** PR, меняющий архитектуру или контракты без соответствующего ADR, не вмерживается: шаблон `.github/pull_request_template.md` содержит обязательный чек-бокс «ADR добавлен/обновлён, либо изменение не архитектурное», соблюдение проверяется на ревью.

**GitHub Actions — три рабочих процесса (проверка кода, тесты, документация):**

- **`ci.yml`** — на каждый PR и push: `ruff check` → `ruff format --check` → `mypy --strict` → `pytest --cov` (включая doctest; порог покрытия ядра ≥95%) → `python -m build` → `twine check`. Матрица Python `3.10/3.11/3.12/3.13/3.14` × `{ubuntu, macos, windows}`.
- **`docs.yml`** — сборка документации MkDocs: на PR — `mkdocs build --strict` (гейт: ловит битые ссылки и невалидные примеры); на `main` — `build` + деплой на GitHub Pages.
- **`release.yml`** — по тегу `vX.Y.Z`: сборка → публикация на PyPI через Trusted Publishing (OIDC, без хранения токена; паблишер на PyPI привязывается к `dnovichkov/chronoset` + имени workflow `release.yml`); перед первым релизом — прогон на TestPyPI (Э7).

- **Dependabot:** обновления зависимостей и GitHub Actions.
- **pre-commit:** `ruff`, `ruff-format`, `mypy`, `check-toml`, `end-of-file-fixer`, `trailing-whitespace`.

---

## 14. Упаковка и зависимости

- **Раскладка:** `src/`-layout. Сборка — `hatchling` (PEP 621 `pyproject.toml`).
- **Python:** `>=3.10` (ради `zoneinfo`, `match`, `X | Y`, dataclass `slots`); EOL 3.10 — октябрь 2026, пересмотр минимума — после релиза (запись в журнале вопросов).
- **Зависимости ядра:** `typing_extensions>=4.4` (PEP 696, ADR-010) — единственная.
- **Extras:** `recurrence = ["python-dateutil>=2.8"]`; `dev = ["pytest", "hypothesis", "pytest-cov", "mypy", "ruff"]`. (Будущие: `pandas`, `ical`.)
- **Лицензия:** MIT (`LICENSE` + поле в `pyproject.toml`).
- **Типизация:** маркер `py.typed` (PEP 561).

```toml
[project]
name = "chronoset"
requires-python = ">=3.10"
license = "MIT"
dependencies = ["typing_extensions>=4.4"]
[project.optional-dependencies]
recurrence = ["python-dateutil>=2.8"]
[project.urls]
Homepage = "https://github.com/dnovichkov/chronoset"
Documentation = "https://dnovichkov.github.io/chronoset"
Issues = "https://github.com/dnovichkov/chronoset/issues"
Changelog = "https://github.com/dnovichkov/chronoset/blob/main/CHANGELOG.md"
```

---

## 15. Документация

- **Движок:** MkDocs + Material; API-референс через `mkdocstrings`.
- **Адреса:** сайт — `https://dnovichkov.github.io/chronoset` (GitHub Pages); в `mkdocs.yml` — `site_url` на Pages и `repo_url` на `https://github.com/dnovichkov/chronoset`.
- **Сборка через GitHub Actions:** сайт собирается `mkdocs build --strict` на каждом PR (гейт) и деплоится на GitHub Pages из `main` — рабочий процесс `docs.yml` (§13).
- **Doctest:** примеры в docstring'ах и в доках исполняются в CI (в `ci.yml` через `pytest`; `mkdocs build --strict` дополнительно валидирует примеры в документации). Разбор показал — это сильный паттерн `portion`/`intervaltree`/Luxon.
- **README:** (1) дисклеймер «это НЕ планировщик задач» + тэглайн из §1, (2) таблица семи операций, (3) quickstart-сценарий из §7.4, (4) ссылка на сравнение с `portion`/`intervaltree`/`pandas`.

---

## 16. Дорожная карта и этапы

### 16.1 Релизный scope (что в какой версии)

- **V1.0:** ядро (§7) + JSON (§8) + extra `[recurrence]` (§9) + tz/DST (§10) + доки + CI.
- **V1.x:** интероп с pandas `IntervalIndex`; импорт/экспорт iCal (`[ical]`); кластеризация конфликтов (группы, не пары); `free_slots` с учётом рабочих часов/праздников (workalendar); мутабельный `Builder`; опция `clip` в `expand` (обрезка вхождений по границам окна `within`).
- **V2:** индекс на интервальном дереве (O(log n + k) на больших объёмах); мгновенные интервалы (нулевая длительность); дженерик по типу позиции (числа, `date`); привязка RRULE к существующему `Schedule`.

### 16.2 Этапы разработки V1.0 (состав работ, без сроков)

Порядок — по графу зависимостей, без дат. Каждый этап ведётся по TDD (набор красных тестов → зелёные → рефакторинг) и завершается своим «критерием готовности»; по ходу этапа фиксируются ADR и закрываются записи журнала вопросов (обязательное требование §13). Это ось «как собирать V1.0», ортогональная релизному scope из §16.1.

**Э0. Каркас и инфраструктура.**
*Состав:* `pyproject.toml` (hatchling, PEP 621, `name=chronoset`, MIT, `requires-python>=3.10`, зависимость `typing_extensions`, extras `recurrence`/`dev`); `src/chronoset/` с пустыми модулями (§5) и `py.typed`; конфиги `ruff` / `mypy --strict` / `pytest`+`hypothesis` / `coverage`; три workflow `ci.yml`/`docs.yml`/`release.yml` (§13); `docs/adr/0001-record-architecture-decisions.md` + шаблон ADR + `docs/adr/README.md` (журнал вопросов) + `.github/pull_request_template.md` с чек-боксом; `LICENSE` (MIT); каркас MkDocs; настройка репозитория `dnovichkov/chronoset` (§3): ветка `main`, Branch Protection с обязательными проверками `ci`/`docs`, включённые GitHub Pages.
*Готово, когда:* `pip install -e .[dev]` ставится; `import chronoset` работает; CI зелёный на тривиальном тесте; `mkdocs build --strict` проходит; ADR-0001 в статусе `Accepted`; Branch Protection на `main` активен.

**Э1. `Span` — чистое ядро.**
*Состав:* `Span[T]` (frozen, slots), `__post_init__` с инвариантами (`end > start` → `InvalidSpanError`; согласованность tz внутри span); `duration`, `contains_point`, `overlaps`, `abuts`, `intersection`, `with_data`; равенство по `(start, end, data)` и хеш-контракт кортежа (§17.1–17.2); заготовки `to_dict`/`from_dict`; иерархия исключений (§11).
*Готово, когда:* модульные и property-тесты `Span` зелёные; покрытие `span.py` ≥95%; ADR по §17.1–17.2 — `Accepted`.

**Э2. Отношения Аллена.**
*Состав:* `AllenRelation` (13 значений) + `.inverse`; `Span.relation()` строго по таблице §17.5.
*Готово, когда:* property «для любой пары ровно одно из 13» и «`relation(a,b)` обратно `relation(b,a)`» зелёные; покрыты все 13 ветвей, включая случаи равных концов; ADR по §17.5 — `Accepted`.

**Э3. `Schedule` — хранение, политика и запросы.**
*Состав:* конструктор (сортировка по `(start, end)`, ничьи — по порядку добавления §17.4); `ConflictPolicy` (`ALLOW`/`FORBID`), свойство `policy`, проверка инварианта FORBID при конструировании и в `with_span`/`with_spans` → `ConflictError`, `can_add` (ADR-009); проверка единообразия tz по всему `Schedule` (§17.6) → `TimezoneMismatchError`; `__iter__`/`__len__`/`__getitem__`/`bounds`; равенство-мультимножество с учётом `policy` (§17.3); `with_span`/`with_spans`/`without`/`filter`; запросы `at`, `overlapping`.
*Готово, когда:* тесты запросов и property (корректность `at`; равенство независимо от порядка; инвариант FORBID и `can_add`↔`with_span` из §12.1) зелёные; покрытие `schedule.py` ≥95%; ADR по §17.3–17.4, §17.6 и ADR-009 — `Accepted`.

**Э4. Анализ — sweep-line.**
*Состав:* `algorithms.py`: `conflicts`/`is_conflict_free`; `busy(data_reducer=None)` (слияние пересекающихся **и** смежных); `free_slots(within, min_duration)` (обрезка по границам, порог включительно); привязка `overlaps` к девяти отношениям Аллена.
*Готово, когда:* property-партиция (`free_slots ∪ (busy ∩ within) = within`, без взаимных пересечений), идемпотентность `busy`, симметрия `conflicts` — зелёные; golden-сценарий §7.4 проходит дословно; решения §17.7 (смежность в `busy`, включительность `min_duration`) занесены в журнал и закрыты тестами.

**Э5. Сериализация JSON.**
*Состав:* `serialization.py`: `Schedule.to_json`/`from_json`, `Span.to_dict`/`from_dict`; ISO 8601 со смещением и без (aware/naive сохраняются); поле `version` и реакция на неизвестную версию; хуки `data_encoder`/`data_decoder`.
*Готово, когда:* property round-trip `from_json(to_json(s)) == s` зелёный (включая aware/naive и нехешируемые `data`); покрытие `serialization.py` ≥95%.

**Э6. Повторения (extra `[recurrence]`).**
*Состав:* `recurrence.py`: `expand(...)` поверх `dateutil.rrule` (строка RRULE или готовый `rruleset`); материализация точек в `Span` с длительностью и метаданными; окно `within` по семантике пересечения (§9); параметр `policy` результата (по умолчанию `ALLOW`, §9); обязательная граница (`within`/`count`) → иначе `RecurrenceError`; ленивый импорт dateutil с понятной ошибкой; разворачивание по настенному времени в зоне `dtstart` (§10).
*Готово, когда:* DST-тесты на весеннем/осеннем переходе (Europe/Amsterdam) зелёные; тест «бесконечное правило без границы → ошибка»; тест «вхождение, начавшееся до окна и заканчивающееся внутри, включено» (§12.2); **ядро ставится и импортируется без `dateutil`** (проверяется отдельно).

**Э7. Документация и релиз.**
*Состав:* README (дисклеймер «не планировщик», тэглайн §1, таблица семи операций, quickstart §7.4, ссылка на сравнение); MkDocs + Material + `mkdocstrings`; doctest подключён в `ci.yml`; деплой Pages из `main` (`docs.yml`); `CHANGELOG.md`; финализация — все ADR в `Accepted`/`Superseded`, в журнале вопросов нет блокеров; тег `v0.1.0` → публикация на PyPI (`release.yml`, Trusted Publishing), предварительно TestPyPI.
*Готово, когда:* сайт задеплоен; пакет установлен из PyPI, `import chronoset` и `chronoset[recurrence]` работают; вся матрица CI зелёная; журнал вопросов закрыт либо содержит только осознанно отложенное в V1.x/V2.

---

## 17. Семантика граничных случаев

Раздел фиксирует решения, которые дорого менять после старта разработки (они затрагивают модель хранения и контракты API). Остальная поведенческая семантика намеренно определяется тестами — см. §17.7.

### 17.1 Равенство `Span`

`Span` равны тогда и только тогда, когда совпадают `start`, `end` **и** `data` (поведение frozen dataclass по умолчанию). Метаданные — часть идентичности: две брони на одно и то же время с разными `data` различны. Сравнение `data` — оператором `==` (для `dict`/`list`/dataclass работает покомпонентно). Следствие для удаления: `Schedule.without(span)` удаляет **все** вхождения, равные `span` по этому определению — `Schedule([a, a]).without(a)` даёт пустое расписание; удаление ровно одного вхождения при необходимости выражается через `filter` (зафиксировано, §18 №11).

### 17.2 Хешируемость `Span`

`Span` следует контракту кортежа своих полей: **хешируем тогда и только тогда, когда хешируем `data`**. При хешируемых `data` (строка, число, frozen-dataclass, кортеж) `Span` можно класть в `set` и ключи `dict`. При нехешируемых `data` (например, `dict` из acceptance-примера §7.4) `hash(span)` бросает `TypeError` — это ожидаемо и допустимо, потому что `Schedule` **никогда не хеширует** span'ы (хранение — отсортированный список, не `set`). `__hash__` сознательно не отключается — иначе сломались бы легитимные сценарии с хешируемыми метаданными. Это уточняет ADR-002: хешируемость — условный, а не безусловный плюс.

### 17.3 Равенство `Schedule`

Два `Schedule` равны, когда совпадают **мультимножество** span'ов (одинаковый состав с учётом кратностей, **независимо от порядка** добавления) **и** политика конфликтов (`policy`, ADR-009). Учёт `policy` делает инвариант `from_json(to_json(s)) == s` корректным (политика сериализуется, §8). Сравнение состава — без хеширования span'ов (группировка по `(start, end)`, затем сравнение `==` внутри группы), поэтому работает и при нехешируемых `data`.

### 17.4 Порядок хранения и разрешение ничьих

Span'ы упорядочены по ключу **`(start, end)`** по возрастанию. При полном совпадении `(start, end)` и различии только в `data` порядок — **по порядку добавления** (стабильная сортировка), так как `data` в общем случае не сравним. Этот порядок определяет вывод `__iter__`, `conflicts()`, `free_slots()` и `to_json()`. Для детерминизма golden-тестов достаточно фиксировать порядок добавления в самом тесте (в acceptance-примере ничьих по `(start, end)` нет).

### 17.5 Таблица отношений Аллена (полуоткрытые `[start, end)`)

Для `A = [a1, a2)` и `B = [b1, b2)` (с `a1 < a2`, `b1 < b2`) метод `A.relation(B)` возвращает ровно одно из 13 отношений:

| Отношение | Условие | Обратное |
|---|---|---|
| `BEFORE` | `a2 < b1` | `AFTER` |
| `MEETS` | `a2 == b1` | `MET_BY` |
| `OVERLAPS` | `a1 < b1 < a2 < b2` | `OVERLAPPED_BY` |
| `STARTS` | `a1 == b1` и `a2 < b2` | `STARTED_BY` |
| `DURING` | `a1 > b1` и `a2 < b2` | `CONTAINS` |
| `FINISHES` | `a1 > b1` и `a2 == b2` | `FINISHED_BY` |
| `EQUALS` | `a1 == b1` и `a2 == b2` | `EQUALS` |
| `FINISHED_BY` | `a1 < b1` и `a2 == b2` | `FINISHES` |
| `CONTAINS` | `a1 < b1` и `a2 > b2` | `DURING` |
| `STARTED_BY` | `a1 == b1` и `a2 > b2` | `STARTS` |
| `OVERLAPPED_BY` | `b1 < a1 < b2 < a2` | `OVERLAPS` |
| `MET_BY` | `a1 == b2` | `MEETS` |
| `AFTER` | `a1 > b2` | `BEFORE` |

Ключевая привязка к остальному API: `Span.overlaps()` (положительное пересечение) истинно ровно для **девяти** отношений — всех, кроме `BEFORE`, `MEETS`, `MET_BY`, `AFTER`. То есть смежные интервалы (`MEETS`/`MET_BY`) **не** пересекаются и **не** конфликтуют — это согласуется с полуоткрытостью (ADR-001) и задаёт поведение `conflicts()`. Property-тест «ровно одно из 13» и «`relation(a,b)` обратно `relation(b,a)`» проверяет таблицу на полноту и взаимную исключительность.

### 17.6 Таймзоны в пределах `Schedule`

В одном `Schedule` все span'ы единообразны: либо все naive, либо все aware; смешение → `TimezoneMismatchError`. Среди aware-span'ов **разные IANA-зоны допускаются** (сравнение по абсолютному моменту, см. §10). В отдельном `Span` поля `start` и `end` должны быть оба naive или оба aware. Та же проверка распространяется на **аргументы** запросов и трансформаций: `at(t)`, `overlapping(start, end)`, `free_slots(within=...)`, `with_span`/`with_spans`/`can_add` при несовпадении awareness аргумента с режимом расписания бросают `TimezoneMismatchError`, а не «голый» `TypeError` из сравнения `datetime`. Для пустого `Schedule` режим ещё не зафиксирован: аргументы проверяются только на внутреннюю согласованность, режим устанавливает первый добавленный span.

### 17.7 Намеренно оставлено тестам

Следующая локальная семантика дёшева и определяется в ходе TDD (ниже — рекомендуемое поведение; источник истины — тест, не этот документ):

- `Span.intersection()` для смежных/непересекающихся интервалов → `None`.
- `free_slots`: порог `min_duration` включителен (длительность окна `>=` порога); окна обрезаются по границам `within`.
- `busy()`: сливает не только пересекающиеся, но и **смежные** (contiguous) интервалы в единый блок занятости.
- Порядок элементов внутри пары в `conflicts()` — раньше по `(start, end)`, затем второй.

---

## 18. Журнал принятых решений V1

| # | Решение | Выбор |
|---|---|---|
| 1 | Имя пакета | **`chronoset`** |
| 2 | Лицензия | **MIT** |
| 3 | Минимальная версия Python | **3.10** |
| 4 | Повторения в V1.0 | **да, как extra `[recurrence]`** |
| 5 | Изменяемость `Schedule` | **строго иммутабелен** (`Builder` отложен) |
| 6 | Тип позиции | **только `datetime`** (дженерик по позиции — V2) |
| 7 | Метаданные `data` | **по умолчанию `None`, любой тип** |
| 8 | Замкнутость интервалов | **не настраивается, только `[start, end)`** |
| 9 | Зависимость ядра | **`typing_extensions>=4.4`** — единственная (PEP 696, ADR-010) |
| 10 | `busy()`: метаданные и policy | **без reducer'а — `data=None` у всех; с reducer'ом — слитые комбинируются, одиночные сохраняют свои; `policy` наследуется** (§7.2) |
| 11 | Семантика `without` | **удаляет все равные вхождения** (§17.1) |
| 12 | `policy` результата `expand` | **параметр, по умолчанию `ALLOW`** (§9) |
| 13 | Семантика окна `within` в `expand` | **по пересечению** интервала вхождения с окном; «по старту» — фильтром; без обрезки (`clip` — V1.x) (§9) |

Открытых вопросов нет.

Имена классов: интервал — `Span`, коллекция — `Schedule`, базовое исключение — `ChronosetError`.
