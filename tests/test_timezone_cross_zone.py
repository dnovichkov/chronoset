"""Кросс-зонная семантика «сравнение по моменту» (§10.2) и aware property-инварианты (§10).

Спецификация: docs/spec/chronoset-v1.md §10 (таймзоны/DST — фича-дифференциатор §1),
§10.2 (сравнение по абсолютному моменту), §12.1 (property-инварианты), §17.6.

Мотивация набора: остальные property-тесты ядра гоняются на **naive**-стратегии, а
единственный кросс-зонный тест хранения (``test_different_iana_zones_among_aware_are_allowed``)
утверждает лишь ``len``. Здесь aware-домен закрывается прицельно: конкретный сценарий
Amsterdam×New-York с заранее посчитанными UTC-моментами фиксирует, что порядок хранения,
``overlaps``/``conflicts``/``busy``/``free_slots``/``at``/``bounds`` и инвариант ``FORBID``
считаются по **абсолютному моменту**, а не по настенным компонентам; плюс property-инварианты
(идемпотентность ``busy``, симметрия ``conflicts``, бесконфликтность ``busy``) проверяются на
случайных aware/мультизонных расписаниях. Регрессия, сравнивающая настенное время вместо
момента, прошла бы naive-набор, но упала бы здесь.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from chronoset import (
    ConflictError,
    ConflictPolicy,
    InvalidSpanError,
    Schedule,
    Span,
)

UTC = ZoneInfo("UTC")
AMS = ZoneInfo("Europe/Amsterdam")  # 2026-07-03: CEST = UTC+2
NYC = ZoneInfo("America/New_York")  # 2026-07-03: EDT = UTC-4
TOKYO = ZoneInfo("Asia/Tokyo")  # UTC+9 (без DST)
_ZONES = (UTC, AMS, NYC, TOKYO)


# Сценарий 2026-07-03 (лето в обоих полушариях-зонах):
#   A — Amsterdam 15:00–16:30 CEST = 13:00–14:30 UTC
#   B — New York  10:00–11:00 EDT  = 14:00–15:00 UTC
# Пересечение по моменту: [14:00, 14:30) UTC. Настенные часы (15 vs 10) не пересекаются —
# ловушка для реализации, которая сравнивала бы настенное время.
_A = Span(datetime(2026, 7, 3, 15, tzinfo=AMS), datetime(2026, 7, 3, 16, 30, tzinfo=AMS), "ams")
_B = Span(datetime(2026, 7, 3, 10, tzinfo=NYC), datetime(2026, 7, 3, 11, tzinfo=NYC), "nyc")


def _utc(moment: datetime) -> datetime:
    """Момент в UTC — для сравнения абсолютных инстант-значений в утверждениях."""
    return moment.astimezone(UTC)


# ── конкретный кросс-зонный сценарий: всё считается по абсолютному моменту (§10.2) ──


def test_cross_zone_span_overlap_by_instant() -> None:
    """``overlaps`` между Amsterdam и New-York — по моменту (настенные часы не пересекаются)."""
    assert _A.overlaps(_B) is True
    assert _B.overlaps(_A) is True  # симметрия


def test_cross_zone_storage_order_by_instant() -> None:
    """Порядок хранения — по абсолютному ``start`` (A=13:00Z раньше B=14:00Z), не по настенному."""
    schedule = Schedule([_B, _A])  # добавлены «не по порядку»
    assert [sp.data for sp in schedule] == ["ams", "nyc"]


def test_cross_zone_conflicts_detected_by_instant() -> None:
    """Пересечение по моменту → ровно одна конфликтная пара, раньше-первым (§17.7)."""
    schedule = Schedule([_A, _B])
    assert [(a.data, b.data) for a, b in schedule.conflicts()] == [("ams", "nyc")]
    assert schedule.is_conflict_free() is False


def test_cross_zone_busy_merges_by_instant() -> None:
    """Занятость сливает пересекающиеся по моменту брони в один блок [13:00Z, 15:00Z]."""
    schedule = Schedule([_A, _B])
    blocks = list(schedule.busy())
    assert len(blocks) == 1
    assert _utc(blocks[0].start) == datetime(2026, 7, 3, 13, tzinfo=UTC)
    assert _utc(blocks[0].end) == datetime(2026, 7, 3, 15, tzinfo=UTC)


def test_cross_zone_bounds_by_instant() -> None:
    """``bounds`` — (мин ``start``, макс ``end``) по моменту: 13:00Z … 15:00Z."""
    schedule = Schedule([_A, _B])
    bounds = schedule.bounds()
    assert bounds is not None
    start, end = bounds
    assert _utc(start) == datetime(2026, 7, 3, 13, tzinfo=UTC)
    assert _utc(end) == datetime(2026, 7, 3, 15, tzinfo=UTC)


def test_cross_zone_at_returns_both_by_instant() -> None:
    """Точка 14:15 UTC (в любой зоне) лежит в обеих бронях — ``at`` возвращает обе (§10.2)."""
    schedule = Schedule([_A, _B])
    # 14:15 UTC, выражено в Токио (23:15 JST) — зона аргумента не важна, важен момент.
    point = datetime(2026, 7, 3, 14, 15, tzinfo=UTC).astimezone(TOKYO)
    assert {sp.data for sp in schedule.at(point)} == {"ams", "nyc"}


def test_cross_zone_free_slots_by_instant() -> None:
    """Свободные окна вокруг слитого блока [13:00Z,15:00Z] в окне [12:00Z,16:00Z]."""
    schedule = Schedule([_A, _B])
    within = (
        datetime(2026, 7, 3, 12, tzinfo=UTC),
        datetime(2026, 7, 3, 16, tzinfo=UTC),
    )
    free = schedule.free_slots(within)
    assert [(_utc(f.start), _utc(f.end)) for f in free] == [
        (datetime(2026, 7, 3, 12, tzinfo=UTC), datetime(2026, 7, 3, 13, tzinfo=UTC)),
        (datetime(2026, 7, 3, 15, tzinfo=UTC), datetime(2026, 7, 3, 16, tzinfo=UTC)),
    ]


def test_cross_zone_forbid_rejects_instant_overlap() -> None:
    """``FORBID`` из пересекающихся по моменту (но не по настенному времени) → ``ConflictError``."""
    with pytest.raises(ConflictError):
        Schedule([_A, _B], policy=ConflictPolicy.FORBID)


def test_cross_zone_forbid_accepts_instant_disjoint() -> None:
    """Не пересекающиеся по моменту разнозонные брони в ``FORBID`` допустимы."""
    # A = 13:00–14:30 UTC; C — Токио 23:30–24:00 = 14:30–15:00 UTC, смежно к A → не конфликт.
    c = Span(datetime(2026, 7, 3, 23, 30, tzinfo=TOKYO), datetime(2026, 7, 4, tzinfo=TOKYO), "tok")
    room = Schedule([_A, c], policy=ConflictPolicy.FORBID)
    assert room.is_conflict_free() is True


# ── property-инварианты §12.1 на aware/мультизонном домене (§10) ───────────────


@st.composite
def _aware_spans(draw: st.DrawFn) -> list[Span[None]]:
    """Список aware-span'ов, каждый в случайной IANA-зоне (мультизонность допустима, §10).

    Старт — naive-момент 2026 года с прикреплённой зоной (``fold=0``); конец — ``start +
    положительная длительность`` настенной арифметикой. Крайне редкий DST-случай, где конец
    невалиден по моменту, отбрасывается ``assume`` — чтобы стратегия оставалась про «валидные
    aware-расписания», а не про инварианты ``Span``.
    """
    spans: list[Span[None]] = []
    for _ in range(draw(st.integers(min_value=0, max_value=5))):
        base = draw(
            st.datetimes(
                min_value=datetime(2026, 1, 1),
                max_value=datetime(2026, 12, 31),
            )
        )
        zone = draw(st.sampled_from(_ZONES))
        start = base.replace(tzinfo=zone)
        end = start + timedelta(minutes=draw(st.integers(min_value=1, max_value=600)))
        try:
            spans.append(Span(start, end))
        except InvalidSpanError:
            assume(False)
    return spans


@given(_aware_spans())
def test_busy_idempotent_on_aware(spans: list[Span[None]]) -> None:
    """``busy(busy(s)) == busy(s)`` на aware/мультизонных расписаниях (§12.1, §10)."""
    schedule = Schedule(spans)
    once = schedule.busy()
    assert once.busy() == once


@given(_aware_spans())
def test_busy_is_conflict_free_on_aware(spans: list[Span[None]]) -> None:
    """``busy(s).is_conflict_free()`` на aware-домене (§12.1): блоки не пересекаются по моменту."""
    assert Schedule(spans).busy().is_conflict_free() is True


@given(_aware_spans())
def test_conflicts_symmetry_on_aware(spans: list[Span[None]]) -> None:
    """Число пар ``conflicts()`` совпадает с перебором ``overlaps`` — по моменту (§12.1, §10)."""
    schedule = Schedule(spans)
    ordered = list(schedule)
    brute = sum(
        1
        for i in range(len(ordered))
        for j in range(i + 1, len(ordered))
        if ordered[i].overlaps(ordered[j])
    )
    assert len(schedule.conflicts()) == brute
