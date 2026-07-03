"""Тесты геометрии ``Span``: ``overlaps``/``contains_point``/``abuts``/``intersection``.

Спецификация: docs/spec/chronoset-v1.md §7.1, §6 (ADR-001), §17.5, §17.7, §12.4.2.

Порядок TDD по §12.4.2: сначала падающий ``test_two_spans_overlap`` (Red), затем
реализация геометрии доводит до зелёного (Green). Ключевая проверка — полуоткрытость
``[start, end)`` (ADR-001): смежные ``[09,10)``/``[10,11)`` **не** пересекаются, но
**стыкуются** (``abuts``); ``intersection`` смежных/непересекающихся → ``None`` (§17.7,
журнал Q1); коммутативность ``intersection`` — property-тест (§12.1).
"""

from __future__ import annotations

from datetime import datetime

from hypothesis import assume, given
from hypothesis import strategies as st

from chronoset import Span


def _dt(hour: int, minute: int = 0) -> datetime:
    """Построить naive-``datetime`` того же дня — для краткой записи ``[H, H)``."""
    return datetime(2026, 7, 3, hour, minute)


# ── overlaps: положительное пересечение (§12.4.2, ADR-001) ────────────────────


def test_two_spans_overlap() -> None:
    """``test_two_spans_overlap`` (§12.4.2): пересекающиеся интервалы → ``overlaps``."""
    a = Span(_dt(9), _dt(11), "standup")
    b = Span(_dt(10), _dt(12), "review")
    assert a.overlaps(b) is True


def test_overlaps_is_symmetric() -> None:
    """``overlaps`` симметрично: ``a.overlaps(b) == b.overlaps(a)``."""
    a = Span(_dt(9), _dt(11))
    b = Span(_dt(10), _dt(12))
    assert a.overlaps(b) == b.overlaps(a) is True


def test_adjacent_spans_do_not_overlap() -> None:
    """Смежные ``[09,10)``/``[10,11)`` **не** пересекаются (полуоткрытость, ADR-001)."""
    a = Span(_dt(9), _dt(10))
    b = Span(_dt(10), _dt(11))
    assert a.overlaps(b) is False
    assert b.overlaps(a) is False


def test_disjoint_spans_do_not_overlap() -> None:
    """Полностью раздельные ``[09,10)``/``[11,12)`` не пересекаются."""
    a = Span(_dt(9), _dt(10))
    b = Span(_dt(11), _dt(12))
    assert a.overlaps(b) is False
    assert b.overlaps(a) is False


def test_contained_span_overlaps() -> None:
    """Вложенный интервал ``[10,11) ⊂ [09,12)`` пересекается с объемлющим."""
    outer = Span(_dt(9), _dt(12))
    inner = Span(_dt(10), _dt(11))
    assert outer.overlaps(inner) is True
    assert inner.overlaps(outer) is True


# ── contains_point: полуоткрытость ``start <= t < end`` (§7.1) ─────────────────


def test_contains_point_at_start_is_true() -> None:
    """Начало интервала **входит**: ``contains_point(start)`` истинно."""
    span = Span(_dt(9), _dt(10))
    assert span.contains_point(_dt(9)) is True


def test_contains_point_in_middle_is_true() -> None:
    """Внутренняя точка входит: ``contains_point(09:30)`` истинно для ``[09,10)``."""
    span = Span(_dt(9), _dt(10))
    assert span.contains_point(_dt(9, 30)) is True


def test_contains_point_at_end_is_false() -> None:
    """Конец интервала **не входит** (полуоткрытость): ``contains_point(end)`` ложно."""
    span = Span(_dt(9), _dt(10))
    assert span.contains_point(_dt(10)) is False


def test_contains_point_before_start_is_false() -> None:
    """Точка раньше начала не входит."""
    span = Span(_dt(9), _dt(10))
    assert span.contains_point(_dt(8, 59)) is False


def test_contains_point_after_end_is_false() -> None:
    """Точка позже конца не входит."""
    span = Span(_dt(9), _dt(10))
    assert span.contains_point(_dt(10, 1)) is False


# ── abuts: стык без пересечения (MEETS/MET_BY, §17.5) ─────────────────────────


def test_abuts_when_end_meets_other_start() -> None:
    """Стык ``[09,10)``→``[10,11)`` (``self.end == other.start``) → ``abuts`` истинно."""
    a = Span(_dt(9), _dt(10))
    b = Span(_dt(10), _dt(11))
    assert a.abuts(b) is True


