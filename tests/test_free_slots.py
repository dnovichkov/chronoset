"""Тесты ``Schedule.free_slots`` — свободные окна (Э4 Task 17, sweep-line).

Спецификация: docs/spec/chronoset-v1.md §7.2, §9, §17.7, §12.1, §12.2, §12.4.3.

``free_slots(within, min_duration=None)`` возвращает промежутки окна
``within = [within_start, within_end)``, не покрытые занятостью. Занятость берётся у
:meth:`Schedule.busy` (пересекающиеся **и смежные** интервалы уже слиты), поэтому смежные
брони не создают ложных зазоров на стыке. Границы блоков обрезаются по окну; порог
``min_duration`` **включителен** (``>=``, §17.7, Q2). При ``min_duration=None`` окна и
обрезанная занятость образуют партицию ``within`` (§12.1). Метаданные отброшены
(``Span[None]``).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from itertools import pairwise
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from chronoset import Schedule, Span, TimezoneMismatchError

_AMS = ZoneInfo("Europe/Amsterdam")  # весенний переход 2026-03-29 02:00 → 03:00


def _dt(hour: int, minute: int = 0, second: int = 0) -> datetime:
    """Naive-``datetime`` того же дня — краткая запись границ окна и интервалов."""
    return datetime(2026, 7, 3, hour, minute, second)


# ── семантика: зазоры, обрезка, слияние смежных (§7.2, §17.7) ────────────────────


def test_free_slots_empty_schedule_is_entire_within() -> None:
    """Пустое расписание → всё окно свободно одним промежутком (§12.2)."""
    slots = Schedule().free_slots((_dt(9), _dt(18)))
    assert [(f.start, f.end) for f in slots] == [(_dt(9), _dt(18))]


def test_free_slots_fully_occupied_window_is_empty() -> None:
    """Окно, целиком накрытое занятостью, → ``[]`` (§12.2)."""
    s = Schedule([Span(_dt(8), _dt(19), "all-day")])
    assert s.free_slots((_dt(9), _dt(18))) == []


def test_free_slots_reports_gap_between_busy_blocks() -> None:
    """Между двумя занятыми блоками — одно свободное окно."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(11), _dt(12), "b")])
    slots = s.free_slots((_dt(9), _dt(12)))
    assert [(f.start, f.end) for f in slots] == [(_dt(10), _dt(11))]


def test_free_slots_reports_leading_and_trailing_free() -> None:
    """Свободное время слева и справа от единственной брони внутри окна."""
    s = Schedule([Span(_dt(10), _dt(11), "mid")])
    slots = s.free_slots((_dt(9), _dt(12)))
    assert [(f.start, f.end) for f in slots] == [(_dt(9), _dt(10)), (_dt(11), _dt(12))]


def test_free_slots_clips_to_within_boundaries() -> None:
    """Брони, торчащие за окно с обеих сторон, обрезаются — свободен внутренний зазор (§17.7)."""
    s = Schedule([Span(_dt(8), _dt(10), "a"), Span(_dt(12), _dt(14), "b")])
    slots = s.free_slots((_dt(9), _dt(13)))
    assert [(f.start, f.end) for f in slots] == [(_dt(10), _dt(12))]


def test_free_slots_adjacent_spans_leave_no_internal_gap() -> None:
    """Смежные ``[09,10)``/``[10,11)`` сливаются → нет ложного зазора на стыке 10:00 (§17.7)."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(10), _dt(11), "b")])
    slots = s.free_slots((_dt(9), _dt(12)))
    assert [(f.start, f.end) for f in slots] == [(_dt(11), _dt(12))]


def test_free_slots_merges_overlapping_before_gap() -> None:
    """Пересекающиеся брони сливаются в один занятый блок — свободен только зазор после него."""
    s = Schedule([Span(_dt(9), _dt(11), "a"), Span(_dt(10), _dt(12), "b")])
    slots = s.free_slots((_dt(9), _dt(14)))
    assert [(f.start, f.end) for f in slots] == [(_dt(12), _dt(14))]


def test_free_slots_returns_span_none() -> None:
    """Свободные окна — ``Span[None]``: метаданные брони не наследуются."""
    s = Schedule([Span(_dt(10), _dt(11), "busy")])
    slots = s.free_slots((_dt(9), _dt(12)))
    assert all(f.data is None for f in slots)


def test_free_slots_keeps_small_gap_when_min_duration_none() -> None:
    """Без порога сохраняется даже секундный зазор (``min_duration=None``)."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(10, 0, 1), _dt(11), "b")])
    slots = s.free_slots((_dt(9), _dt(11)))
    assert [(f.start, f.end) for f in slots] == [(_dt(10), _dt(10, 0, 1))]


def test_free_slots_degenerate_window_is_empty() -> None:
    """Вырожденное (нулевое) окно свободного времени не содержит → ``[]``."""
    s = Schedule([Span(_dt(9), _dt(10), "a")])
    assert s.free_slots((_dt(12), _dt(12))) == []


