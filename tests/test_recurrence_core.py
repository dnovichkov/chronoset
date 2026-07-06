"""Тесты ядра повторений: ``expand`` — обёртка над dateutil.rrule (Э6 Task 20).

Спецификация: docs/spec/chronoset-v1.md §9, §6 (ADR-006), §11, §5, §18 №12–13.

``expand`` превращает точки RRULE в интервалы ``Span`` с длительностью и метаданными и
собирает их в ``Schedule``. Здесь проверяются: разворачивание строки RRULE и готового
``rruleset`` (``EXDATE``/``RDATE``); обязательность предела материализации (бесконечное
правило без ``within``/``count`` → ``RecurrenceError``); ленивый импорт dateutil (при
отсутствии — ``RecurrenceError`` с подсказкой ``pip install chronoset[recurrence]``);
политика результата (``ALLOW`` по умолчанию — пересечения допустимы; ``FORBID`` —
``ConflictError``).

Весь модуль помечен маркером ``recurrence`` (требует extra [recurrence]); CI-job
«core-only» исключает его через ``-m "not recurrence"``. ``importorskip`` дополнительно
делает **сбор** безопасным без dateutil (пропуск вместо ошибки импорта при collection).
"""

from __future__ import annotations

import builtins
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from chronoset import (
    ConflictError,
    ConflictPolicy,
    RecurrenceError,
    Schedule,
    TimezoneMismatchError,
)
from chronoset.recurrence import expand

# Без python-dateutil — пропуск всего модуля при сборе (не ошибка): защищает core-only.
pytest.importorskip("dateutil.rrule")

from dateutil.rrule import DAILY, rrule, rruleset

pytestmark = pytest.mark.recurrence

AMS = ZoneInfo("Europe/Amsterdam")


def _naive(day: int, hour: int) -> datetime:
    """Naive-``datetime`` января 2026 — краткая запись для tz-независимых тестов."""
    return datetime(2026, 1, day, hour)


# ── разворачивание строки RRULE: по одному Span на вхождение (§9) ────────────────


def test_expand_weekly_business_days_one_span_per_occurrence() -> None:
    """Базовый §9: недельное правило в двухнедельном окне → по одному ``Span`` на будни.

    ``FREQ=WEEKLY;BYDAY=MO..FR`` со стартом Пн 2026-06-08 09:00 Amsterdam в окне
    ``[2026-06-08, 2026-06-22)`` даёт 10 вхождений (два рабочих пятидневных блока). Каждое
    — настенные 09:00–10:00 локального; июнь — CEST, поэтому смещение ``+02:00`` (aware,
    DST-корректно).
    """
    window = (datetime(2026, 6, 8, tzinfo=AMS), datetime(2026, 6, 22, tzinfo=AMS))
    s = expand(
        "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
        dtstart=datetime(2026, 6, 8, 9, tzinfo=AMS),
        duration=timedelta(hours=1),
        data={"label": "Standup"},
        within=window,
    )
    assert isinstance(s, Schedule)
    assert len(s) == 10
    assert all(sp.data == {"label": "Standup"} for sp in s)
    assert all(sp.start.hour == 9 and sp.end.hour == 10 for sp in s)
    assert all(sp.start.utcoffset() == timedelta(hours=2) for sp in s)  # CEST
    assert s[0].start == datetime(2026, 6, 8, 9, tzinfo=AMS)
    assert s[-1].start == datetime(2026, 6, 19, 9, tzinfo=AMS)


def test_expand_occurrence_carries_duration_and_data() -> None:
    """Каждое вхождение — интервал ``[start, start + duration)`` с общими метаданными (§9)."""
    s = expand(
        "FREQ=DAILY;COUNT=3",
        dtstart=_naive(1, 9),
        duration=timedelta(minutes=90),
        data={"team": "backend"},
    )
    assert [sp.duration for sp in s] == [timedelta(minutes=90)] * 3
    assert [sp.data for sp in s] == [{"team": "backend"}] * 3
    assert [sp.start for sp in s] == [_naive(1, 9), _naive(2, 9), _naive(3, 9)]


def test_expand_default_data_is_none() -> None:
    """Без ``data`` метаданные вхождений — ``None`` (умолчание PEP 696, §7.1)."""
    s = expand("FREQ=DAILY;COUNT=2", dtstart=_naive(1, 9), duration=timedelta(hours=1))
    assert [sp.data for sp in s] == [None, None]


