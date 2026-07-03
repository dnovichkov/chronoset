# chronoset V1

## Overview

Реализовать V1.0 библиотеки `chronoset` — предметно-независимой Python-библиотеки
расписаний (иммутабельные интервалы времени с метаданными) — **строго по
спецификации** `docs/spec/chronoset-v1.md`. Спека закрыта: все решения приняты,
открытых вопросов нет (§18). Архитектура зафиксирована — задачи её реализуют, а не
пересматривают.

Состав V1.0 (§16.1):

- `Span[T]` — иммутабельный полуоткрытый интервал `[start, end)` с метаданными `data: T`.
- `Schedule[T]` — иммутабельная коллекция-мультимножество с политикой конфликтов.
- Обнаружение конфликтов (пары), слияние/занятость `busy`, свободные окна `free_slots`.
- Запросы: по точке (`at`), по диапазону (`overlapping`), по метаданным (`filter`).
- Отношения Аллена (`relation`, 13 отношений).
- Таймзоны/DST: tz-aware время, запрет смешения naive/aware.
- Сериализация JSON (round-trip без потерь).
- Повторения RRULE → `Schedule` как extra `[recurrence]` (обёртка `dateutil.rrule`).
- Упаковка (`src`-layout, hatchling) и публикация на PyPI (Trusted Publishing).

**Явно НЕ в V1.0** (YAGNI, отложено в V1.x/V2, §16.1): pandas-интероп, iCal,
интервальное дерево, рабочие часы/праздники, мутабельный `Builder`, дженерик по типу
позиции, мгновенные интервалы, опция `clip` в `expand`, кластеризация конфликтов.

## Context (from discovery)

- **Репозиторий:** greenfield. Существует только `docs/spec/chronoset-v1.md` (коммит
  `88e6965 docs: add init specification`). Каталогов `src/`, `docs/adr/`, `docs/plans/`
  ещё нет — создаются по ходу плана.
- **Целевая раскладка модулей (§5):** `src/chronoset/` → `__init__.py` (фасад),
  `span.py`, `schedule.py`, `relations.py`, `algorithms.py`, `serialization.py`,
  `recurrence.py` (extra), `exceptions.py`, `py.typed`.
- **Ядро — stdlib only** (`datetime`, `zoneinfo`, `json`) + единственная зависимость
  `typing_extensions>=4.4` (PEP 696, ADR-010). `recurrence.py` тянет `python-dateutil`
  и импортируется лениво; ядро от dateutil не зависит вообще.
- **Инструменты:** ralphex CLI установлен (`which ralphex` → найден). Python-таргет `>=3.10`.
- **Источник истины для каждой задачи:** `docs/spec/chronoset-v1.md`. Разделы-якоря:
  §5 (модули), §6 (ADR-001…010), §7 (API), §8 (JSON), §9 (recurrence), §10 (tz/DST),
  §11 (исключения), §12 (тесты), §13 (CI/процесс), §14 (упаковка), §15 (доки),
  §16 (scope/этапы), §17 (семантика краёв), §18 (журнал решений).

## Development Approach

- **Testing approach: TDD (тесты вперёд), цикл Red-Green-Refactor** — как в §12.4.
  Внутри каждой задачи чекбоксы идут в порядке TDD: сначала пишутся падающие тесты
  (Red) — успех и края/ошибки **отдельными** пунктами, затем реализация до зелёного
  (Green), затем рефактор, затем финальный прогон-гейт.
- Завершать задачу полностью до перехода к следующей; изменения — маленькие и сфокусированные.
- **КРИТИЧНО: тесты — обязательная часть каждой задачи**, отдельными пунктами чеклиста
  (успех + ошибки/края), а не «в довесок» к реализации.
- **КРИТИЧНО: последний пункт каждой задачи — прогон-гейт** `pytest --cov` +
  `mypy --strict` + `ruff check` + `ruff format --check`; **покрытие ядра ≥95%** — всё
  зелёное **до** старта следующей задачи. (Для инфраструктурных задач Э0, где кода ядра
  ещё нет, гейт — линтеры/типы + тривиальный `pytest`.)
- **КРИТИЧНО: процессное требование §13** — каждое архитектурное решение фиксируется как
  ADR (жизненный цикл `Proposed → Accepted → Superseded`); задачи, реализующие решения
  §6/§17, содержат отдельный пункт «зафиксировать/обновить соответствующий ADR».
- **КРИТИЧНО: обновлять этот файл плана**, если по ходу меняется scope.
- Conventional Commits, GitHub Flow, SemVer (старт `0.1.0`, до `1.0.0` ломающее → minor).

## Testing Strategy

- **Юнит-тесты:** обязательны в каждой задаче (см. Development Approach).
- **Property-based (Hypothesis, §12.1):** идемпотентность `busy`; `busy` бесконфликтна;
  партиция границ `free_slots ∪ (busy ∩ within) = within`; симметрия `conflicts`;
  взаимная обратность и полнота отношений Аллена (ровно одно из 13); коммутативность
  `intersection`; round-trip JSON для JSON-точных `data`; корректность `at`; `min_duration`;
  инвариант FORBID (`can_add` ⟺ `with_span` не бросит; исходный `Schedule` неизменен).
- **Acceptance / golden (§12.3):** сценарий переговорки §7.4 дословно
  (конфликт Standup×Design review; свободные окна `[11–14)`,`[15–18)`; `at(09:45)` → оба).
- **Граничные кейсы (§12.2):** смежные не конфликтуют; DST весна/осень; вхождение `expand`
  на границе окна по семантике пересечения §9; FORBID отклоняет пересечение и не меняет
  исходный `Schedule`; round-trip JSON для JSON-точных `data`; смешение naive/aware →
  `TimezoneMismatchError`; и др. (перечень в §12.2).
- **Doctest:** примеры в docstring'ах исполняются в CI (`pytest --doctest-modules`, §13/§15).
- Проект — библиотека, e2e/UI-тестов нет; строгий тип-чек (`mypy --strict`) заменяет их
  как контрактную проверку.

