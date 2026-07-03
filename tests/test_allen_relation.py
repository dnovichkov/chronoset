"""Тесты ``Span.relation`` — отношения Аллена по таблице §17.5 (Task 10 [Э2]).

Спецификация: docs/spec/chronoset-v1.md §7.1, §17.5, §12.1.

Порядок TDD: сначала падающие тесты 13 ветвей и property-инварианты (Red), затем
``Span.relation`` доводит до зелёного (Green). Условия ветвей, таблица обратных и
предикаты 13 отношений продублированы из §17.5 **вручную** — тест остаётся
независимой сверкой реализации со спецификацией, а не тавтологией «реализация ==
реализация». Property-инварианты §12.1: для любой пары истинно **ровно одно** из 13;
``a.relation(b)`` обратно ``b.relation(a)``; ``overlaps`` истинно ровно для девяти
отношений (согласованность с полуоткрытостью, ADR-001).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from chronoset import AllenRelation, Span


def _dt(hour: int) -> datetime:
    """Построить naive-``datetime`` того же дня — для краткой записи ``[H, H)``."""
    return datetime(2026, 7, 3, hour)


# ── Канонические примеры всех 13 ветвей §17.5 ─────────────────────────────────
# Тройки ``(A, B, ожидаемое A.relation(B))``. Границы — в часах; равные начала/концы
# (STARTS/FINISHES/EQUALS/MEETS/MET_BY и их обратные) заданы намеренно — их покрытие
# требует чекбокс Task 10.
_RELATION_TABLE: list[tuple[Span[None], Span[None], AllenRelation]] = [
    (Span(_dt(9), _dt(10)), Span(_dt(11), _dt(12)), AllenRelation.BEFORE),
    (Span(_dt(9), _dt(10)), Span(_dt(10), _dt(11)), AllenRelation.MEETS),
    (Span(_dt(9), _dt(11)), Span(_dt(10), _dt(12)), AllenRelation.OVERLAPS),
    (Span(_dt(9), _dt(10)), Span(_dt(9), _dt(11)), AllenRelation.STARTS),
    (Span(_dt(10), _dt(11)), Span(_dt(9), _dt(12)), AllenRelation.DURING),
    (Span(_dt(10), _dt(12)), Span(_dt(9), _dt(12)), AllenRelation.FINISHES),
    (Span(_dt(9), _dt(10)), Span(_dt(9), _dt(10)), AllenRelation.EQUALS),
    (Span(_dt(9), _dt(12)), Span(_dt(10), _dt(12)), AllenRelation.FINISHED_BY),
    (Span(_dt(9), _dt(12)), Span(_dt(10), _dt(11)), AllenRelation.CONTAINS),
    (Span(_dt(9), _dt(12)), Span(_dt(9), _dt(10)), AllenRelation.STARTED_BY),
    (Span(_dt(10), _dt(12)), Span(_dt(9), _dt(11)), AllenRelation.OVERLAPPED_BY),
    (Span(_dt(10), _dt(11)), Span(_dt(9), _dt(10)), AllenRelation.MET_BY),
    (Span(_dt(11), _dt(12)), Span(_dt(9), _dt(10)), AllenRelation.AFTER),
]

# Предикаты 13 отношений §17.5 от ``(a1, a2, b1, b2)`` — независимая копия таблицы
# условий. Property-тест требует, чтобы для любой пары истинным был **ровно один**
# предикат и он совпадал с результатом ``Span.relation`` (перекрёстная сверка §12.1).
_CONDITIONS: list[
    tuple[AllenRelation, Callable[[datetime, datetime, datetime, datetime], bool]]
] = [
    (AllenRelation.BEFORE, lambda a1, a2, b1, b2: a2 < b1),
    (AllenRelation.MEETS, lambda a1, a2, b1, b2: a2 == b1),
    (AllenRelation.OVERLAPS, lambda a1, a2, b1, b2: a1 < b1 < a2 < b2),
    (AllenRelation.STARTS, lambda a1, a2, b1, b2: a1 == b1 and a2 < b2),
    (AllenRelation.DURING, lambda a1, a2, b1, b2: a1 > b1 and a2 < b2),
    (AllenRelation.FINISHES, lambda a1, a2, b1, b2: a1 > b1 and a2 == b2),
    (AllenRelation.EQUALS, lambda a1, a2, b1, b2: a1 == b1 and a2 == b2),
    (AllenRelation.FINISHED_BY, lambda a1, a2, b1, b2: a1 < b1 and a2 == b2),
    (AllenRelation.CONTAINS, lambda a1, a2, b1, b2: a1 < b1 and a2 > b2),
    (AllenRelation.STARTED_BY, lambda a1, a2, b1, b2: a1 == b1 and a2 > b2),
    (AllenRelation.OVERLAPPED_BY, lambda a1, a2, b1, b2: b1 < a1 < b2 < a2),
    (AllenRelation.MET_BY, lambda a1, a2, b1, b2: a1 == b2),
    (AllenRelation.AFTER, lambda a1, a2, b1, b2: a1 > b2),
]

# Четыре отношения, при которых ``overlaps`` ложно (§17.5): смежность и раздельность.
_NON_OVERLAPPING = frozenset(
    {
        AllenRelation.BEFORE,
        AllenRelation.MEETS,
        AllenRelation.MET_BY,
        AllenRelation.AFTER,
    }
)

# Пул небольших целых часов + положительная длина: пары строятся **без** фильтрации
# (``a_start < a_end`` по построению), а мелкие значения дают частые совпадения
# концов/начал — property активно проходит по «равным» отношениям, а не только по
# общему положению.
_HOUR = st.integers(min_value=0, max_value=6)
_LEN = st.integers(min_value=1, max_value=6)


# ── Все 13 ветвей по таблице §17.5 (включая равные концы) ─────────────────────


def test_relation_table_covers_all_13() -> None:
    """Набор примеров покрывает все 13 отношений — по одному на ветвь (§17.5)."""
    assert {expected for _, _, expected in _RELATION_TABLE} == set(AllenRelation)


@pytest.mark.parametrize(("a", "b", "expected"), _RELATION_TABLE)
def test_relation_matches_table(a: Span[None], b: Span[None], expected: AllenRelation) -> None:
    """``a.relation(b)`` — ожидаемое отношение §17.5, включая случаи равных концов."""
    assert a.relation(b) is expected


@pytest.mark.parametrize(("a", "b", "expected"), _RELATION_TABLE)
def test_relation_is_inverse_when_swapped(
    a: Span[None], b: Span[None], expected: AllenRelation
) -> None:
    """``b.relation(a)`` обратно ``a.relation(b)`` для всех 13 ветвей (§17.5).

    Заодно явно покрывает обратные ветви с равными концами: ``STARTED_BY``/
    ``FINISHED_BY``/``MET_BY`` как зеркала ``STARTS``/``FINISHES``/``MEETS``.
    """
    assert b.relation(a) is expected.inverse


# ── property-инварианты §12.1 ─────────────────────────────────────────────────


@given(a_start=_HOUR, a_len=_LEN, b_start=_HOUR, b_len=_LEN)
def test_exactly_one_of_13_relations_holds(
    a_start: int, a_len: int, b_start: int, b_len: int
) -> None:
    """Ровно одно из 13 условий §17.5 истинно, и оно = ``relation`` (§12.1).

    Полнота (хотя бы одно) и взаимная исключительность (не более одного) таблицы
    Аллена проверяются перечислением независимых предикатов :data:`_CONDITIONS`.
    """
    a = Span(_dt(a_start), _dt(a_start + a_len))
    b = Span(_dt(b_start), _dt(b_start + b_len))
    holding = [rel for rel, cond in _CONDITIONS if cond(a.start, a.end, b.start, b.end)]
    assert len(holding) == 1
    assert a.relation(b) is holding[0]


@given(a_start=_HOUR, a_len=_LEN, b_start=_HOUR, b_len=_LEN)
def test_relation_swap_is_inverse(a_start: int, a_len: int, b_start: int, b_len: int) -> None:
    """``a.relation(b).inverse == b.relation(a)`` для любой пары (§12.1, §17.5)."""
    a = Span(_dt(a_start), _dt(a_start + a_len))
    b = Span(_dt(b_start), _dt(b_start + b_len))
    assert a.relation(b).inverse is b.relation(a)


# ── привязка к ADR-001: overlaps истинно ровно для девяти отношений (§17.5) ────


def test_exactly_nine_relations_overlap() -> None:
    """Ровно девять из 13 отношений соответствуют пересечению (§17.5)."""
    assert len(AllenRelation) - len(_NON_OVERLAPPING) == 9


@given(a_start=_HOUR, a_len=_LEN, b_start=_HOUR, b_len=_LEN)
def test_overlaps_iff_relation_is_one_of_the_nine(
    a_start: int, a_len: int, b_start: int, b_len: int
) -> None:
    """``overlaps`` истинно ⟺ отношение не из четырёх краевых (§17.5, ADR-001)."""
    a = Span(_dt(a_start), _dt(a_start + a_len))
    b = Span(_dt(b_start), _dt(b_start + b_len))
    assert a.overlaps(b) == (a.relation(b) not in _NON_OVERLAPPING)