def test_abuts_is_symmetric() -> None:
    """``abuts`` симметрично: ``[10,11)`` тоже стыкуется с ``[09,10)`` (MET_BY)."""
    a = Span(_dt(9), _dt(10))
    b = Span(_dt(10), _dt(11))
    assert b.abuts(a) is True


def test_overlapping_spans_do_not_abut() -> None:
    """Пересекающиеся интервалы **не** стыкуются (стык — без пересечения)."""
    a = Span(_dt(9), _dt(11))
    b = Span(_dt(10), _dt(12))
    assert a.abuts(b) is False
    assert b.abuts(a) is False


def test_disjoint_spans_do_not_abut() -> None:
    """Раздельные с зазором ``[09,10)``/``[11,12)`` не стыкуются."""
    a = Span(_dt(9), _dt(10))
    b = Span(_dt(11), _dt(12))
    assert a.abuts(b) is False
    assert b.abuts(a) is False


def test_abuts_and_overlaps_are_mutually_exclusive() -> None:
    """Полуоткрытость гарантирует: стык и пересечение не бывают одновременно."""
    a = Span(_dt(9), _dt(10))
    b = Span(_dt(10), _dt(11))
    assert a.abuts(b) is True
    assert a.overlaps(b) is False


# ── intersection: общий кусок либо ``None`` (§17.7, журнал Q1) ─────────────────


def test_intersection_of_overlapping_spans() -> None:
    """Пересечение ``[09,11)`` и ``[10,12)`` — интервал ``[10,11)`` без метаданных."""
    a = Span(_dt(9), _dt(11), "standup")
    b = Span(_dt(10), _dt(12), "review")
    result = a.intersection(b)
    assert result == Span(_dt(10), _dt(11))


def test_intersection_drops_metadata() -> None:
    """Пересечение — ``Span[None]``: чьи ``data`` брать, неопределимо (§7.1)."""
    a = Span(_dt(9), _dt(11), "standup")
    b = Span(_dt(10), _dt(12), "review")
    result = a.intersection(b)
    assert result is not None
    assert result.data is None


def test_intersection_of_contained_span_is_inner() -> None:
    """Пересечение объемлющего и вложенного — сам вложенный интервал."""
    outer = Span(_dt(9), _dt(12))
    inner = Span(_dt(10), _dt(11))
    assert outer.intersection(inner) == Span(_dt(10), _dt(11))


def test_intersection_of_adjacent_spans_is_none() -> None:
    """Смежные ``[09,10)``/``[10,11)`` не пересекаются → ``intersection`` = ``None`` (§17.7)."""
    a = Span(_dt(9), _dt(10))
    b = Span(_dt(10), _dt(11))
    assert a.intersection(b) is None


def test_intersection_of_disjoint_spans_is_none() -> None:
    """Раздельные ``[09,10)``/``[11,12)`` → ``intersection`` = ``None`` (§17.7)."""
    a = Span(_dt(9), _dt(10))
    b = Span(_dt(11), _dt(12))
    assert a.intersection(b) is None


def test_intersection_is_commutative_example() -> None:
    """Коммутативность на примере: ``a ∩ b == b ∩ a`` (§17.7)."""
    a = Span(_dt(9), _dt(11), "standup")
    b = Span(_dt(10), _dt(12), "review")
    assert a.intersection(b) == b.intersection(a)


# ── property-тесты (§12.1): коммутативность, связь overlaps↔intersection ───────


@given(a=st.datetimes(), b=st.datetimes(), c=st.datetimes(), d=st.datetimes())
def test_intersection_is_commutative(a: datetime, b: datetime, c: datetime, d: datetime) -> None:
    """Для любых двух валидных span'ов ``a ∩ b == b ∩ a`` (§12.1, §17.7)."""
    assume(a != b)
    assume(c != d)
    s1 = Span(min(a, b), max(a, b))
    s2 = Span(min(c, d), max(c, d))
    assert s1.intersection(s2) == s2.intersection(s1)


@given(a=st.datetimes(), b=st.datetimes(), c=st.datetimes(), d=st.datetimes())
def test_overlaps_iff_intersection_exists(
    a: datetime, b: datetime, c: datetime, d: datetime
) -> None:
    """``overlaps`` истинно ⟺ ``intersection`` вернул интервал, а не ``None`` (§12.1)."""
    assume(a != b)
    assume(c != d)
    s1 = Span(min(a, b), max(a, b))
    s2 = Span(min(c, d), max(c, d))
    assert s1.overlaps(s2) == (s1.intersection(s2) is not None)
