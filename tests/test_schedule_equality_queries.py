"""Тесты равенства ``Schedule`` и запросов ``at``/``overlapping`` (Э3 Task 14).

Спецификация: docs/spec/chronoset-v1.md §7.2, §17.3, §17.6, §12.1.

Равенство (§17.3): два ``Schedule`` равны ⟺ совпадают **мультимножество** span'ов
(состав с учётом кратностей, **независимо от порядка добавления**) **и** политика
конфликтов ``policy``. Состав сравнивается **без хеширования** span'ов (группировка по
``(start, end)``, затем ``==`` внутри группы), поэтому равенство работает и при
нехешируемых ``data`` (``dict``, §17.2). Определение ``__eq__`` делает ``Schedule``
нехешируемым — как ``list``.

Запросы: ``at(t)`` возвращает **все** span'ы, содержащие точку (``start <= t < end``,
полуоткрытость ADR-001) в порядке хранения; ``overlapping(start, end)`` — span'ы,
положительно пересекающие полуоткрытый диапазон. Оба сужают кандидатов ``bisect``-ом по
началам (ADR-007) и сверяют awareness аргументов с режимом расписания: несовпадение →
``TimezoneMismatchError`` (§17.6), а не «голый» ``TypeError``. Для пустого расписания
режим tz ещё не зафиксирован — аргумент любой awareness допустим.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

from chronoset import (
    ConflictPolicy,
    Schedule,
    Span,
    TimezoneMismatchError,
)

UTC = timezone.utc


def _dt(hour: int, minute: int = 0) -> datetime:
    """Naive-``datetime`` того же дня — краткая запись границ ``[H, H)``."""
    return datetime(2026, 7, 3, hour, minute)


def _aware(hour: int, minute: int = 0, tz: timezone = UTC) -> datetime:
    """Aware-``datetime`` того же дня в зоне ``tz`` (по умолчанию UTC)."""
    return datetime(2026, 7, 3, hour, minute, tzinfo=tz)


# ── равенство: мультимножество + policy, без хеширования (§17.3) ────────────────


def test_equal_same_spans_same_order() -> None:
    """Одинаковый состав в одинаковом порядке → равны (§17.3)."""
    a = Span(_dt(9), _dt(10), "x")
    b = Span(_dt(14), _dt(15), "y")
    assert Schedule([a, b]) == Schedule([a, b])


def test_equal_independent_of_insertion_order() -> None:
    """Равны при совпадении мультимножества **независимо от порядка добавления** (§17.3)."""
    a = Span(_dt(9), _dt(10), "x")
    b = Span(_dt(14), _dt(15), "y")
    assert Schedule([a, b]) == Schedule([b, a])


def test_equal_independent_of_order_among_ties() -> None:
    """Ничьи по ``(start, end)`` с разными ``data``: равны независимо от порядка (§17.3, §17.4)."""
    a = Span(_dt(9), _dt(10), "a")
    b = Span(_dt(9), _dt(10), "b")
    assert Schedule([a, b]) == Schedule([b, a])


def test_equal_respects_multiplicity() -> None:
    """Совпадающие кратности дублей → равны (мультимножество, §17.3)."""
    a = Span(_dt(9), _dt(10), "x")
    assert Schedule([a, a]) == Schedule([a, a])


def test_not_equal_when_multiplicity_differs() -> None:
    """Мультимножество учитывает кратность: ``[a]`` ≠ ``[a, a]`` (§17.3)."""
    a = Span(_dt(9), _dt(10), "x")
    assert Schedule([a]) != Schedule([a, a])


def test_not_equal_when_data_differs_at_same_bounds() -> None:
    """Разные ``data`` при равных границах — разные span'ы, расписания не равны (§17.1, §17.3)."""
    assert Schedule([Span(_dt(9), _dt(10), "a")]) != Schedule([Span(_dt(9), _dt(10), "b")])


def test_not_equal_when_bounds_differ() -> None:
    """Разные границы span'ов → не равны (§17.3)."""
    assert Schedule([Span(_dt(9), _dt(10))]) != Schedule([Span(_dt(9), _dt(11))])


