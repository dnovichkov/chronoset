"""Тесты хранения ``Schedule``: конструктор, сортировка, единообразие tz, доступ (Э3 Task 11).

Спецификация: docs/spec/chronoset-v1.md §7.2, §4, §6 (ADR-004), §17.4, §17.6, §10.

``Schedule`` — иммутабельная коллекция-**мультимножество** ``Span[T]`` (ADR-004):
перекрытия и полные дубли сохраняются, ничего не сливается молча (слияние — отдельная
проекция ``busy()`` на Э4). Порядок хранения — по ключу ``(start, end)`` по возрастанию;
при равных границах и разных ``data`` — стабильно по порядку добавления (§17.4), так как
``data`` в общем случае не сравнима. Все span'ы единообразны по awareness: либо все naive,
либо все aware; смешение → ``TimezoneMismatchError`` (§17.6). Разные IANA-зоны среди aware
допускаются — сравнение по абсолютному моменту (§10). Здесь проверяются только хранение и
доступ (``__iter__``/``__len__``/``__getitem__``/``bounds``); ``policy``/``can_add``,
трансформации и запросы — Tasks 12–14.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

import chronoset
from chronoset import Schedule, Span, TimezoneMismatchError

UTC = timezone.utc


def _dt(hour: int, minute: int = 0) -> datetime:
    """Naive-``datetime`` того же дня — краткая запись границ ``[H, H)``."""
    return datetime(2026, 7, 3, hour, minute)


def _aware(hour: int, minute: int = 0, tz: timezone = UTC) -> datetime:
    """Aware-``datetime`` того же дня в зоне ``tz`` (по умолчанию UTC)."""
    return datetime(2026, 7, 3, hour, minute, tzinfo=tz)


# ── конструктор по умолчанию и мультимножество (ADR-004) ───────────────────────


def test_default_construction_is_empty() -> None:
    """``Schedule()`` без аргументов — пустое расписание длины 0."""
    schedule: Schedule[None] = Schedule()
    assert len(schedule) == 0
    assert list(schedule) == []


def test_overlapping_spans_are_preserved() -> None:
    """Перекрывающиеся span'ы **сохраняются**, не сливаются (мультимножество, ADR-004)."""
    schedule = Schedule([Span(_dt(9), _dt(11), "a"), Span(_dt(10), _dt(12), "b")])
    assert len(schedule) == 2


def test_duplicate_spans_are_preserved() -> None:
    """Полные дубли учитываются с кратностью: ``[a, a]`` → длина 2 (мультимножество)."""
    a = Span(_dt(9), _dt(10), "x")
    schedule = Schedule([a, a])
    assert len(schedule) == 2


def test_accepts_arbitrary_iterable() -> None:
    """Конструктор принимает любой ``Iterable`` (в т. ч. генератор), материализует и сортирует."""
    generated = (Span(_dt(h), _dt(h + 1), h) for h in (11, 9, 10))
    schedule = Schedule(generated)
    assert [sp.data for sp in schedule] == [9, 10, 11]


# ── сортировка по (start, end) и стабильность ничьих (§17.4) ───────────────────


def test_spans_sorted_by_start() -> None:
    """Span'ы упорядочены по ``start`` по возрастанию (§17.4)."""
    schedule = Schedule(
        [Span(_dt(11), _dt(12), "c"), Span(_dt(9), _dt(10), "a"), Span(_dt(10), _dt(11), "b")]
    )
    assert [sp.data for sp in schedule] == ["a", "b", "c"]


def test_spans_with_equal_start_sorted_by_end() -> None:
    """При равном ``start`` порядок — по ``end`` по возрастанию (ключ ``(start, end)``)."""
    schedule = Schedule([Span(_dt(9), _dt(12), "long"), Span(_dt(9), _dt(10), "short")])
    assert [sp.data for sp in schedule] == ["short", "long"]


def test_equal_bounds_preserve_insertion_order() -> None:
    """Равные ``(start, end)``, разные ``data`` → стабильно по порядку добавления (§17.4)."""
    first = Span(_dt(9), _dt(10), "first")
    second = Span(_dt(9), _dt(10), "second")
    assert [sp.data for sp in Schedule([first, second])] == ["first", "second"]
    # Порядок определяется добавлением, а не ``data``: обратный вход → обратный вывод.
    assert [sp.data for sp in Schedule([second, first])] == ["second", "first"]


# ── доступ: __len__ / __iter__ / __getitem__ ──────────────────────────────────


def test_len_reflects_span_count() -> None:
    """``len(schedule)`` равно числу span'ов."""
    assert len(Schedule([Span(_dt(9), _dt(10)), Span(_dt(10), _dt(11))])) == 2


def test_iter_yields_spans_in_stored_order() -> None:
    """``__iter__`` отдаёт span'ы в порядке хранения ``(start, end)``."""
    spans = [Span(_dt(10), _dt(11), "b"), Span(_dt(9), _dt(10), "a")]
    assert [sp.data for sp in Schedule(spans)] == ["a", "b"]


def test_getitem_returns_span_at_index() -> None:
    """``schedule[i]`` возвращает ``i``-й span в порядке хранения."""
    schedule = Schedule([Span(_dt(10), _dt(11), "b"), Span(_dt(9), _dt(10), "a")])
    assert schedule[0].data == "a"
    assert schedule[1].data == "b"


def test_getitem_supports_negative_index() -> None:
    """``schedule[-1]`` — последний span (обычная семантика последовательности)."""
    schedule = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(10), _dt(11), "b")])
    assert schedule[-1].data == "b"


def test_getitem_out_of_range_raises_index_error() -> None:
    """Выход за границы индекса → ``IndexError`` (семантика последовательности)."""
    schedule = Schedule([Span(_dt(9), _dt(10))])
    with pytest.raises(IndexError):
        _ = schedule[5]


