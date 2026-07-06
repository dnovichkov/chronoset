"""Повторения: ``expand()`` — RRULE → ``Schedule`` поверх ``dateutil.rrule`` (extra).

Модуль превращает **точки** повторения (RFC 5545 RRULE) в **интервалы** ``Span`` с
длительностью и метаданными — то, чего ``dateutil.rrule`` сам не делает (он выдаёт лишь
моменты старта). Это фича-дифференциатор V1.0 (ADR-006, §9).

**Граница зависимостей.** ``python-dateutil`` — зависимость **extra** ``[recurrence]``,
не ядра (§5, ADR-006). Импорт dateutil — **ленивый**, внутри :func:`expand`: сам модуль
``chronoset.recurrence`` импортируется без dateutil (иначе ``--doctest-modules`` и
core-only-прогоны CI, собирающие ``src/chronoset``, падали бы на отсутствии пакета).
При вызове :func:`expand` без установленного dateutil поднимается
:class:`~chronoset.exceptions.RecurrenceError` с подсказкой
``pip install chronoset[recurrence]``.

**Обязательная граница материализации.** Разворачивание бесконечного правила требует
предела: окна ``within`` **или** ``count`` **или** собственной границы правила
(``COUNT=``/``UNTIL=`` в RRULE). Бесконечное правило без предела → ``RecurrenceError``
(§9): материализация иначе не завершилась бы.

**Семантика окна ``within`` — по пересечению** (§9, §18 №13). Вхождение попадает в
результат, если его интервал ``[start, start + duration)`` **пересекает** окно ``within``
— включая вхождения, начавшиеся до окна и заканчивающиеся внутри него (семантика
занятости: ``free_slots`` по результату не покажет ложно свободное время). У rrule
берутся вхождения со стартом в ``[within_start − duration, within_end)`` (надмножество),
затем фильтруются по фактическому пересечению; вхождения по границам **не** обрезаются
(опция ``clip`` отложена в V1.x, §16.1).

**Настенное время и DST** (§10). ``dateutil.rrule`` разворачивает в зоне ``dtstart``,
поэтому «09:00 ежедневно» сохраняет настенные 09:00 через переход, а смещение меняется
само (CET↔CEST). Конец вхождения — ``end = start + duration`` **настенной арифметикой**:
для aware-``datetime`` с одним ``tzinfo`` сложение идёт по настенным компонентам, так что
настенная длительность всегда ровно ``duration`` (абсолютная у вхождения, пересекающего
переход, отличается — зафиксировано, §10.3). DST-семантика (весна/осень, вхождение через
переход) закреплена тестами ``tests/test_recurrence_dst.py``; граница «ядро без dateutil»
— ``tests/test_core_without_dateutil.py``.

**Политика результата.** Повторения могут порождать пересекающиеся вхождения (напр.
``FREQ=HOURLY`` при ``duration=2h``), поэтому по умолчанию результат — ``Schedule`` с
``policy=ALLOW`` (§9). ``policy=FORBID`` запрашивает бесконфликтный результат: инвариант
``FORBID`` проверяет **конструктор** ``Schedule`` (ADR-009), поэтому пересечение вхождений
→ :class:`~chronoset.exceptions.ConflictError` без отдельной логики здесь.

Спецификация: docs/spec/chronoset-v1.md §9, §10, §6 (ADR-006), §11, §5, §18 №12–13.
"""

from __future__ import annotations

from itertools import islice
from typing import TYPE_CHECKING, Any

from typing_extensions import TypeVar

from chronoset.exceptions import RecurrenceError, TimezoneMismatchError
from chronoset.schedule import ConflictPolicy, Schedule
from chronoset.span import Span, _is_aware

if TYPE_CHECKING:
    from datetime import datetime, timedelta

    from dateutil.rrule import rrule, rruleset