## Progress Tracking

- Отмечать выполненное `[x]` сразу по завершении (не пакетно).
- Новые обнаруженные задачи — с префиксом ➕. Блокеры — с префиксом ⚠️.
- Держать план синхронным с фактической работой; при отклонении scope — править план.

## What Goes Where

- **Implementation Steps (`[ ]`):** всё автоматизируемое агентом — код, тесты, конфиги,
  ADR-файлы, локальные прогоны (`pip install -e .`, `pytest`, `mkdocs build --strict`,
  `python -m build`, `twine check`).
- **Post-Completion (без чекбоксов):** внешние действия — настройки GitHub-репозитория
  (Branch Protection, Pages), настройка PyPI Trusted Publisher, `git push`/merge,
  пуш тега `v0.1.0`, деплой на Pages, проверка `pip install chronoset` из PyPI.
  «Готово, когда» этапов, требующее внешних систем, живёт здесь; автоматизируемая часть —
  финальными чекбоксами последней задачи этапа.

## Implementation Steps

*── Этап Э0: каркас и инфраструктура (§16.2 Э0). Готовит установку/CI/ADR-практику. ──*

### Task 1: [Э0] Раскладка пакета, pyproject.toml, LICENSE

**Файлы:** `pyproject.toml`, `LICENSE`, `src/chronoset/__init__.py`, `src/chronoset/{span,schedule,relations,algorithms,serialization,recurrence,exceptions}.py`, `src/chronoset/py.typed`, `tests/test_smoke.py`

**Спец:** docs/spec/chronoset-v1.md — §5, §14, §16.2 Э0, §6 (ADR-008 MIT)

- [x] создать `src`-layout: пустые модули по §5 с docstring-заглушками; `py.typed` (PEP 561, пустой файл)
- [x] `pyproject.toml` (hatchling, PEP 621): `name="chronoset"`, `version="0.1.0"`, `requires-python=">=3.10"`, `license="MIT"`, `dependencies=["typing_extensions>=4.4"]`, extras `recurrence=["python-dateutil>=2.8"]` и `dev=["pytest","hypothesis","pytest-cov","mypy","ruff"]`, `[project.urls]` по §14
- [x] `LICENSE` — текст MIT; `__init__.py` — пустой публичный фасад с `__version__` и `__all__` (наполняется по мере этапов)
- [x] `LICENSE`/поле лицензии зафиксировать ADR-0009 (спека ADR-008, §6) со статусом `Accepted`
- [x] написать `tests/test_smoke.py`: `import chronoset` работает; `chronoset.__version__ == "0.1.0"`
- [x] выполнить `pip install -e .[dev]`; прогнать `ruff check`, `ruff format --check`, тривиальный `pytest` — зелёное перед следующей задачей

### Task 2: [Э0] Конфигурация качества (ruff, mypy --strict, pytest, coverage, pre-commit)

**Файлы:** `pyproject.toml` (секции инструментов), `.pre-commit-config.yaml`

**Спец:** docs/spec/chronoset-v1.md — §12, §12.5, §13

- [x] настроить `ruff` (check + format) и `mypy` в режиме `--strict` на `src/chronoset`
- [x] настроить `pytest` (в т.ч. `--doctest-modules`) и `pytest-cov` с порогом покрытия ядра **≥95%** (`--cov-fail-under=95` на `span,schedule,algorithms,relations,serialization`); Hypothesis-профиль для CI
- [x] `.pre-commit-config.yaml`: `ruff`, `ruff-format`, `mypy`, `check-toml`, `end-of-file-fixer`, `trailing-whitespace` (§13)
- [x] написать тест-заглушку, подтверждающий, что раннер и coverage-плагин видят пакет (напр. тривиальный property-тест Hypothesis)
- [x] прогнать `mypy --strict`, `ruff check`, `ruff format --check`, `pytest` на каркасе — зелёное перед следующей задачей

### Task 3: [Э0] ADR-практика, журнал вопросов, PR-гейт

**Файлы:** `docs/adr/0001-record-architecture-decisions.md`, `docs/adr/TEMPLATE.md`, `docs/adr/README.md`, `.github/pull_request_template.md`

**Спец:** docs/spec/chronoset-v1.md — §13, §6, §17, §17.7, §18

- [x] `0001-record-architecture-decisions.md` (формат MADR/Nygard): формализует саму практику ведения ADR; статус `Accepted`
- [x] `TEMPLATE.md` — шаблон ADR со статусами `Proposed → Accepted → Superseded/Deprecated` (со ссылкой на заменяющий)
- [x] `docs/adr/README.md` — индекс ADR + **журнал открытых/закрытых вопросов**; занести стартовые открытые вопросы §17.7 (смежность в `busy`, включительность `min_duration`, `intersection`→None, порядок пары в `conflicts`) как открытые (закрываются на Э4); зафиксировать таблицу-соответствие нумерации: `0001`=практика, `0002…0011`=решения §6 (ADR-001…010 по порядку), `0012+`=решения §17
- [x] сидировать `0002…0011` как `Proposed`-заготовки из §6 (по одному файлу на решение; каждая переводится в `Accepted` в своём этапе)
- [x] `.github/pull_request_template.md` с обязательным чек-боксом «ADR добавлен/обновлён, либо изменение не архитектурное» (§13 гейт)
- [x] прогнать линтеры/`mypy`; тривиальный `pytest` зелёный перед следующей задачей

### Task 4: [Э0] CI/CD workflows и каркас MkDocs (критерий готовности Э0)

**Файлы:** `.github/workflows/{ci,docs,release}.yml`, `.github/dependabot.yml`, `mkdocs.yml`, `docs/index.md`

**Спец:** docs/spec/chronoset-v1.md — §13, §15, §16.2 Э0