def test_expand_orders_occurrences_by_start_end() -> None:
    """Результат — ``Schedule``, отсортированный по ``(start, end)`` (§17.4)."""
    s = expand("FREQ=DAILY;COUNT=4", dtstart=_naive(1, 9), duration=timedelta(hours=1))
    starts = [sp.start for sp in s]
    assert starts == sorted(starts)


# ── готовый rruleset: EXDATE / RDATE учитываются самим dateutil (§9) ─────────────


def test_expand_accepts_rruleset_and_honors_exdate() -> None:
    """``expand`` принимает готовый ``rruleset``; исключённая ``EXDATE``-дата отброшена (§9)."""
    rset = rruleset()
    rset.rrule(rrule(DAILY, dtstart=_naive(1, 9), count=5))
    rset.exdate(_naive(3, 9))  # третий день исключён
    s = expand(rset, dtstart=_naive(1, 9), duration=timedelta(hours=1))
    assert [sp.start.day for sp in s] == [1, 2, 4, 5]


def test_expand_accepts_rruleset_with_rdate() -> None:
    """Добавочная ``RDATE`` из ``rruleset`` материализуется наравне с правилом (§9)."""
    rset = rruleset()
    rset.rrule(rrule(DAILY, dtstart=_naive(1, 9), count=2))
    rset.rdate(_naive(10, 9))  # разовое добавочное вхождение
    s = expand(rset, dtstart=_naive(1, 9), duration=timedelta(hours=1))
    assert [sp.start.day for sp in s] == [1, 2, 10]


def test_expand_accepts_bare_rrule_object() -> None:
    """``rule`` может быть готовым ``dateutil.rrule.rrule`` — не только строкой/``rruleset`` (§9).

    Проверяет третью ветвь типа ``rule`` (``str | rrule | rruleset``): у готового ``rrule``
    свой ``dtstart`` и своя граница (``count``), они и материализуются.
    """
    rule = rrule(DAILY, dtstart=_naive(1, 9), count=3)
    s = expand(rule, dtstart=_naive(1, 9), duration=timedelta(hours=1))
    assert [sp.start.day for sp in s] == [1, 2, 3]


# ── обязательный предел материализации (§9) ─────────────────────────────────────


def test_expand_unbounded_rule_without_limit_raises_recurrence_error() -> None:
    """Бесконечное правило без ``within``/``count`` → ``RecurrenceError`` (§9, §11)."""
    with pytest.raises(RecurrenceError):
        expand("FREQ=DAILY", dtstart=_naive(1, 9), duration=timedelta(hours=1))


def test_expand_bounded_rule_string_needs_no_external_limit() -> None:
    """Собственная граница правила (``COUNT=``) достаточна — ``within``/``count`` не нужны (§9)."""
    s = expand("FREQ=DAILY;COUNT=3", dtstart=_naive(1, 9), duration=timedelta(hours=1))
    assert len(s) == 3


def test_expand_rule_with_until_needs_no_external_limit() -> None:
    """Граница ``UNTIL=`` тоже делает правило конечным — материализация завершается (§9)."""
    s = expand(
        "FREQ=DAILY;UNTIL=20260104T090000",
        dtstart=_naive(1, 9),
        duration=timedelta(hours=1),
    )
    assert [sp.start.day for sp in s] == [1, 2, 3, 4]


def test_expand_count_limits_number_of_occurrences() -> None:
    """``count`` ограничивает бесконечное правило первыми ``count`` вхождениями (§9)."""
    s = expand("FREQ=DAILY", dtstart=_naive(1, 9), duration=timedelta(hours=1), count=4)
    assert [sp.start.day for sp in s] == [1, 2, 3, 4]


def test_expand_within_takes_priority_over_count() -> None:
    """При заданном ``within`` предел ``count`` игнорируется — окно ограничивает само (§9, §18 №13).

    Приоритет предела задокументирован в ``_occurrence_starts`` (``within`` → ``count`` →
    граница правила). Здесь ``within=[день 3, день 5)`` и заведомо больший ``count=10``
    противоречат: если бы порядок был обратным, вернулись бы дни 1–10. Ожидаем окно —
    только дни 3 и 4, чем этот тест и «пришивает» приоритет.
    """
    s = expand(
        "FREQ=DAILY",
        dtstart=_naive(1, 9),
        duration=timedelta(hours=1),
        within=(_naive(3, 0), _naive(5, 0)),
        count=10,
    )
    assert [sp.start.day for sp in s] == [3, 4]