# Дженерик по метаданным — как у ``Span``/``Schedule`` (PEP 696, ADR-010): ``expand``
# без ``data`` выводится как ``Schedule[None]``, с ``data=<X>`` — как ``Schedule[X]``.
T = TypeVar("T", default=None)

# Подсказка по установке extra — в тексте обеих ошибок отсутствия/материализации.
_INSTALL_HINT = "install the optional extra with: pip install chronoset[recurrence]"

# Умолчание метаданных: значение ``None``, но тип ``Any`` — чтобы присваивание в параметр
# типа ``T`` проходило под ``mypy --strict``, а при опущенном ``data`` работал PEP-696
# default у ``T`` (вывод ``Schedule[None]``). Читается из module-level singleton, как
# требует ruff B008 вместо ``cast(T, None)`` прямо в дефолте параметра.
_NO_DATA: Any = None


def expand(
    rule: str | rrule | rruleset,
    *,
    dtstart: datetime,
    duration: timedelta,
    data: T = _NO_DATA,
    within: tuple[datetime, datetime] | None = None,
    count: int | None = None,
    policy: ConflictPolicy = ConflictPolicy.ALLOW,
) -> Schedule[T]:
    """Развернуть RRULE в ``Schedule`` — по одному ``Span`` на вхождение (§9, ADR-006).

    Материализует точки повторения в интервалы ``[start, start + duration)`` с общими
    метаданными ``data`` и собирает их в ``Schedule`` с политикой ``policy``. ``rule`` —
    либо строка RRULE (парсится ``dateutil.rrule.rrulestr`` с данным ``dtstart``), либо
    готовый ``dateutil.rrule.rrule``/``rruleset`` (последний несёт ``EXDATE``/``RDATE`` —
    исключения и добавочные даты учитываются самим dateutil). ``python-dateutil``
    импортируется **лениво**: без установленного extra — :class:`RecurrenceError` с
    подсказкой.

    Предел материализации **обязателен** (§9): задаётся ``within`` (окно), ``count``
    (число вхождений от ``dtstart``) или собственной границей правила (``COUNT=``/``UNTIL=``).
    Бесконечное правило без предела → :class:`RecurrenceError`. При заданном ``within``
    отбираются вхождения, чей интервал **пересекает** окно (семантика пересечения, §9, §18
    №13): у rrule берётся надмножество со стартом в ``[within_start − duration, within_end)``,
    затем оно фильтруется по фактическому пересечению — так учитывается и вхождение,
    начавшееся до окна и заканчивающееся внутри него; границы **не** обрезаются.

    Конец вхождения — ``start + duration`` настенной арифметикой в зоне события (§10.3):
    настенная длительность всегда ровно ``duration``. По умолчанию ``policy=ALLOW`` —
    пересекающиеся вхождения допустимы (мультимножество); ``policy=FORBID`` требует
    бесконфликтного результата, и пересечение вхождений отклоняется :class:`ConflictError`
    (инвариант проверяет конструктор ``Schedule``, ADR-009).

    Args:
        rule: строка RRULE **или** готовый ``dateutil.rrule.rrule``/``rruleset``.
        dtstart: старт правила и зона разворачивания (настенное время, DST-корректно).
        duration: длительность каждого вхождения; конец — ``start + duration`` (§10.3).
        data: метаданные, общие для всех вхождений; по умолчанию ``None`` (PEP 696).
        within: окно ``[start, end)`` материализации по семантике пересечения (§9).
        count: предельное число вхождений от ``dtstart`` (альтернатива ``within``).
        policy: политика результата; по умолчанию :attr:`ConflictPolicy.ALLOW` (§9).

    Returns:
        ``Schedule[T]`` — по одному ``Span`` на вхождение, в порядке ``(start, end)``.

    Raises:
        ValueError: ``count`` отрицателен — число вхождений не может быть меньше нуля.
        TimezoneMismatchError: awareness концов ``within`` не совпадает с ``dtstart``
            (смешение naive/aware; §17.6, §11).
        RecurrenceError: ``python-dateutil`` не установлен; либо правило бесконечно и не
            ограничено ни ``within``, ни ``count``, ни собственной границей (§11, §9).
        ConflictError: ``policy=FORBID`` и вхождения пересекаются (§9, ADR-009).

    Examples:
        Разворачивание еженедельного стендапа в двухнедельном окне (пример
        документационный: требует extra ``[recurrence]`` и потому не исполняется
        как doctest в core-only-прогоне CI):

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
        )
        # -> Schedule[dict]: по одному Span 09:00-10:00 локального на каждый будний день
        ```
    """
    # Отрицательный ``count`` — ошибка вызова: без проверки он утёк бы в ``islice`` и дал
    # бы «голый» ``ValueError`` про ``sys.maxsize``. Сверяем до ленивого импорта, чтобы
    # реакция не зависела от наличия extra [recurrence].
    if count is not None and count < 0:
        raise ValueError(f"count must be non-negative, got {count}")

    # Awareness ``within`` сверяется с ``dtstart`` **до** материализации: иначе сравнение
    # naive/aware внутри ``rrule.between`` бросило бы «голый» ``TypeError`` вместо доменной
    # ошибки — как и везде в библиотеке (§17.6, §11). Проверяем тоже до ленивого импорта,
    # чтобы реакция не зависела от наличия extra [recurrence].
    _require_within_awareness(dtstart, within)

    # Ленивый импорт — dateutil тянется только при вызове (граница extra, §5). Импорт
    # именно здесь даёт mypy типизированные ``rrulestr``/``rruleset`` из type-stubs, а
    # отсутствие пакета превращается в доменную ошибку с подсказкой (не «голый» ImportError).
    try:
        from dateutil.rrule import rruleset, rrulestr
    except ImportError as exc:
        raise RecurrenceError(
            f"recurrence support requires the optional dependency python-dateutil; {_INSTALL_HINT}"
        ) from exc

    # Строку парсим с ``dtstart``; готовый rrule/rruleset несёт свой ``dtstart`` сам.
    rule_obj: Any = rrulestr(rule, dtstart=dtstart) if isinstance(rule, str) else rule

    starts = _occurrence_starts(
        rule_obj,
        duration=duration,
        within=within,
        count=count,
        rruleset_cls=rruleset,
    )
    # Общие ``data`` на всех вхождениях; конец — настенное ``start + duration`` (§10.3).
    spans = [Span(start, start + duration, data) for start in starts]
    return Schedule(spans, policy=policy)