- [x] `ci.yml`: на PR/push — `ruff check` → `ruff format --check` → `mypy --strict` → `pytest --cov` (doctest + порог ≥95%) → `python -m build` → `twine check`; матрица Python `3.10–3.14` × `{ubuntu, macos, windows}`; отдельный job «core-only» (установка **без** dateutil)
- [x] `docs.yml`: на PR — `mkdocs build --strict` (гейт битых ссылок/примеров); на `main` — build + деплой на GitHub Pages
- [x] `release.yml`: по тегу `vX.Y.Z` — сборка → публикация на PyPI через Trusted Publishing (OIDC), с предварительным прогоном на TestPyPI
- [x] `dependabot.yml` (зависимости + GitHub Actions); `mkdocs.yml` (Material + `mkdocstrings`, `site_url`/`repo_url` по §15) + `docs/index.md`
- [x] проверочные пункты **Готово-когда Э0**: `pip install -e .[dev]` ставится; `import chronoset` работает; тривиальный `pytest` зелёный; `mkdocs build --strict` проходит; ADR-0001 в статусе `Accepted`
- [x] прогнать линтеры/`mypy`/`pytest`/`mkdocs build --strict` локально — зелёное перед следующей задачей
      *(Branch Protection и включение Pages — внешние действия, см. Post-Completion.)*

*── Этап Э1: `Span` — чистое ядро (§16.2 Э1). stdlib only. ──*

### Task 5: [Э1] Иерархия исключений (§11)

**Файлы:** `src/chronoset/exceptions.py`, `src/chronoset/__init__.py`, `tests/test_exceptions.py`

**Спец:** docs/spec/chronoset-v1.md — §11

- [x] написать тесты: каждое исключение наследует `ChronosetError`; `ConflictError` несёт атрибуты `incoming` и `existing`
- [x] реализовать `ChronosetError`, `InvalidSpanError`, `TimezoneMismatchError`, `ConflictError(incoming, existing)`, `RecurrenceError` (§11)
- [x] экспортировать исключения через публичный фасад `__init__.py`
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 6: [Э1] `Span` — каркас, инварианты, `duration` (ADR-002/003/010)

**Файлы:** `src/chronoset/span.py`, `src/chronoset/__init__.py`, `tests/test_span_invariants.py`

**Спец:** docs/spec/chronoset-v1.md — §7.1, §4, §6 (ADR-002/003/010), §17.6, §12.4.1

- [x] написать тесты (Red): `test_span_rejects_non_positive_duration` (`end <= start` → `InvalidSpanError`, §12.4.1); валидный span создаётся; `duration` возвращает `timedelta`
- [x] написать тесты краёв: смешение naive/aware в одном `Span` (`start` aware, `end` naive) → `TimezoneMismatchError` (§17.6, span-уровень)
- [x] реализовать `Span(Generic[T])` как `@dataclass(frozen=True, slots=True)` с полями `start`/`end`/`data`; `T = TypeVar("T", default=None)` через `typing_extensions` (PEP 696, ADR-010); дефолт поля — точечный `cast(T, None)`
- [x] реализовать `__post_init__` (инварианты `end > start`, согласованность tz) и `@property duration`; добавить сигнатуры-заглушки `to_dict`/`from_dict` (полная реализация — Э5)
- [x] зафиксировать ADR: `0003` (спека ADR-002 иммутабельность), `0004` (ADR-003 позиция=datetime), `0011` (ADR-010 typing_extensions/PEP 696) → статус `Accepted`
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 7: [Э1] `Span` — геометрия: `overlaps`/`contains_point`/`abuts`/`intersection` (ADR-001)

**Файлы:** `src/chronoset/span.py`, `tests/test_span_geometry.py`

**Спец:** docs/spec/chronoset-v1.md — §7.1, §6 (ADR-001), §17.5, §17.7, §12.4.2

- [x] написать тесты (Red): `test_two_spans_overlap` (§12.4.2); `overlaps` истинно при положительном пересечении и ложно для смежных `[09,10)`/`[10,11)` (полуоткрытость, ADR-001)
- [x] написать тесты краёв: `contains_point` по полуоткрытости (`start <= t < end`, конец не входит); `abuts` истинно для стыка без пересечения; `intersection` смежных/непересекающихся → `None` (§17.7); коммутативность `a.intersection(b) == b.intersection(a)`
- [x] реализовать `overlaps`, `contains_point`, `abuts`, `intersection(other) -> Span[None] | None`
- [x] зафиксировать ADR `0002` (спека ADR-001 полуоткрытые интервалы) → статус `Accepted`
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 8: [Э1] `Span` — равенство, хеш, `with_data` (§17.1–17.2; критерий готовности Э1)

**Файлы:** `src/chronoset/span.py`, `tests/test_span_equality.py`

**Спец:** docs/spec/chronoset-v1.md — §7.1, §17.1, §17.2, §18 №11

- [x] написать тесты (Red): равенство по `(start, end, data)` — две брони на одно время с разными `data` **различны** (§17.1); `data` сравнивается `==` покомпонентно для `dict`/`list`
- [x] написать тесты хеша: при хешируемых `data` (строка/число/кортеж) `Span` кладётся в `set`/ключ `dict`; при нехешируемых `data` (`dict`) `hash(span)` бросает `TypeError` — ожидаемо (§17.2); `__hash__` не отключён
- [x] написать тесты `with_data`: возвращает `Span[U]` c новыми метаданными, прочие поля сохранены
- [x] реализовать `with_data(data: U) -> Span[U]`; равенство/хеш — поведение frozen dataclass по умолчанию (контракт кортежа полей)
- [x] зафиксировать ADR по §17.1–17.2 (`0012` равенство `Span`, `0013` хешируемость `Span`) → `Accepted`; закрыть соответствующие записи журнала
- [x] **Готово-когда Э1:** модульные и property-тесты `Span` зелёные; покрытие `span.py` ≥95%; ADR §17.1–17.2 `Accepted` — проверить прогоном `pytest --cov` + `mypy --strict` + `ruff` перед следующей задачей

*── Этап Э2: отношения Аллена (§16.2 Э2). ──*

### Task 9: [Э2] `AllenRelation` — enum из 13 значений и `.inverse`

**Файлы:** `src/chronoset/relations.py`, `src/chronoset/__init__.py`, `tests/test_allen_enum.py`