def test_not_equal_different_length() -> None:
    """Разное число span'ов → не равны (§17.3)."""
    a = Span(_dt(9), _dt(10), "x")
    assert Schedule([a]) != Schedule([a, Span(_dt(14), _dt(15), "y")])


def test_not_equal_same_total_different_group_multiplicity() -> None:
    """Равный размер, но разная кратность внутри группы ``(start, end)`` → не равны (§17.3)."""
    a = Span(_dt(9), _dt(10), "x")
    c = Span(_dt(14), _dt(15), "y")
    # (9,10)×2 + (14,15)×1  vs  (9,10)×1 + (14,15)×2 — тот же размер и те же ключи групп.
    assert Schedule([a, a, c]) != Schedule([a, c, c])


def test_not_equal_same_total_different_group_structure() -> None:
    """Равный размер, но разное число групп по ``(start, end)`` → не равны (§17.3)."""
    a = Span(_dt(9), _dt(10), "x")
    b = Span(_dt(9), _dt(10), "y")  # та же граница, другая ``data`` → та же группа, что у ``a``
    c = Span(_dt(14), _dt(15), "z")
    # одна группа (9,10) из двух  vs  две группы (9,10),(14,15) — при равном размере.
    assert Schedule([a, b]) != Schedule([a, c])


def test_not_equal_when_policy_differs() -> None:
    """Различие ``policy`` → не равны, даже при совпадении состава (§17.3, ADR-009)."""
    a = Span(_dt(9), _dt(10), "x")
    assert Schedule([a]) != Schedule([a], policy=ConflictPolicy.FORBID)


def test_equal_same_policy_forbid() -> None:
    """Совпадение состава **и** ``FORBID``-политики → равны (§17.3)."""
    a = Span(_dt(9), _dt(10), "x")
    left = Schedule([a], policy=ConflictPolicy.FORBID)
    right = Schedule([a], policy=ConflictPolicy.FORBID)
    assert left == right


def test_empty_schedules_equal() -> None:
    """Два пустых расписания с одной политикой равны."""
    assert Schedule() == Schedule()


def test_empty_schedules_differ_by_policy() -> None:
    """Пустые расписания с разной политикой не равны (§17.3)."""
    assert Schedule() != Schedule(policy=ConflictPolicy.FORBID)


def test_equality_without_hashing_unhashable_data() -> None:
    """Сравнение без хеширования: равенство при нехешируемых ``dict``-``data`` (§17.2, §17.3)."""
    left = Schedule([Span(_dt(9), _dt(10), {"label": "Standup"})])
    right = Schedule([Span(_dt(9), _dt(10), {"label": "Standup"})])
    assert left == right


def test_inequality_without_hashing_unhashable_data() -> None:
    """Различие нехешируемых ``dict``-``data`` при равных границах → не равны (§17.1, §17.3)."""
    left = Schedule([Span(_dt(9), _dt(10), {"label": "Standup"})])
    right = Schedule([Span(_dt(9), _dt(10), {"label": "Design review"})])
    assert left != right


def test_equality_multiset_of_unhashable_data_ignores_order() -> None:
    """Мультимножество нехешируемых ``dict``-span'ов на одних границах — по составу, не порядку."""
    a = Span(_dt(9), _dt(10), {"k": "a"})
    b = Span(_dt(9), _dt(10), {"k": "b"})
    assert Schedule([a, b]) == Schedule([b, a])


def test_not_equal_to_non_schedule() -> None:
    """Сравнение с не-``Schedule`` → не равны (``__eq__`` возвращает ``NotImplemented``)."""
    schedule = Schedule([Span(_dt(9), _dt(10))])
    assert schedule != object()
    assert schedule != [Span(_dt(9), _dt(10))]
    assert schedule != 42
    # Проверяем и прямой ``==``-путь (``NotImplemented`` → ``False``), не только ``!=``.
    assert (schedule == "not a schedule") is False


def test_equal_reflexive() -> None:
    """Расписание равно самому себе (в т.ч. с нехешируемыми ``data``)."""
    schedule = Schedule([Span(_dt(9), _dt(10), {"k": "v"})])
    assert schedule == schedule