def _require_within_awareness(dtstart: datetime, within: tuple[datetime, datetime] | None) -> None:
    """Сверить awareness концов ``within`` с ``dtstart``; иначе доменная ошибка (§17.6, §11).

    Вхождения разворачиваются в зоне ``dtstart``, поэтому окно ``within`` обязано быть той
    же awareness. Без этой проверки сравнение naive/aware внутри ``rrule.between`` (окно
    сопоставляется со стартами вхождений) всплыло бы «голым» ``TypeError`` — ровно тем,
    от которого библиотека защищает во всех запросах/трансформациях (§17.6). При
    ``within is None`` сверять нечего: старты берутся напрямую (``count``/граница правила),
    и смешения awareness не возникает.

    Raises:
        TimezoneMismatchError: конец ``within`` отличается по awareness от ``dtstart``.
    """
    if within is None:
        return
    reference_aware = _is_aware(dtstart)
    reference_kind = "aware" if reference_aware else "naive"
    for label, moment in (("within[0]", within[0]), ("within[1]", within[1])):
        if _is_aware(moment) != reference_aware:
            moment_kind = "aware" if not reference_aware else "naive"
            raise TimezoneMismatchError(
                "expand(): within must match dtstart's timezone awareness (§17.6): "
                f"dtstart={dtstart!r} is {reference_kind}, but {label}={moment!r} is "
                f"{moment_kind}; make both naive or both timezone-aware"
            )