**Спец:** docs/spec/chronoset-v1.md — §7.3, §17.5

- [x] определить `AllenRelation(Enum)` — 13 значений по §7.3 (`BEFORE`…`AFTER`)
- [x] написать тесты: `.inverse` для всех 13 по таблице §17.5 (`BEFORE↔AFTER`, `MEETS↔MET_BY`, `OVERLAPS↔OVERLAPPED_BY`, `STARTS↔STARTED_BY`, `DURING↔CONTAINS`, `FINISHES↔FINISHED_BY`, `EQUALS↔EQUALS`); инволютивность `r.inverse.inverse == r`
- [x] реализовать `@property inverse`; экспортировать `AllenRelation` через фасад
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 10: [Э2] `Span.relation()` по таблице §17.5 (критерий готовности Э2)

**Файлы:** `src/chronoset/span.py`, `src/chronoset/relations.py`, `tests/test_allen_relation.py`

**Спец:** docs/spec/chronoset-v1.md — §7.1, §17.5, §12.1

- [x] написать тесты всех 13 ветвей по условиям §17.5, включая случаи равных концов (`STARTS`/`STARTED_BY`/`FINISHES`/`FINISHED_BY`/`EQUALS`/`MEETS`/`MET_BY`)
- [x] написать property-тесты (§12.1): для любой пары выполняется **ровно одно** из 13; `a.relation(b)` обратно `b.relation(a)`
- [x] написать тест привязки: `overlaps` истинно ровно для **девяти** отношений — всех, кроме `BEFORE`,`MEETS`,`MET_BY`,`AFTER` (согласованность с ADR-001, §17.5)
- [x] реализовать `Span.relation(other) -> AllenRelation` строго по таблице §17.5
- [x] зафиксировать ADR `0014` по §17.5 (таблица Аллена, полуоткрытость) → `Accepted`
- [x] **Готово-когда Э2:** property «ровно одно из 13» и «обратность» зелёные; покрыты все 13 ветвей включая равные концы; ADR §17.5 `Accepted` — проверить прогоном `pytest --cov` + `mypy --strict` + `ruff`

*── Этап Э3: `Schedule` — хранение, политика, запросы (§16.2 Э3). ──*

### Task 11: [Э3] `Schedule` — конструктор, сортировка, единообразие tz, доступ (ADR-004)

**Файлы:** `src/chronoset/schedule.py`, `src/chronoset/__init__.py`, `tests/test_schedule_storage.py`

**Спец:** docs/spec/chronoset-v1.md — §7.2, §4, §6 (ADR-004), §17.4, §17.6, §10

- [x] написать тесты (Red): сортировка по ключу `(start, end)`; при равных `(start, end)` — стабильный порядок добавления (§17.4); `__iter__`/`__len__`/`__getitem__`; `bounds()` = `(мин start, макс end)`, для пустого → `None`
- [x] написать тесты краёв: смешение naive/aware в `Schedule` → `TimezoneMismatchError`; разные IANA-зоны среди aware — допускаются (§17.6, §10); пустой `Schedule` — режим tz ещё не зафиксирован (§17.6)
- [x] реализовать `Schedule(Generic[T])`: хранение — отсортированный список-мультимножество (перекрытия сохраняются, ADR-004); стабильная сортировка; проверка единообразия tz по всему расписанию
- [x] реализовать `__iter__`/`__len__`/`__getitem__`/`bounds`
- [x] зафиксировать ADR `0005` (спека ADR-004 мультимножество) и ADR по §17.4/§17.6 (`0015` порядок хранения, `0016` tz в `Schedule`) → `Accepted`
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 12: [Э3] `ConflictPolicy`, инвариант FORBID при конструировании, `can_add` (ADR-009)

**Файлы:** `src/chronoset/schedule.py`, `src/chronoset/__init__.py`, `tests/test_conflict_policy.py`

**Спец:** docs/spec/chronoset-v1.md — §7.2, §6 (ADR-009), §4, §11, §12.2

- [x] написать тесты (Red): `policy` по умолчанию `ALLOW` — пересечения во входе разрешены (мультимножество); конструирование `FORBID` из пересекающихся данных → `ConflictError`; `FORBID` из смежных `[09,10)`/`[10,11)` — ок (§12.2)
- [x] написать тесты `can_add`: в `FORBID` — истинно ⟺ слот поместится без пересечения; в `ALLOW` — всегда `True`
- [x] определить `ConflictPolicy(Enum)` (`ALLOW`/`FORBID`) и свойство `policy`; экспортировать через фасад
- [x] реализовать проверку инварианта FORBID при конструировании (пересечения → `ConflictError` с `incoming`/`existing`) и метод `can_add`
- [x] зафиксировать ADR `0010` (спека ADR-009 политика конфликтов на уровне `Schedule`) → `Accepted`
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 13: [Э3] Иммутабельные трансформации: `with_span`/`with_spans`/`without`/`filter`

**Файлы:** `src/chronoset/schedule.py`, `tests/test_schedule_transforms.py`

**Спец:** docs/spec/chronoset-v1.md — §7.2, §17.1, §18 №11, §12.1, §12.2

- [x] написать тесты (Red): `with_span`/`with_spans` возвращают **новый** `Schedule` с той же `policy`; `filter(predicate)` — запрос по метаданным (напр. `team == "backend"`)
- [x] написать тесты FORBID (§12.2, §12.1): `with_span` пересекающегося → `ConflictError`, **исходный `Schedule` неизменен**; `with_spans` — всё-или-ничего; property `can_add(span)` ⟺ `with_span(span)` не бросит
- [x] написать тесты `without` (§17.1, §18 №11): удаляет **все** равные вхождения (`Schedule([a, a]).without(a)` → пусто); работает одинаково при `ALLOW` и `FORBID` (§12.2)
- [x] реализовать `with_span`/`with_spans` (проверка политики, иммутабельность), `without` (удаление всех равных, от политики не зависит), `filter`
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 14: [Э3] Равенство `Schedule` и запросы `at`/`overlapping` (критерий готовности Э3)