# ── bounds() = (мин start, макс end) либо None ────────────────────────────────


def test_bounds_returns_min_start_and_max_end() -> None:
    """``bounds()`` = ``(минимальный start, максимальный end)`` (§7.2)."""
    schedule = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(14), _dt(15), "b")])
    assert schedule.bounds() == (_dt(9), _dt(15))


def test_bounds_uses_max_end_not_last_in_order() -> None:
    """Верхняя граница — **максимальный** ``end``, а не ``end`` последнего по ``(start, end)``.

    Интервал с самым поздним концом не обязан быть последним в порядке хранения:
    ``[09,18)`` стоит раньше ``[10,11)`` по ключу, но задаёт верхнюю границу.
    """
    schedule = Schedule([Span(_dt(9), _dt(18), "long"), Span(_dt(10), _dt(11), "short")])
    assert schedule.bounds() == (_dt(9), _dt(18))


def test_bounds_of_empty_schedule_is_none() -> None:
    """Границы пустого расписания не определены → ``None`` (§7.2)."""
    assert Schedule().bounds() is None


def test_bounds_preserves_awareness() -> None:
    """``bounds`` над aware-расписанием возвращает aware-``datetime`` (§10)."""
    schedule = Schedule([Span(_aware(9), _aware(10)), Span(_aware(14), _aware(15))])
    assert schedule.bounds() == (_aware(9), _aware(15))


# ── единообразие таймзон в пределах Schedule (§17.6, §10) ──────────────────────


def test_all_naive_schedule_is_allowed() -> None:
    """Расписание целиком из naive-span'ов допустимо (§17.6)."""
    assert len(Schedule([Span(_dt(9), _dt(10)), Span(_dt(11), _dt(12))])) == 2


def test_all_aware_schedule_is_allowed() -> None:
    """Расписание целиком из aware-span'ов допустимо (§17.6)."""
    assert len(Schedule([Span(_aware(9), _aware(10)), Span(_aware(11), _aware(12))])) == 2


def test_mixing_naive_then_aware_raises() -> None:
    """Naive-span, затем aware-span → ``TimezoneMismatchError`` (§17.6)."""
    with pytest.raises(TimezoneMismatchError):
        Schedule([Span(_dt(9), _dt(10), "naive"), Span(_aware(11), _aware(12), "aware")])


def test_mixing_aware_then_naive_raises() -> None:
    """Aware-span, затем naive-span → ``TimezoneMismatchError`` (порядок не важен, §17.6)."""
    with pytest.raises(TimezoneMismatchError):
        Schedule([Span(_aware(9), _aware(10), "aware"), Span(_dt(11), _dt(12), "naive")])


def test_different_iana_zones_among_aware_are_allowed() -> None:
    """Разные IANA-зоны среди aware-span'ов допускаются — сравнение по моменту (§17.6, §10)."""
    from zoneinfo import ZoneInfo

    ams = ZoneInfo("Europe/Amsterdam")
    nyc = ZoneInfo("America/New_York")
    schedule = Schedule(
        [
            Span(datetime(2026, 7, 3, 9, tzinfo=ams), datetime(2026, 7, 3, 10, tzinfo=ams), "ams"),
            Span(datetime(2026, 7, 3, 9, tzinfo=nyc), datetime(2026, 7, 3, 10, tzinfo=nyc), "nyc"),
        ]
    )
    assert len(schedule) == 2


def test_empty_schedule_fixes_no_tz_mode() -> None:
    """Пустой ``Schedule`` строится без проверки tz — режим ещё не зафиксирован (§17.6)."""
    empty: Schedule[None] = Schedule()
    assert empty.bounds() is None
    assert len(empty) == 0


# ── публичный фасад ────────────────────────────────────────────────────────────


def test_schedule_exported_from_public_facade() -> None:
    """``Schedule`` доступен через фасад ``chronoset`` и объявлен в ``__all__`` (§5)."""
    assert hasattr(chronoset, "Schedule")
    assert "Schedule" in chronoset.__all__


# ── property-тесты (§12.1): сортировка, длина, покрытие границами ──────────────

_SAFE_MIN = datetime(2000, 1, 1)
_SAFE_MAX = datetime(2100, 1, 1)


@st.composite
def _naive_spans(draw: st.DrawFn) -> Span[int]:
    """Стратегия валидных naive-``Span[int]`` (строго положительная длительность)."""
    start = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    delta = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    return Span(start, start + delta, draw(st.integers()))


@given(spans=st.lists(_naive_spans(), max_size=15))
def test_iteration_is_sorted_by_start_end_property(spans: list[Span[int]]) -> None:
    """Для любого входа итерация неубывающая по ключу ``(start, end)`` (§17.4)."""
    keys = [(sp.start, sp.end) for sp in Schedule(spans)]
    assert keys == sorted(keys)


@given(spans=st.lists(_naive_spans(), max_size=15))
def test_len_equals_input_size_property(spans: list[Span[int]]) -> None:
    """Мультимножество сохраняет кратность: ``len`` равно числу поданных span'ов (ADR-004)."""
    assert len(Schedule(spans)) == len(spans)


@given(spans=st.lists(_naive_spans(), min_size=1, max_size=15))
def test_bounds_covers_every_span_property(spans: list[Span[int]]) -> None:
    """Каждый span лежит внутри ``bounds()``: ``lo <= start`` и ``end <= hi`` (§7.2)."""
    schedule = Schedule(spans)
    interval = schedule.bounds()
    assert interval is not None
    lo, hi = interval
    for sp in schedule:
        assert lo <= sp.start
        assert sp.end <= hi
