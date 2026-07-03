# Changelog

Все значимые изменения проекта документируются в этом файле.

Формат основан на [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/),
проект следует [семантическому версионированию](https://semver.org/lang/ru/) (SemVer).

**Политика стабильности pre-1.0** (§13): до версии `1.0.0` публичный API может
меняться — **ломающие изменения повышают minor-версию** (`0.x` → `0.(x+1)`), новые
возможности и исправления идут в patch. Закрепляйте зависимость по minor
(`chronoset~=0.1`), пока не выйдет `1.0.0`.

## [Unreleased]

## [0.1.0] - 2026-07-04

Первый публичный релиз. Реализован весь scope V1.0 (§16.1): ядро (§7),
сериализация JSON (§8), опциональные повторения (extra `[recurrence]`, §9),
таймзоны/DST (§10), документация и CI/CD.

### Добавлено

- **`Span[T]`** — иммутабельный (`frozen`, `slots`) полуоткрытый интервал
  `[start, end)` с типизированными метаданными `data: T` (PEP 696 `TypeVar`
  с `default=None`, ADR-0011). Инварианты `end > start` и согласованность tz
  внутри интервала (иначе `InvalidSpanError`/`TimezoneMismatchError`); свойство
  `duration`; геометрия `overlaps`/`contains_point`/`abuts`/`intersection`;
  равенство и хеш по кортежу полей (§17.1–17.2); `with_data`.
- **`Schedule[T]`** — иммутабельная коллекция-мультимножество (перекрытия
  сохраняются, ADR-0005): отсортирована по `(start, end)` со стабильным порядком
  ничьих (§17.4); `__iter__`/`__len__`/`__getitem__`/`bounds`; равенство-
  мультимножество с учётом `policy` без хеширования span'ов (§17.3); иммутабельные
  трансформации `with_span`/`with_spans`/`without`/`filter`.
- **Политика конфликтов** `ConflictPolicy` (`ALLOW`/`FORBID`, ADR-0010): проверка
  инварианта FORBID при конструировании и в `with_span`/`with_spans` → `ConflictError`
  (исходное расписание не изменяется); `can_add`.
- **Семь операций ядра** — `conflicts`/`is_conflict_free` (пары пересечений),
  `busy(data_reducer=None)` (слияние занятости в непересекающиеся блоки, включая
  смежные), `free_slots(within, min_duration)` (поиск свободных окон, порог
  включителен) — заметающей прямой за O(n log n) (ADR-0008); запросы `at`
  (по точке), `overlapping` (по диапазону), `filter` (по метаданным).
- **Отношения Аллена** `AllenRelation` — 13 значений с `.inverse`; `Span.relation()`
  строго по таблице §17.5 (ADR-0014).
- **Таймзоны/DST** — поддержка tz-aware и naive `datetime`; запрет смешения
  naive/aware в одном интервале и расписании → `TimezoneMismatchError`; разные
  IANA-зоны среди aware допускаются (§10, ADR-0006/0016).
- **Сериализация JSON** (§8) — `Span.to_dict`/`from_dict` и
  `Schedule.to_json`/`from_json`; ISO 8601 со смещением (aware) и без (naive),
  сохранение `policy` и поля `version`; round-trip без потерь для JSON-точных `data`
  либо через парные `data_encoder`/`data_decoder`.
- **Повторения** (extra `[recurrence]`, §9) — `expand(...)` поверх `dateutil.rrule`
  (строка RRULE или готовый `rruleset` с EXDATE/RDATE); материализация точек rrule
  в `Span` с длительностью и метаданными; окно `within` по семантике пересечения;
  разворачивание по **настенному** времени в зоне `dtstart` (DST-корректно, §10);
  бесконечное правило без границы → `RecurrenceError`; **ленивый импорт** dateutil —
  ядро от него не зависит (ADR-0007).
- **Иерархия исключений** (§11): `ChronosetError`, `InvalidSpanError`,
  `TimezoneMismatchError`, `ConflictError(incoming, existing)`, `RecurrenceError`.
- **Упаковка** — `src`-layout, сборка hatchling (PEP 621); маркер `py.typed`
  (PEP 561, `mypy --strict`); единственная зависимость ядра `typing_extensions>=4.4`;
  extras `recurrence`/`dev`/`docs`; лицензия MIT (ADR-0009).
- **Документация** — README (дисклеймер «это не планировщик задач», таблица семи
  операций, quickstart §7.4, сравнение с `portion`/`intervaltree`/`pandas`); сайт
  MkDocs + Material + `mkdocstrings`; примеры в docstring'ах исполняются в CI как
  doctest.
- **CI/CD** — `ci.yml` (`ruff` → `mypy --strict` → `pytest --cov` с порогом ядра
  ≥95% → `python -m build` → `twine check`; матрица Python 3.10–3.14 ×
  {ubuntu, macos, windows} + job «core-only» без dateutil); `docs.yml`
  (`mkdocs build --strict` + деплой на GitHub Pages); `release.yml` (тег `vX.Y.Z` →
  TestPyPI → PyPI через Trusted Publishing/OIDC); Dependabot; pre-commit.
- **ADR** — 17 записей `docs/adr/0001…0017` (все в статусе `Accepted`) и журнал
  открытых/закрытых вопросов.

[Unreleased]: https://github.com/dnovichkov/chronoset/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/dnovichkov/chronoset/releases/tag/v0.1.0