**Файлы:** `src/chronoset/schedule.py`, `tests/test_schedule_equality_queries.py`

**Спец:** docs/spec/chronoset-v1.md — §7.2, §17.3, §17.6, §12.1

- [x] написать тесты равенства (§17.3): равны при совпадении **мультимножества** span'ов (независимо от порядка добавления) **и** `policy`; различие `policy` → не равны; сравнение без хеширования span'ов (группировка по `(start, end)`, затем `==`) — работает и при нехешируемых `data`
- [x] написать property-тест корректности `at` (§12.1): каждый возвращённый `Span` содержит точку; ни один невозвращённый — не содержит
- [x] написать тесты `overlapping` (пересекающие диапазон) и краёв awareness: `at(t)`/`overlapping(start, end)` при несовпадении awareness аргумента с режимом → `TimezoneMismatchError` (§17.6), а не «голый» `TypeError`
- [x] реализовать `__eq__` (мультимножество + `policy`), `at(t) -> list[Span[T]]` (все содержащие точку), `overlapping(start, end)`; использовать `bisect` по началам как отправную точку поиска кандидатов (ADR-007)
- [x] зафиксировать ADR по §17.3 (`0017` равенство `Schedule`) → `Accepted`; подтвердить `Accepted` у §17.4/§17.6/ADR-009
- [x] **Готово-когда Э3:** тесты запросов и property (корректность `at`; равенство независимо от порядка; инвариант FORBID и `can_add`↔`with_span`) зелёные; покрытие `schedule.py` ≥95%; ADR §17.3–17.4/§17.6/ADR-009 `Accepted` — проверить прогоном

*── Этап Э4: анализ — sweep-line (§16.2 Э4). ──*

### Task 15: [Э4] `conflicts` / `is_conflict_free` (sweep-line, O(n log n))

**Файлы:** `src/chronoset/algorithms.py`, `src/chronoset/schedule.py`, `tests/test_conflicts.py`

**Спец:** docs/spec/chronoset-v1.md — §7.2, §6 (ADR-007), §17.5, §17.7, §12.1, §12.4.4

- [x] написать property-тест `test_conflicts_symmetry` (§12.4.4, §12.1): пара `{a, b}` в `conflicts()` ровно один раз (с точностью до порядка) ⟺ `a.overlaps(b)`; вхождение не конфликтует само с собой
- [x] написать тесты краёв: смежные `[09,10)`/`[10,11)` **не** конфликтуют (§12.2); полностью вложенные и полностью совпадающие — конфликтуют; пустое расписание и один интервал → `[]`; порядок в паре — раньше по `(start, end)`, затем второй (§17.7)
- [x] реализовать `conflicts() -> list[tuple[Span, Span]]` заметающей прямой за O(n log n) (ADR-007, без O(n²)) и `is_conflict_free()`
- [x] зафиксировать ADR `0008` (спека ADR-007 sweep-line, интервальное дерево отложено) → `Accepted`
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 16: [Э4] `busy(data_reducer=None)` — слияние занятости (§18 №10)

**Файлы:** `src/chronoset/algorithms.py`, `src/chronoset/schedule.py`, `tests/test_busy.py`

**Спец:** docs/spec/chronoset-v1.md — §7.2, §18 №10, §17.7, §12.1