def test_equal_is_symmetric() -> None:
    """Равенство симметрично: ``x == y`` ⟺ ``y == x`` (§17.3)."""
    a = Span(_dt(9), _dt(10), "x")
    b = Span(_dt(14), _dt(15), "y")
    left = Schedule([a, b])
    right = Schedule([b, a])
    assert left == right
    assert right == left


def test_schedule_is_unhashable() -> None:
    """Определение ``__eq__`` делает ``Schedule`` нехешируемым — как ``list``."""
    with pytest.raises(TypeError):
        hash(Schedule([Span(_dt(9), _dt(10))]))


# ── at: все span'ы, содержащие точку; полуоткрытость (§7.2, ADR-001) ────────────


def test_at_returns_all_overlapping_spans() -> None:
    """``at`` возвращает **все** span'ы, содержащие точку — конфликт виден (§7.4)."""
    s = Schedule(
        [
            Span(_dt(9), _dt(10), "standup"),
            Span(_dt(9, 30), _dt(11), "review"),
        ]
    )
    assert [sp.data for sp in s.at(_dt(9, 45))] == ["standup", "review"]


def test_at_start_is_inclusive() -> None:
    """Начало интервала входит в ``[start, end)`` (полуоткрытость, ADR-001)."""
    s = Schedule([Span(_dt(9), _dt(10), "x")])
    assert [sp.data for sp in s.at(_dt(9))] == ["x"]


def test_at_end_is_exclusive() -> None:
    """Конец интервала исключён из ``[start, end)`` (полуоткрытость, ADR-001)."""
    s = Schedule([Span(_dt(9), _dt(10), "x")])
    assert s.at(_dt(10)) == []


def test_at_point_before_all_returns_empty() -> None:
    """Точка раньше всех span'ов → пусто."""
    s = Schedule([Span(_dt(9), _dt(10))])
    assert s.at(_dt(8)) == []


def test_at_point_after_all_returns_empty() -> None:
    """Точка позже всех span'ов → пусто (``bisect`` отсекает кандидатов)."""
    s = Schedule([Span(_dt(9), _dt(10))])
    assert s.at(_dt(11)) == []


def test_at_empty_schedule_returns_empty() -> None:
    """Запрос к пустому расписанию → пусто."""
    assert Schedule().at(_dt(9)) == []


def test_at_adjacent_boundary_belongs_to_second() -> None:
    """В точке стыка ``[09,10)``/``[10,11)`` содержится только второй span (ADR-001)."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(10), _dt(11), "b")])
    assert [sp.data for sp in s.at(_dt(10))] == ["b"]


def test_at_preserves_storage_order() -> None:
    """Совпавшие span'ы возвращаются в порядке хранения ``(start, end)`` (§17.4)."""
    s = Schedule(
        [
            Span(_dt(9), _dt(12), "wide"),
            Span(_dt(9, 30), _dt(11), "mid"),
        ]
    )
    assert [sp.data for sp in s.at(_dt(10))] == ["wide", "mid"]


def test_at_returns_duplicates_with_multiplicity() -> None:
    """Мультимножество: дубль, содержащий точку, возвращается с кратностью (ADR-004)."""
    a = Span(_dt(9), _dt(10), "x")
    s = Schedule([a, a])
    assert len(s.at(_dt(9, 30))) == 2


def test_at_skips_span_that_ends_before_point() -> None:
    """Span, кончившийся до точки, не возвращается (``bisect`` не отсёк — фильтр по концу)."""
    s = Schedule([Span(_dt(9), _dt(10), "early"), Span(_dt(9, 30), _dt(12), "late")])
    assert [sp.data for sp in s.at(_dt(11))] == ["late"]


def test_at_aware_schedule_matches_by_absolute_moment() -> None:
    """Aware ``t`` в иной IANA-зоне сопоставляется по абсолютному моменту (§10, §17.6)."""
    plus_two = timezone(timedelta(hours=2))
    s = Schedule([Span(_aware(9), _aware(10), "x")])  # 09:00Z..10:00Z
    # 11:30+02:00 == 09:30Z — внутри интервала
    assert [sp.data for sp in s.at(datetime(2026, 7, 3, 11, 30, tzinfo=plus_two))] == ["x"]


# ── at: awareness аргумента vs режим расписания (§17.6) ─────────────────────────