def _occurrence_starts(
    rule_obj: Any,
    *,
    duration: timedelta,
    within: tuple[datetime, datetime] | None,
    count: int | None,
    rruleset_cls: type,
) -> list[datetime]:
    """Материализовать старты вхождений под обязательным пределом (§9, §18 №13).

    Порядок предпочтения предела: ``within`` (окно по пересечению) → ``count`` (число от
    ``dtstart``) → собственная граница правила. Приоритет у ``within``: при заданном окне
    ``count`` игнорируется (окно само ограничивает материализацию). Без единого предела и
    при бесконечном правиле — :class:`RecurrenceError` (материализация не завершилась бы).

    При ``within`` у rrule берётся надмножество ``between(within_start − duration,
    within_end, inc=True)`` (§18 №13), затем оно сужается до вхождений, чей интервал
    **пересекает** окно (:func:`_interval_overlaps_window`) — так строгая полуоткрытость
    отсекает стык на нижней границе, но пропускает вхождение, начавшееся до окна.

    Raises:
        RecurrenceError: правило бесконечно и не ограничено ни ``within``, ни ``count``,
            ни собственной границей (``COUNT=``/``UNTIL=``).
    """
    if within is not None:
        within_start, within_end = within
        candidates = rule_obj.between(within_start - duration, within_end, inc=True)
        return [
            start
            for start in candidates
            if _interval_overlaps_window(start, duration, within_start, within_end)
        ]
    if count is not None:
        # ``islice`` ленив — безопасен и для бесконечного правила: берёт первые ``count``.
        return list(islice(rule_obj, count))
    if not _rule_is_bounded(rule_obj, rruleset_cls):
        raise RecurrenceError(
            "cannot materialize an unbounded recurrence rule without a limit: pass "
            "within=(start, end) or count=N (an RFC 5545 COUNT/UNTIL in the rule itself "
            "also bounds it)"
        )
    # Правило конечно по построению — полная материализация завершится.
    return list(rule_obj)


def _interval_overlaps_window(
    start: datetime,
    duration: timedelta,
    within_start: datetime,
    within_end: datetime,
) -> bool:
    """Пересекает ли интервал вхождения ``[start, start + duration)`` окно ``within``? (§9).

    Пересечение — положительное и полуоткрытое (как :meth:`Span.overlaps`, ADR-001):
    ``start < within_end`` (начинается до конца окна) **и** ``within_start < start +
    duration`` (заканчивается после начала окна). Стык на нижней границе (интервал
    заканчивается ровно в ``within_start``) пересечением не считается и отбрасывается.
    """
    return start < within_end and within_start < start + duration


def _rule_is_bounded(rule_obj: Any, rruleset_cls: type) -> bool:
    """Вернуть ``True``, если правило конечно (полная материализация завершится).

    Конечность определяется собственной границей rrule — ``COUNT=`` (``_count``) или
    ``UNTIL=`` (``_until``). ``rruleset`` конечен, когда конечны **все** его rrule-компоненты
    (``_rdate``/``_exdate`` — заведомо конечные списки), включая вырожденный случай без
    rrule (``all([])`` → ``True``). Интроспекция приватных полей dateutil сознательна: она
    заменяет «зависание» на бесконечном правиле явной :class:`RecurrenceError`.
    """
    if isinstance(rule_obj, rruleset_cls):
        # ``_rrule`` — приватное поле dateutil; читаем через ``getattr`` (как ``_count``/
        # ``_until`` ниже), заодно снимая сужение ``rule_obj`` до ``object`` под mypy.
        components: Any = getattr(rule_obj, "_rrule", ())
        return all(_component_is_bounded(component) for component in components)
    return _component_is_bounded(rule_obj)


def _component_is_bounded(component: Any) -> bool:
    """Вернуть ``True``, если у rrule-компонента задана граница ``COUNT=`` или ``UNTIL=``."""
    return (
        getattr(component, "_count", None) is not None
        or getattr(component, "_until", None) is not None
    )