- [x] написать property-тесты (§12.1): идемпотентность `busy(busy(s)) == busy(s)`; `busy(s).is_conflict_free() is True`
- [x] написать тесты семантики: сливает пересекающиеся **и смежные** (contiguous) интервалы в единый блок (§17.7); без reducer'а → `Schedule[None]` (метаданные отброшены у **всех**); с reducer'ом → `Schedule[T]` (слитые комбинируются reducer'ом, одиночные сохраняют свои, §18 №10); `policy` результата наследуется от исходного
- [x] реализовать `busy(data_reducer=None)` на sweep-line
- [x] занести в журнал и закрыть тестом решение §17.7 «смежность в `busy`» (обновить `docs/adr/README.md`)
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 17: [Э4] `free_slots(within, min_duration)` + golden §7.4 (критерий готовности Э4)

**Файлы:** `src/chronoset/algorithms.py`, `src/chronoset/schedule.py`, `tests/test_free_slots.py`, `tests/test_acceptance_meeting_room.py`

**Спец:** docs/spec/chronoset-v1.md — §7.2, §9, §17.7, §12.1, §12.2, §12.3, §12.4.3, §7.4

- [x] написать golden-тест `test_free_slots_meeting_room` (§12.4.3, §12.3, §7.4): расписание переговорки → свободные окна `[11:00–14:00)`, `[15:00–18:00)` дословно; `conflicts()` = Standup×Design review; `at(09:45)` → оба
- [x] написать property-тесты (§12.1): партиция `free_slots(within) ∪ (busy(s) ∩ within) = within` без взаимных пересечений (при `min_duration=None`); ни одно окно не короче `min_duration`
- [x] написать тесты краёв (§12.2): `free_slots` на полностью занятом окне → `[]`; на пустом расписании → весь `within`; порог `min_duration` **включителен** (`>=`); окна обрезаются по границам `within`; несовпадение awareness `within` → `TimezoneMismatchError`
- [x] реализовать `free_slots(within, min_duration=None) -> list[Span[None]]` на sweep-line (обрезка по границам, порог включительно)
- [x] занести в журнал и закрыть тестом решение §17.7 «включительность `min_duration`» (обновить `docs/adr/README.md`)
- [x] **Готово-когда Э4:** property-партиция, идемпотентность `busy`, симметрия `conflicts` зелёные; golden §7.4 проходит дословно; решения §17.7 занесены и закрыты тестами; покрытие `algorithms.py` ≥95% — проверить прогоном

*── Этап Э5: сериализация JSON (§16.2 Э5). ──*

### Task 18: [Э5] `Span.to_dict` / `Span.from_dict` (ISO 8601, aware/naive)

**Файлы:** `src/chronoset/serialization.py`, `src/chronoset/span.py`, `tests/test_span_serialization.py`

**Спец:** docs/spec/chronoset-v1.md — §7.1, §8

- [x] написать тесты (Red): round-trip aware-`Span` (ISO 8601 **со смещением**); round-trip naive-`Span` (без смещения) — awareness сохраняется
- [x] написать тесты `data`: сериализация «как есть» для JSON-точных `data`; парные `data_encoder`/`data_decoder` для прочих типов (§8)
- [x] реализовать `Span.to_dict(data_encoder=None)` и `Span.from_dict(d, data_decoder=None)` (§7.1)
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 19: [Э5] `Schedule.to_json` / `from_json` + round-trip property (критерий готовности Э5)

**Файлы:** `src/chronoset/serialization.py`, `src/chronoset/schedule.py`, `tests/test_schedule_json.py`

**Спец:** docs/spec/chronoset-v1.md — §7.2, §8, §17.3, §17.4, §12.1, §12.2

- [x] написать golden-тест формата (§8): поля `version=1`, `policy`, `spans[]`; порядок span'ов по `(start, end)` (§17.4)
- [x] написать property round-trip (§12.1, §12.2): `from_json(to_json(s)) == s` для **JSON-точных** `data` (Hypothesis-стратегия генерирует `str`/числа/`bool`/`None`/`dict`/`list` из них — **без** кортежей, `datetime`, `set`); включая совпадение `policy` (§17.3), aware и naive, нехешируемые `dict`-`data`
- [x] написать тесты краёв: неизвестная `version` → понятная реакция; отсутствие поля `policy` → `allow` (§8)
- [x] реализовать `Schedule.to_json(data_encoder=None, indent=None)` и `from_json(s, data_decoder=None)` (сохранение `policy`, поле `version`, хуки encoder/decoder)
- [x] **Готово-когда Э5:** property round-trip зелёный (aware/naive и нехешируемые `data`); покрытие `serialization.py` ≥95% — проверить прогоном `pytest --cov` + `mypy --strict` + `ruff`

*── Этап Э6: повторения — extra `[recurrence]` (§16.2 Э6). ──*

### Task 20: [Э6] `expand()` — ядро обёртки над `dateutil.rrule` (ADR-006)

**Файлы:** `src/chronoset/recurrence.py`, `tests/test_recurrence_core.py`

**Спец:** docs/spec/chronoset-v1.md — §9, §6 (ADR-006), §11, §5

- [x] написать тесты (Red): базовый `expand("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", dtstart, duration, data, within)` → `Schedule[dict]` с по одному `Span` на вхождение; принимает и строку RRULE, и готовый `dateutil.rrule.rruleset` (EXDATE/RDATE)
- [x] написать тесты границ и ошибок: бесконечное правило без `within`/`count` → `RecurrenceError` (§9); ленивый импорт — при отсутствии `python-dateutil` понятная ошибка с подсказкой `pip install chronoset[recurrence]` (§5); параметр `policy` по умолчанию `ALLOW`, `policy=FORBID` при пересечении вхождений → `ConflictError` (§9)
- [x] реализовать `expand(rule, *, dtstart, duration, data=None, within=None, count=None, policy=ALLOW)`: материализация точек rrule в `Span` с длительностью и метаданными; ленивый импорт dateutil
- [x] зафиксировать ADR `0007` (спека ADR-006 recurrence как extra) → `Accepted`
- [x] прогнать `pytest --cov` (ядро ≥95%) + `mypy --strict` + `ruff` — зелёное перед следующей задачей

### Task 21: [Э6] DST и семантика окна `within` по пересечению (критерий готовности Э6)

**Файлы:** `src/chronoset/recurrence.py`, `tests/test_recurrence_dst.py`, `tests/test_core_without_dateutil.py`

**Спец:** docs/spec/chronoset-v1.md — §9, §10, §18 №13, §12.2

- [x] написать DST-тесты (§10, §12.2): разворачивание по **настенному** времени в зоне `dtstart` — «09:00 ежедневно» сохраняет настенные 09:00 через весенний и осенний переход Europe/Amsterdam (2026-03-29); смещение меняется CET↔CEST *(`test_recurrence_dst.py::test_expand_daily_preserves_wall_clock_across_spring_forward` / `..._autumn_back`)*
- [x] написать тест вхождения, **самого пересекающего** переход (§10.3, §12.2): старт 01:30, `duration=2h` при переходе в 02:00 — настенная длительность ровно `duration`, абсолютная отличается *(`::test_occurrence_straddling_spring_keeps_wall_duration_not_absolute`; зеркальный осенний — `..._autumn_...`)*
- [x] написать тест семантики окна (§9, §12.2): вхождение, **начавшееся до `within` и заканчивающееся внутри**, — включается (семантика пересечения); у rrule берутся вхождения со стартом в `[within_start − duration, within_end)` (§18 №13); вхождения по границам **не обрезаются** *(`::test_within_includes_occurrence_started_before_window`, `::test_within_does_not_clip_occurrences_at_boundaries`, `::test_within_excludes_occurrence_ending_exactly_at_window_start`)*
- [x] написать тест «ядро без dateutil» (`tests/test_core_without_dateutil.py`): `import chronoset` и ядро работают при отсутствии `python-dateutil` (симулировать `ImportError` монкипатчем); обращение к recurrence-слою → понятная ошибка *(3 теста; сам модуль `chronoset.recurrence` импортируется лениво — сознательное решение Task 20, иначе `--doctest-modules`/core-only-сбор падали бы; понятная `RecurrenceError` с подсказкой `pip install chronoset[recurrence]` возникает при вызове `expand()`)*
- [x] реализовать окно `within` по пересечению и настенную арифметику `end = dtstart + duration` в зоне события *(реализовано в Task 20; Task 21 закрепляет тестами — настенная арифметика опирается на сложение aware-`datetime` с одним `tzinfo`, дающее вычитание по настенным полям)*
- [x] **Готово-когда Э6:** DST-тесты весна/осень зелёные; «бесконечное правило без границы → ошибка»; «вхождение до окна включено»; ядро ставится и импортируется без `dateutil` — проверить прогоном `pytest --cov` + `mypy --strict` + `ruff` *(452 passed; покрытие ядра 100%; ruff/format/mypy — чисто)*

*── Этап Э7: документация и релиз (§16.2 Э7). ──*

### Task 22: [Э7] README, MkDocs, doctest

**Файлы:** `README.md`, `docs/*.md`, `mkdocs.yml`

**Спец:** docs/spec/chronoset-v1.md — §1, §15, §7.4, §18, §13

- [x] написать `README.md`: (1) дисклеймер «это НЕ планировщик задач» + тэглайн §1; (2) таблица семи операций (conflicts, busy, free_slots, at, overlapping, filter, relation); (3) quickstart-сценарий §7.4; (4) ссылка на сравнение с `portion`/`intervaltree`/`pandas`; политика стабильности pre-1.0
- [x] наполнить MkDocs (Material + `mkdocstrings`): страницы API-референса по модулям §5, руководство, страница tz/DST (§10), страница recurrence (§9) *(`docs/reference/{index,span,schedule,relations,algorithms,serialization,recurrence,exceptions}.md`, `docs/{guide,timezones,recurrence}.md`; nav в `mkdocs.yml`)*
- [x] написать/подключить doctest примеров §7.4 в docstring'ах — исполняются в `ci.yml` через `pytest --doctest-modules` (§13/§15) *(quickstart §7.4 — doctest в `chronoset/__init__.py`; для корректного code-block-рендера mkdocstrings секции `Example:`→`Examples:` во всех модулях — griffe распознаёт только множественное число как examples-секцию)*
- [x] проверить `pytest` (включая doctest quickstart §7.4) и `mkdocs build --strict` локально — оба зелёные *(453 passed; `mkdocs build --strict` exit 0, ноль warning)*
- [x] прогнать `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей *(покрытие ядра 100%; mypy — чисто; ruff check + format — чисто)*

### Task 23: [Э7] CHANGELOG, аудит ADR/журнала, готовность релиза (критерий готовности Э7)

**Файлы:** `CHANGELOG.md`, `docs/adr/*`, `docs/adr/README.md`, `pyproject.toml`

**Спец:** docs/spec/chronoset-v1.md — §13, §14, §16.2 Э7, §18

- [x] написать `CHANGELOG.md` (первый релиз `0.1.0`, Keep a Changelog); подтвердить `version="0.1.0"` в `pyproject.toml` (SemVer старт, §13) *(Keep a Changelog 1.1.0 + SemVer + политика pre-1.0; секция `[0.1.0]` покрывает весь scope §16.1. `version` — `dynamic` из `src/chronoset/__init__.py::__version__ = "0.1.0"`; сборка дала `chronoset-0.1.0`)*
- [x] аудит ADR: все ADR (`0001…`) в статусе `Accepted` (или `Superseded` со ссылкой); в журнале `docs/adr/README.md` нет блокеров — только осознанно отложенное в V1.x/V2 *(все 17 ADR `0001…0017` — `Accepted`; журнал: Q1–Q4 закрыты тестами/ADR, единственный открытый Q5 — осознанно отложенный пересмотр min Python в V1.x, не блокер)*
- [x] локально прогнать `python -m build` + `twine check dist/*` — пакет собирается и валиден *(sdist+wheel `0.1.0`, Metadata 2.4/PEP 639; `twine check` — `PASSED` без предупреждений. Добавлено `readme = "README.md"` в `[project]` — иначе карточка PyPI пуста; локальный `twine` требовал `packaging>=24.2` для валидации PEP 639, в CII ставится свежим)*
- [x] проверить готовность `release.yml` (тег `vX.Y.Z` → TestPyPI → PyPI Trusted Publishing) и корректность `[project.urls]`/классификаторов *(`release.yml`: `v*.*.*` → build → TestPyPI → PyPI, Trusted Publishing/OIDC с environments; `[project.urls]` Homepage/Documentation/Issues/Changelog по §14; классификаторы — Alpha, Python 3.10–3.14, `Typing :: Typed`)*
- [x] прогнать полный `pytest --cov` + `mypy --strict` + `ruff` — зелёное перед следующей задачей *(453 passed; покрытие ядра 100%; `mypy --strict` — 30 файлов без ошибок; `ruff check` + `ruff format --check` — чисто)*
      *(Пуш тега `v0.1.0`, публикация на PyPI/TestPyPI, деплой Pages — внешние, см. Post-Completion.)*

### Task 24: Финальная приёмка V1.0

**Файлы:** весь `src/chronoset/`, `tests/`

**Спец:** docs/spec/chronoset-v1.md — §16.1, §12.1, §12.3, §7.4

- [x] проверить, что реализован весь scope §16.1 «V1.0» и **ничего** из отложенного V1.x/V2 не просочилось (pandas/iCal/интервальное дерево/`Builder`/дженерик позиции/мгновенные интервалы/`clip`) *(весь операционный набор на месте: `conflicts`/`is_conflict_free`/`busy`/`free_slots`/`at`/`overlapping`/`filter`/`relation` + хранение/трансформации/policy/JSON/`expand`. Отложенное отсутствует: grep по pandas/IntervalIndex/ical/intervaltree/Builder/clip/workalendar пуст (единственные вхождения «RFC 5545 RRULE» в `recurrence.py` — легитимный вход повторений); мгновенные интервалы запрещены инвариантом `end > start` в `Span.__post_init__`; позиция — только `datetime` (`start`/`end: datetime`, дженерик лишь по `T`, ADR-003); `expand` без параметра `clip` — отложен в V1.x (комментарий в `recurrence.py`))*
- [x] прогнать полный набор тестов + все property-инварианты §12.1 + acceptance/golden §7.4 (§12.3) — зелёное *(453 passed, 0 skipped; golden §7.4 — `tests/test_acceptance_meeting_room.py` 5/5 PASSED дословно: `free_slots`→`[11–14)`,`[15–18)`, конфликт Standup×Design review, `at(09:45)`→оба, backend-`filter`, FORBID; 36 Hypothesis-`@given` property-тестов §12.1 в 13 файлах — идемпотентность `busy`, симметрия `conflicts`, партиция `free_slots`, «ровно одно из 13» Аллена, round-trip JSON, равенство `Schedule` независимо от порядка)*
- [x] проверить агрегированное покрытие ядра (`span,schedule,algorithms,relations,serialization`) **≥95%** *(агрегат по 5 core-модулям = 100%, branch-coverage; `--cov-fail-under=95` пройден: span 100%, schedule 100%, algorithms 100%, relations 100%, serialization 100%)*
- [x] прогнать `mypy --strict` по всему пакету и `ruff check` + `ruff format --check` — без замечаний *(`mypy --strict`: Success, no issues in 30 source files; `ruff check`: All checks passed; `ruff format --check`: 30 files already formatted)*
- [x] финальная фиксация: журнал вопросов закрыт либо содержит только осознанно отложенное; переместить план в `docs/plans/completed/` (ralphex делает это автоматически) *(журнал `docs/adr/README.md`: Q1–Q4 (§17.7) закрыты тестами/ADR, единственный открытый Q5 — осознанно отложенный пересмотр min Python в V1.x, не блокер; все 17 ADR `0001…0017` — `Accepted`. Перемещение плана в `docs/plans/completed/` выполняет внешний цикл ralphex автоматически)*

## Technical Details

**Соответствие ADR-файлов и решений спецификации** (разрешение числовой коллизии §13 vs §6):

| Файл ADR | Решение | Источник | Фиксируется в задаче |
|---|---|---|---|
| `0001` | Практика ведения ADR | §13 | Task 3 |
| `0002` | Полуоткрытые `[start, end)` | §6 ADR-001 | Task 7 |
| `0003` | Иммутабельность (`Span`/`Schedule`) | §6 ADR-002 | Task 6 (+13) |
| `0004` | Позиция — только `datetime` | §6 ADR-003 | Task 6 |
| `0005` | Мультимножество, не множество | §6 ADR-004 | Task 11 |
| `0006` | Стратегия таймзон | §6 ADR-005 | Task 11 (+21) |
| `0007` | Повторения — extra `[recurrence]` | §6 ADR-006 | Task 20 |
| `0008` | sweep-line, без O(n²) | §6 ADR-007 | Task 15 |
| `0009` | Лицензия MIT | §6 ADR-008 | Task 1 |
| `0010` | Политика конфликтов на `Schedule` | §6 ADR-009 | Task 12 |
| `0011` | `typing_extensions` (PEP 696) | §6 ADR-010 | Task 6 |
| `0012` | Равенство `Span` | §17.1 | Task 8 |
| `0013` | Хешируемость `Span` | §17.2 | Task 8 |
| `0014` | Таблица Аллена | §17.5 | Task 10 |
| `0015` | Порядок хранения / ничьи | §17.4 | Task 11 |
| `0016` | Таймзоны в `Schedule` | §17.6 | Task 11 |
| `0017` | Равенство `Schedule` | §17.3 | Task 14 |

Решения §17.7 (смежность в `busy`, включительность `min_duration`, `intersection`→None,
порядок пары в `conflicts`) ведутся как записи журнала `docs/adr/README.md` и закрываются
тестами на Э1/Э4.

**Ключевые контракты:**

- `T = TypeVar("T", default=None)` (PEP 696, `typing_extensions`); дефолт поля `data` —
  точечный `cast(T, None)`; типобезопасность вызывающему коду даёт именно default у TypeVar.
- Хранение `Schedule` — отсортированный по `(start, end)` список-мультимножество; сравнение
  и равенство — **без хеширования** span'ов (группировка по `(start, end)` + `==`).
- `busy`/`conflicts`/`free_slots` — заметающая прямая O(n log n); `at`/`overlapping` —
  `bisect` по началам (кандидаты за O(log n), в худшем случае линейно при сильном перекрытии).
- Ядро (`span,schedule,relations,algorithms,serialization,exceptions`) — stdlib +
  `typing_extensions`; `recurrence` импортирует `python-dateutil` **лениво**.

**Формат JSON (§8):** `{"version": 1, "policy": "allow", "spans": [{"start","end","data"}]}`;
`start`/`end` — ISO 8601 (со смещением для aware, без — для naive); round-trip гарантирован
для JSON-точных `data` либо при парных `data_encoder`/`data_decoder`.

## Post-Completion

*Внешние действия — вне чекбоксов; требуют GitHub/PyPI/сети.*

**Настройка GitHub-репозитория `dnovichkov/chronoset` (§3, §16.2 Э0 «Готово, когда»):**

- Создать/сконфигурировать ветку `main`; включить Branch Protection с обязательными
  проверками `ci` и `docs`.
- Включить GitHub Pages (деплой из workflow `docs.yml` на `main`).
- Включить Dependabot (файл `.github/dependabot.yml` уже в репозитории).

**Публикация (§13, §16.2 Э7 «Готово, когда»):**

- Настроить на PyPI **Trusted Publisher** (OIDC) с привязкой к `dnovichkov/chronoset` +
  workflow `release.yml`; аналогично на TestPyPI для предварительного прогона.
- Запушить ветку/смёржить PR, убедиться, что **вся матрица CI зелёная** на GitHub
  (Python 3.10–3.14 × ubuntu/macos/windows), включая job «core-only без dateutil».
- Прогнать релиз на **TestPyPI**, затем запушить тег `v0.1.0` → `release.yml` публикует
  на **PyPI** через Trusted Publishing.
- Проверить `pip install chronoset` и `pip install chronoset[recurrence]` из PyPI;
  `import chronoset` и `from chronoset.recurrence import expand` работают.
- Убедиться, что сайт документации задеплоен на `https://dnovichkov.github.io/chronoset`.

**Аудит (по завершении):**

- Опционально: разовый прогон мутационного тестирования (`mutmut`) по ядру (§12.5).