def test_at_aware_schedule_naive_arg_raises() -> None:
    """Aware-расписание, naive-``t`` → ``TimezoneMismatchError``, не голый ``TypeError`` (§17.6)."""
    s = Schedule([Span(_aware(9), _aware(10))])
    with pytest.raises(TimezoneMismatchError):
        s.at(_dt(9, 30))


def test_at_naive_schedule_aware_arg_raises() -> None:
    """Naive-расписание, aware-``t`` → ``TimezoneMismatchError`` (§17.6)."""
    s = Schedule([Span(_dt(9), _dt(10))])
    with pytest.raises(TimezoneMismatchError):
        s.at(_aware(9, 30))


def test_at_empty_schedule_accepts_any_awareness() -> None:
    """Пустое расписание не фиксирует режим tz: ``t`` любой awareness допустим (§17.6)."""
    assert Schedule().at(_dt(9)) == []
    assert Schedule().at(_aware(9)) == []


# ── overlapping: пересекающие полуоткрытый диапазон (§7.2, ADR-001) ─────────────


def test_overlapping_returns_intersecting() -> None:
    """``overlapping`` возвращает span'ы, положительно пересекающие диапазон (§7.2)."""
    s = Schedule(
        [
            Span(_dt(9), _dt(10), "standup"),
            Span(_dt(9, 30), _dt(11), "review"),
            Span(_dt(14), _dt(15), "1:1"),
        ]
    )
    assert [sp.data for sp in s.overlapping(_dt(10, 30), _dt(12))] == ["review"]


def test_overlapping_includes_multiple_in_storage_order() -> None:
    """Несколько пересекающих span'ов — в порядке хранения ``(start, end)`` (§17.4)."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(9, 30), _dt(11), "b")])
    assert [sp.data for sp in s.overlapping(_dt(9, 45), _dt(13))] == ["a", "b"]


def test_overlapping_adjacent_range_after_span_excluded() -> None:
    """Диапазон ``[10,11)``, смежный к span'у ``[9,10)``, его не пересекает (ADR-001)."""
    s = Schedule([Span(_dt(9), _dt(10), "x")])
    assert s.overlapping(_dt(10), _dt(11)) == []


def test_overlapping_adjacent_range_before_span_excluded() -> None:
    """Диапазон ``[9,10)``, смежный к span'у ``[10,11)``, его не пересекает (ADR-001)."""
    s = Schedule([Span(_dt(10), _dt(11), "x")])
    assert s.overlapping(_dt(9), _dt(10)) == []


def test_overlapping_range_inside_span() -> None:
    """Диапазон целиком внутри span'а — span пересекает его."""
    s = Schedule([Span(_dt(9), _dt(12), "x")])
    assert [sp.data for sp in s.overlapping(_dt(10), _dt(11))] == ["x"]


def test_overlapping_span_inside_range() -> None:
    """Span целиком внутри диапазона — попадает в результат."""
    s = Schedule([Span(_dt(10), _dt(11), "x")])
    assert [sp.data for sp in s.overlapping(_dt(9), _dt(12))] == ["x"]


def test_overlapping_empty_schedule_returns_empty() -> None:
    """Запрос к пустому расписанию → пусто."""
    assert Schedule().overlapping(_dt(9), _dt(10)) == []


def test_overlapping_none_intersect_returns_empty() -> None:
    """Диапазон вне всех span'ов → пусто."""
    s = Schedule([Span(_dt(9), _dt(10), "x")])
    assert s.overlapping(_dt(14), _dt(15)) == []


def test_overlapping_skips_span_ending_before_range() -> None:
    """Span, кончившийся до начала диапазона, не возвращается (фильтр ``start < span.end``)."""
    s = Schedule([Span(_dt(9), _dt(10), "early"), Span(_dt(13), _dt(14), "in")])
    assert [sp.data for sp in s.overlapping(_dt(11), _dt(15))] == ["in"]


def test_overlapping_prunes_span_starting_after_range() -> None:
    """Span с ``start >= end`` диапазона отсекается ``bisect``-ом (не в результате)."""
    s = Schedule([Span(_dt(9), _dt(10), "in"), Span(_dt(12), _dt(13), "after")])
    assert [sp.data for sp in s.overlapping(_dt(8), _dt(11))] == ["in"]