def test_expand_negative_count_raises_value_error() -> None:
    """Отрицательный ``count`` — ошибка вызова: доменный ``ValueError``, не «голый» из ``islice``.

    Без проверки ``count=-1`` утёк бы в ``islice`` и дал бы невнятный
    ``ValueError`` про ``0 <= x <= sys.maxsize``. Проверяем понятную реакцию.
    """
    with pytest.raises(ValueError, match="non-negative"):
        expand("FREQ=DAILY", dtstart=_naive(1, 9), duration=timedelta(hours=1), count=-1)


def test_expand_unbounded_rruleset_without_limit_raises() -> None:
    """``rruleset`` с бесконечным rrule-компонентом без предела → ``RecurrenceError`` (§9)."""
    rset = rruleset()
    rset.rrule(rrule(DAILY, dtstart=_naive(1, 9)))  # без count/until — бесконечно
    with pytest.raises(RecurrenceError):
        expand(rset, dtstart=_naive(1, 9), duration=timedelta(hours=1))


def test_expand_rruleset_mixing_bounded_and_unbounded_is_unbounded() -> None:
    """``rruleset`` конечен ⟺ конечны **все** его rrule; один бесконечный делает набор бесконечным.

    Проверяет полноту ``_rule_is_bounded`` (``all(...)`` по компонентам): ограниченный
    компонент не «спасает» набор, где есть неограниченный.
    """
    rset = rruleset()
    rset.rrule(rrule(DAILY, dtstart=_naive(1, 9), count=3))  # ограничен
    rset.rrule(rrule(DAILY, dtstart=_naive(1, 10)))  # бесконечен
    with pytest.raises(RecurrenceError):
        expand(rset, dtstart=_naive(1, 9), duration=timedelta(hours=1))


def test_expand_rruleset_rdate_only_is_bounded() -> None:
    """``rruleset`` вовсе без rrule (одни ``RDATE``) конечен → материализуется без предела (§9).

    Вырожденный случай ``all([])`` → ``True`` в ``_rule_is_bounded``: набор из конечного
    списка добавочных дат не бесконечен и не требует ``within``/``count``.
    """
    rset = rruleset()
    rset.rdate(_naive(1, 9))
    rset.rdate(_naive(4, 9))
    s = expand(rset, dtstart=_naive(1, 9), duration=timedelta(hours=1))
    assert [sp.start.day for sp in s] == [1, 4]


# ── awareness окна within сверяется с dtstart (§17.6, §11) ───────────────────────


def test_expand_naive_dtstart_aware_within_raises_timezone_mismatch() -> None:
    """Naive ``dtstart`` + aware ``within`` → доменный ``TimezoneMismatchError``, не «голый».

    Без ранней сверки смешение всплыло бы «голым» ``TypeError`` из ``rrule.between``
    (окно сопоставляется со стартами вхождений). Библиотека везде превращает такое
    смешение в доменную ошибку (§17.6) — ``expand`` не исключение.
    """
    with pytest.raises(TimezoneMismatchError, match="within must match dtstart"):
        expand(
            "FREQ=DAILY;COUNT=2",
            dtstart=_naive(1, 9),
            duration=timedelta(hours=1),
            within=(datetime(2026, 1, 1, tzinfo=AMS), datetime(2026, 1, 3, tzinfo=AMS)),
        )


def test_expand_aware_dtstart_naive_within_raises_timezone_mismatch() -> None:
    """Aware ``dtstart`` + naive ``within`` → ``TimezoneMismatchError`` (симметрично, §17.6)."""
    with pytest.raises(TimezoneMismatchError, match="within must match dtstart"):
        expand(
            "FREQ=DAILY;COUNT=2",
            dtstart=datetime(2026, 1, 1, 9, tzinfo=AMS),
            duration=timedelta(hours=1),
            within=(_naive(1, 0), _naive(3, 0)),
        )


def test_expand_within_awareness_check_precedes_dateutil() -> None:
    """Сверка awareness ``within`` идёт до ленивого импорта dateutil (реакция от extra не зависит).

    Даже с установленным dateutil ошибка — ``TimezoneMismatchError`` (доменная), а не
    ``RecurrenceError``/``TypeError``: проверка размещена до импорта намеренно.
    """
    with pytest.raises(TimezoneMismatchError):
        expand(
            "FREQ=DAILY;COUNT=2",
            dtstart=datetime(2026, 1, 1, 9, tzinfo=AMS),
            duration=timedelta(hours=1),
            within=(_naive(1, 0), _naive(3, 0)),
        )


# ── семантика окна within по пересечению — базовое (§9, §18 №13) ─────────────────