def test_free_slots_does_not_mutate_source() -> None:
    """Исходное расписание не изменяется (иммутабельность, ADR-002)."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(11), _dt(12), "b")])
    s.free_slots((_dt(9), _dt(12)))
    assert len(s) == 2
    assert [sp.data for sp in s] == ["a", "b"]


# ── порог min_duration: включительность (§17.7, Q2) ─────────────────────────────


def test_free_slots_min_duration_is_inclusive() -> None:
    """Окно длиной **ровно** ``min_duration`` сохраняется — порог включителен (``>=``, §17.7)."""
    # Свободный промежуток [09:00, 09:30) длится ровно 30 минут.
    s = Schedule([Span(_dt(9, 30), _dt(10), "busy")])
    slots = s.free_slots((_dt(9), _dt(10)), min_duration=timedelta(minutes=30))
    assert [(f.start, f.end) for f in slots] == [(_dt(9), _dt(9, 30))]


def test_free_slots_drops_slot_below_min_duration() -> None:
    """Окно короче порога отбрасывается: тот же 30-минутный зазор при пороге 31 минута → ``[]``."""
    s = Schedule([Span(_dt(9, 30), _dt(10), "busy")])
    slots = s.free_slots((_dt(9), _dt(10)), min_duration=timedelta(minutes=31))
    assert slots == []


def test_free_slots_min_duration_filters_only_short_windows() -> None:
    """Порог отбрасывает только короткие окна, длинные сохраняет."""
    # Свободны [09:00,09:20) (20 мин, коротко) и [10:00,11:00) (60 мин, ок).
    s = Schedule([Span(_dt(9, 20), _dt(10), "a")])
    slots = s.free_slots((_dt(9), _dt(11)), min_duration=timedelta(minutes=30))
    assert [(f.start, f.end) for f in slots] == [(_dt(10), _dt(11))]


# ── awareness аргумента ``within`` (§17.6, §12.2) ───────────────────────────────


def test_free_slots_aware_schedule_naive_within_raises() -> None:
    """Aware-расписание + naive-``within`` → ``TimezoneMismatchError`` (§17.6)."""
    utc = timezone.utc
    s = Schedule(
        [Span(datetime(2026, 7, 3, 9, tzinfo=utc), datetime(2026, 7, 3, 10, tzinfo=utc), "a")]
    )
    with pytest.raises(TimezoneMismatchError):
        s.free_slots((_dt(9), _dt(18)))


def test_free_slots_naive_schedule_aware_within_raises() -> None:
    """Naive-расписание + aware-``within`` → ``TimezoneMismatchError`` (§17.6)."""
    utc = timezone.utc
    s = Schedule([Span(_dt(9), _dt(10), "a")])
    with pytest.raises(TimezoneMismatchError):
        s.free_slots((datetime(2026, 7, 3, 9, tzinfo=utc), datetime(2026, 7, 3, 18, tzinfo=utc)))


def test_free_slots_aware_within_matches_aware_schedule() -> None:
    """Aware-``within`` над aware-расписанием работает; границы окон — aware-моменты (§10)."""
    utc = timezone.utc

    def adt(hour: int) -> datetime:
        return datetime(2026, 7, 3, hour, tzinfo=utc)

    s = Schedule([Span(adt(10), adt(11), "busy")])
    slots = s.free_slots((adt(9), adt(12)))
    assert [(f.start, f.end) for f in slots] == [(adt(9), adt(10)), (adt(11), adt(12))]


def test_free_slots_across_dst_spring_forward_is_wall_clock() -> None:
    """``free_slots`` через весенний переход DST: границы верны, длительности — настенные (§10).

    Окно ``[00:00, 05:00)`` Amsterdam на переходе 2026-03-29 (02:00→03:00) с занятостью
    ``[01:00, 01:30)``. Свободны ``[00:00, 01:00)`` и ``[01:30, 05:00)``; второй слот
    пересекает переход. В пределах **одной** зоны ``Span.duration`` (вычитание aware-моментов
    с общим ``tzinfo``) считается по **настенным** компонентам — 3:30, а не абсолютные 2:30.
    Это согласуется с настенной семантикой ``expand`` (§10.3) и фиксируется тестом: случайная
    нормализация к UTC в будущем (которая дала бы 2:30) будет поймана.
    """

    def adt(hour: int, minute: int = 0) -> datetime:
        return datetime(2026, 3, 29, hour, minute, tzinfo=_AMS)

    s = Schedule([Span(adt(1), adt(1, 30), "busy")])
    slots = s.free_slots((adt(0), adt(5)))
    assert [(f.start, f.end) for f in slots] == [(adt(0), adt(1)), (adt(1, 30), adt(5))]
    assert slots[0].duration == timedelta(hours=1)
    assert slots[1].duration == timedelta(hours=3, minutes=30)  # настенные, не 2:30
    # Порог фильтрует по этой же (настенной) длительности: 3:30 ≥ 3ч → второй слот остаётся.
    kept = s.free_slots((adt(0), adt(5)), min_duration=timedelta(hours=3))
    assert [(f.start, f.end) for f in kept] == [(adt(1, 30), adt(5))]


def test_free_slots_empty_schedule_skips_awareness_check() -> None:
    """Пустое расписание — режим tz не зафиксирован: согласованный ``within`` допустим (§17.6)."""
    utc = timezone.utc
    aware_window = (datetime(2026, 7, 3, 9, tzinfo=utc), datetime(2026, 7, 3, 18, tzinfo=utc))
    slots = Schedule().free_slots(aware_window)
    assert [(f.start, f.end) for f in slots] == [aware_window]


# ── property-инварианты (§12.1) ─────────────────────────────────────────────────

_SAFE_MIN = datetime(2000, 1, 1)
_SAFE_MAX = datetime(2100, 1, 1)


@st.composite
def _naive_spans(draw: st.DrawFn) -> Span[int]:
    """Стратегия валидных naive-``Span[int]`` (строго положительная длительность)."""
    start = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    delta = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    return Span(start, start + delta, draw(st.integers()))


@st.composite
def _naive_window(draw: st.DrawFn) -> tuple[datetime, datetime]:
    """Стратегия непустого окна ``[start, end)`` (``start < end``) в безопасном диапазоне."""
    start = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    delta = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    return (start, start + delta)


@given(spans=st.lists(_naive_spans(), max_size=6), window=_naive_window())
def test_free_slots_partition_property(
    spans: list[Span[int]], window: tuple[datetime, datetime]
) -> None:
    """Партиция границ (§12.1): ``free_slots ∪ (busy ∩ within) = within`` без пересечений.

    Свободные окна и обрезанная по ``within`` занятость вместе тайлируют окно **ровно**:
    отсортированные встык от ``within_start`` до ``within_end``, без зазоров и наложений.
    Это сильнее любого примера — каждый момент окна учтён один раз (при ``min_duration=None``).
    """
    within_start, within_end = window
    schedule = Schedule(spans)
    free = schedule.free_slots(window)
    busy_clipped = [
        (max(block.start, within_start), min(block.end, within_end))
        for block in schedule.busy()
        if max(block.start, within_start) < min(block.end, within_end)
    ]
    pieces = sorted([(f.start, f.end) for f in free] + busy_clipped)
    cursor = within_start
    for piece_start, piece_end in pieces:
        assert piece_start == cursor  # встык: ни зазора, ни наложения
        cursor = piece_end
    assert cursor == within_end  # покрыто всё окно


@given(spans=st.lists(_naive_spans(), max_size=6), window=_naive_window())
def test_free_slots_do_not_overlap_any_span_property(
    spans: list[Span[int]], window: tuple[datetime, datetime]
) -> None:
    """Свободное окно действительно свободно (§12.1): не пересекает ни одну исходную бронь.

    Независимая от алгоритма проверка: свободное время — дополнение занятости, поэтому
    ни один span (даже частично торчащий за окно) не пересекается со свободным окном.
    """
    slots = Schedule(spans).free_slots(window)
    for slot in slots:
        for span in spans:
            assert not slot.overlaps(span)


@given(spans=st.lists(_naive_spans(), max_size=6), window=_naive_window())
def test_free_slots_within_bounds_and_disjoint_property(
    spans: list[Span[int]], window: tuple[datetime, datetime]
) -> None:
    """Все окна внутри ``within`` и попарно разделены занятостью (``prev.end < next.start``)."""
    within_start, within_end = window
    slots = Schedule(spans).free_slots(window)
    for slot in slots:
        assert within_start <= slot.start
        assert slot.end <= within_end
    for previous, following in pairwise(slots):
        # Между двумя свободными окнами всегда есть занятый блок — строгий зазор.
        assert previous.end < following.start


@given(
    spans=st.lists(_naive_spans(), max_size=6),
    window=_naive_window(),
    min_duration=st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=2)),
)
def test_free_slots_respects_min_duration_property(
    spans: list[Span[int]],
    window: tuple[datetime, datetime],
    min_duration: timedelta,
) -> None:
    """Порог (§12.1): результат с ``min_duration`` = безпороговый, отфильтрованный по порогу.

    Двусторонний инвариант, а не только «ни одно окно не короче порога»: равенство ловит и
    **лишнее** отбрасывание (окно ``>= min_duration`` пропало), и **недо**фильтрацию (окно
    короче порога уцелело). Порог включителен (``>=``); фильтр не меняет границ окон.
    """
    schedule = Schedule(spans)
    filtered = schedule.free_slots(window, min_duration=min_duration)
    expected = [slot for slot in schedule.free_slots(window) if slot.duration >= min_duration]
    assert filtered == expected
    for slot in filtered:
        assert slot.duration >= min_duration