def test_overlapping_returns_duplicates_with_multiplicity() -> None:
    """Мультимножество: пересекающий дубль возвращается с кратностью (ADR-004)."""
    a = Span(_dt(9), _dt(11), "x")
    s = Schedule([a, a])
    assert len(s.overlapping(_dt(10), _dt(12))) == 2


# ── overlapping: awareness обоих аргументов vs режим (§17.6) ────────────────────


def test_overlapping_aware_schedule_naive_start_raises() -> None:
    """Aware-расписание, naive-``start`` → ``TimezoneMismatchError`` (§17.6)."""
    s = Schedule([Span(_aware(9), _aware(10))])
    with pytest.raises(TimezoneMismatchError):
        s.overlapping(_dt(9), _aware(11))


def test_overlapping_aware_schedule_naive_end_raises() -> None:
    """Несовпадение awareness у второго аргумента ``end`` → ``TimezoneMismatchError`` (§17.6)."""
    s = Schedule([Span(_aware(9), _aware(10))])
    with pytest.raises(TimezoneMismatchError):
        s.overlapping(_aware(9), _dt(11))


def test_overlapping_naive_schedule_aware_arg_raises() -> None:
    """Naive-расписание, aware-аргумент → ``TimezoneMismatchError`` (§17.6)."""
    s = Schedule([Span(_dt(9), _dt(10))])
    with pytest.raises(TimezoneMismatchError):
        s.overlapping(_aware(9), _aware(11))


def test_overlapping_empty_schedule_accepts_any_awareness() -> None:
    """Пустое расписание не фиксирует режим tz: аргументы любой awareness допустимы (§17.6)."""
    assert Schedule().overlapping(_dt(9), _dt(10)) == []
    assert Schedule().overlapping(_aware(9), _aware(10)) == []


# ── property-инварианты (§12.1) ────────────────────────────────────────────────

_SAFE_MIN = datetime(2000, 1, 1)
_SAFE_MAX = datetime(2100, 1, 1)


@st.composite
def _naive_spans(draw: st.DrawFn) -> Span[int]:
    """Стратегия валидных naive-``Span[int]`` (строго положительная длительность)."""
    start = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    delta = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    return Span(start, start + delta, draw(st.integers()))


@given(
    spans=st.lists(_naive_spans(), max_size=8),
    t=st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX),
)
def test_at_returns_exactly_containing_spans_property(spans: list[Span[int]], t: datetime) -> None:
    """Корректность ``at`` (§12.1): возвращены ровно span'ы, содержащие ``t``, и только они."""
    schedule = Schedule(spans)
    result = schedule.at(t)
    assert all(sp.contains_point(t) for sp in result)
    # Полнота и отсутствие «лишних»: ``bisect``-сужение не теряет ни одного содержащего span'а.
    assert result == [sp for sp in schedule if sp.contains_point(t)]


@given(
    spans=st.lists(_naive_spans(), max_size=8),
    a=st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX),
    b=st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX),
)
def test_overlapping_returns_exactly_intersecting_property(
    spans: list[Span[int]], a: datetime, b: datetime
) -> None:
    """Корректность ``overlapping`` (§12.1): результат — ровно пересекающие диапазон span'ы."""
    start, end = sorted((a, b))
    schedule = Schedule(spans)
    result = schedule.overlapping(start, end)
    # ``bisect``-сужение по началам не теряет ни одного пересекающего span'а.
    assert result == [sp for sp in schedule if sp.start < end and start < sp.end]


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_equality_is_reflexive_property(spans: list[Span[int]]) -> None:
    """Любое расписание равно самому себе и своей перестроенной копии (§17.3)."""
    schedule = Schedule(spans)
    assert schedule == schedule
    assert schedule == Schedule(list(schedule))


@given(spans=st.lists(_naive_spans(), min_size=1, max_size=8), seed=st.integers())
def test_equality_independent_of_order_property(spans: list[Span[int]], seed: int) -> None:
    """Перестановка входных span'ов не меняет расписание по равенству (§17.3)."""
    rotation = seed % len(spans)
    shuffled = spans[rotation:] + spans[:rotation]
    assert Schedule(spans) == Schedule(shuffled)