def test_expand_within_excludes_occurrences_outside_window() -> None:
    """Окно ``within`` отбирает лишь пересекающие его вхождения; смежное на границе — нет (§9).

    Дневное правило, окно ``[день 3, день 5)``: вхождения дней 3 и 4 попадают, день 5 (старт
    == ``within_end``) и ранние дни 1–2 — нет. Смежность к нижней границе (интервал,
    кончающийся ровно в ``within_start``) пересечением не считается (полуоткрытость).
    """
    s = expand(
        "FREQ=DAILY",
        dtstart=_naive(1, 9),
        duration=timedelta(hours=1),
        within=(_naive(3, 0), _naive(5, 0)),
    )
    assert [sp.start.day for sp in s] == [3, 4]


# ── политика результата: ALLOW по умолчанию, FORBID → ConflictError (§9) ─────────


def test_expand_default_policy_allows_overlapping_occurrences() -> None:
    """По умолчанию ``policy=ALLOW``: пересекающиеся вхождения сохраняются (мультимножество, §9).

    ``FREQ=HOURLY`` при ``duration=2h`` в окне 09–12 даёт старты 09/10/11, каждый по 2 часа,
    поэтому соседние вхождения пересекаются — и это допустимо при ``ALLOW``.
    """
    s = expand(
        "FREQ=HOURLY",
        dtstart=datetime(2026, 6, 8, 9),
        duration=timedelta(hours=2),
        within=(datetime(2026, 6, 8, 9), datetime(2026, 6, 8, 12)),
    )
    assert s.policy is ConflictPolicy.ALLOW
    assert len(s) == 3
    # Старты 09/10/11 по 2ч → [09,11)/[10,12)/[11,13): пересекаются ровно две пары
    # соседей ((09,10) и (10,11)); [09,11) и [11,13) лишь смежны (полуоткрытость).
    assert len(s.conflicts()) == 2


def test_expand_forbid_policy_rejects_overlapping_occurrences() -> None:
    """``policy=FORBID`` при пересечении вхождений → ``ConflictError`` (§9, ADR-009)."""
    with pytest.raises(ConflictError):
        expand(
            "FREQ=HOURLY",
            dtstart=datetime(2026, 6, 8, 9),
            duration=timedelta(hours=2),
            within=(datetime(2026, 6, 8, 9), datetime(2026, 6, 8, 12)),
            policy=ConflictPolicy.FORBID,
        )


def test_expand_forbid_policy_accepts_non_overlapping_occurrences() -> None:
    """``policy=FORBID`` без пересечений (короткая длительность) — бесконфликтный результат (§9)."""
    s = expand(
        "FREQ=HOURLY;COUNT=3",
        dtstart=datetime(2026, 6, 8, 9),
        duration=timedelta(minutes=30),  # 30 мин < часовой шаг → без пересечений
        policy=ConflictPolicy.FORBID,
    )
    assert s.policy is ConflictPolicy.FORBID
    assert s.is_conflict_free() is True
    assert len(s) == 3


def test_expand_preserves_awareness_of_dtstart() -> None:
    """Aware-``dtstart`` даёт aware-вхождения; naive-``dtstart`` — naive (§10, §17.6)."""
    aware = expand(
        "FREQ=DAILY;COUNT=1",
        dtstart=datetime(2026, 6, 8, 9, tzinfo=timezone.utc),
        duration=timedelta(hours=1),
    )
    assert aware[0].start.tzinfo is not None
    naive = expand("FREQ=DAILY;COUNT=1", dtstart=_naive(1, 9), duration=timedelta(hours=1))
    assert naive[0].start.tzinfo is None


# ── ленивый импорт dateutil: понятная ошибка при отсутствии extra (§5, §11) ──────


def test_expand_without_dateutil_raises_recurrence_error_with_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Без python-dateutil ``expand`` бросает ``RecurrenceError`` с подсказкой по установке.

    Отсутствие пакета симулируется подменой ``builtins.__import__`` (ленивый импорт внутри
    ``expand`` тогда падает ``ImportError``): доменная ошибка должна нести подсказку
    ``pip install chronoset[recurrence]`` вместо «голого» ``ImportError`` (§5).
    """
    real_import = builtins.__import__

    def _block_dateutil(name: str, *args: object, **kwargs: object) -> object:
        if name == "dateutil" or name.startswith("dateutil."):
            raise ImportError("No module named 'dateutil'")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", _block_dateutil)
    with pytest.raises(RecurrenceError) as excinfo:
        expand("FREQ=DAILY;COUNT=1", dtstart=_naive(1, 9), duration=timedelta(hours=1))
    assert "pip install chronoset[recurrence]" in str(excinfo.value)
