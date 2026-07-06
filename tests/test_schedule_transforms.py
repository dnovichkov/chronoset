"""Тесты иммутабельных трансформаций ``Schedule`` (Э3 Task 13).

Спецификация: docs/spec/chronoset-v1.md §7.2, §17.1, §17.6, §18 №11, §12.1, §12.2.

Четыре трансформации возвращают **новый** ``Schedule`` с той же ``policy`` (иммутабельность,
ADR-002), исходный не мутируют. ``with_span``/``with_spans`` — «добавляющие»: в режиме
``FORBID`` пересекающийся слот отклоняется :class:`ConflictError` (исходный неизменён),
``with_spans`` — по принципу «всё-или-ничего». ``without``/``filter`` — «вычитающие»:
подмножество бесконфликтного расписания заведомо бесконфликтно, поэтому от политики они не
зависят и awareness аргумента не проверяют (§17.6 их не перечисляет). ``without`` удаляет
**все** равные вхождения (§17.1, §18 №11); ``filter`` — запрос-подмножество по предикату.
"""

from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

from chronoset import (
    ConflictError,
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


# ── with_span: новый Schedule, та же policy, исходный неизменён ────────────────


def test_with_span_returns_new_schedule_with_added_span() -> None:
    """``with_span`` возвращает новый ``Schedule``, содержащий добавленный span (§7.2)."""
    original = Schedule([Span(_dt(9), _dt(10), "standup")])
    updated = original.with_span(Span(_dt(14), _dt(15), "1:1"))
    assert len(updated) == 2
    assert [sp.data for sp in updated] == ["standup", "1:1"]


def test_with_span_does_not_mutate_original() -> None:
    """Исходный ``Schedule`` не меняется — трансформация иммутабельна (ADR-002)."""
    original = Schedule([Span(_dt(9), _dt(10), "standup")])
    original.with_span(Span(_dt(14), _dt(15), "1:1"))
    assert len(original) == 1
    assert original[0].data == "standup"


def test_with_span_is_not_the_same_object() -> None:
    """``with_span`` не возвращает сам исходный объект (новый экземпляр)."""
    original = Schedule([Span(_dt(9), _dt(10))])
    assert original.with_span(Span(_dt(14), _dt(15))) is not original


def test_with_span_preserves_allow_policy() -> None:
    """Результат наследует политику ``ALLOW`` исходного расписания (§7.2)."""
    original = Schedule([Span(_dt(9), _dt(10))], policy=ConflictPolicy.ALLOW)
    assert original.with_span(Span(_dt(14), _dt(15))).policy is ConflictPolicy.ALLOW


def test_with_span_preserves_forbid_policy() -> None:
    """Результат наследует политику ``FORBID`` исходного расписания (§7.2)."""
    original = Schedule([Span(_dt(9), _dt(10))], policy=ConflictPolicy.FORBID)
    assert original.with_span(Span(_dt(14), _dt(15))).policy is ConflictPolicy.FORBID


def test_with_span_keeps_result_sorted() -> None:
    """Добавленный span встаёт на своё место в порядке ``(start, end)`` (§17.4)."""
    original = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(14), _dt(15), "c")])
    updated = original.with_span(Span(_dt(11), _dt(12), "b"))
    assert [sp.data for sp in updated] == ["a", "b", "c"]


def test_with_span_allow_permits_overlap() -> None:
    """В ``ALLOW`` добавление пересекающегося слота разрешено (мультимножество, ADR-004)."""
    original = Schedule([Span(_dt(9), _dt(11), "a")])
    updated = original.with_span(Span(_dt(10), _dt(12), "b"))
    assert len(updated) == 2


# ── with_span: FORBID отклоняет пересечение, исходный неизменён (§12.2) ────────


def test_with_span_forbid_rejects_overlap() -> None:
    """В ``FORBID`` пересекающийся слот → :class:`ConflictError` (§7.4, §12.2)."""
    room = Schedule([Span(_dt(9), _dt(10), "standup")], policy=ConflictPolicy.FORBID)
    with pytest.raises(ConflictError):
        room.with_span(Span(_dt(9, 30), _dt(10, 30), "review"))


def test_with_span_forbid_conflict_reports_incoming_and_existing() -> None:
    """``ConflictError`` из ``with_span`` указывает добавляемый span как ``incoming`` (§11)."""
    existing = Span(_dt(9), _dt(10), "standup")
    incoming = Span(_dt(9, 30), _dt(10, 30), "review")
    room = Schedule([existing], policy=ConflictPolicy.FORBID)
    with pytest.raises(ConflictError) as exc_info:
        room.with_span(incoming)
    assert exc_info.value.incoming == incoming
    assert exc_info.value.existing == existing


def test_with_span_forbid_reports_incoming_even_when_starting_earlier() -> None:
    """Добавляемый span остаётся ``incoming``, даже если начинается раньше существующего.

    Порядок сторон определяется семантикой добавления, а не сортировкой: добавляемый
    span — всегда ``incoming``, независимо от того, левее он или правее по ``(start, end)``.
    """
    existing = Span(_dt(10), _dt(12), "existing")
    incoming = Span(_dt(9), _dt(11), "incoming")
    room = Schedule([existing], policy=ConflictPolicy.FORBID)
    with pytest.raises(ConflictError) as exc_info:
        room.with_span(incoming)
    assert exc_info.value.incoming == incoming
    assert exc_info.value.existing == existing


def test_with_span_forbid_rejection_leaves_original_unchanged() -> None:
    """При отклонении ``with_span`` исходный ``FORBID``-``Schedule`` не меняется (§7.4, §12.2)."""
    room = Schedule([Span(_dt(9), _dt(10), "standup")], policy=ConflictPolicy.FORBID)
    with pytest.raises(ConflictError):
        room.with_span(Span(_dt(9, 30), _dt(10, 30), "review"))
    assert len(room) == 1
    assert room[0].data == "standup"


def test_with_span_forbid_permits_adjacent() -> None:
    """В ``FORBID`` смежный слот ``[10,11)`` к ``[09,10)`` не пересекается → ок (ADR-001)."""
    room = Schedule([Span(_dt(9), _dt(10), "standup")], policy=ConflictPolicy.FORBID)
    updated = room.with_span(Span(_dt(10), _dt(11), "sync"))
    assert len(updated) == 2
    assert updated.policy is ConflictPolicy.FORBID


def test_with_span_forbid_awareness_mismatch_raises() -> None:
    """В ``FORBID`` naive-слот к aware-расписанию → ``TimezoneMismatchError`` (§17.6)."""
    room = Schedule([Span(_aware(9), _aware(10))], policy=ConflictPolicy.FORBID)
    with pytest.raises(TimezoneMismatchError):
        room.with_span(Span(_dt(14), _dt(15)))


def test_with_span_allow_awareness_mismatch_raises() -> None:
    """В ``ALLOW`` смешение awareness при добавлении → ``TimezoneMismatchError`` (§17.6)."""
    schedule = Schedule([Span(_aware(9), _aware(10))])
    with pytest.raises(TimezoneMismatchError):
        schedule.with_span(Span(_dt(14), _dt(15)))


def test_with_spans_awareness_mismatch_raises() -> None:
    """``with_spans`` с naive-слотом к aware-расписанию → ``TimezoneMismatchError`` (§17.6).

    §17.6 перечисляет ``with_spans`` среди «добавляющих» операций, сверяющих awareness;
    проверка идёт через конструктор при пересборке, но пусть будет закреплена явно.
    """
    schedule = Schedule([Span(_aware(9), _aware(10))])
    with pytest.raises(TimezoneMismatchError):
        schedule.with_spans([Span(_aware(11), _aware(12)), Span(_dt(14), _dt(15))])


# ── with_spans: пакетное добавление, «всё-или-ничего» в FORBID ─────────────────


def test_with_spans_adds_all() -> None:
    """``with_spans`` добавляет все переданные span'ы в новый ``Schedule`` (§7.2)."""
    original = Schedule([Span(_dt(9), _dt(10), "a")])
    updated = original.with_spans([Span(_dt(11), _dt(12), "b"), Span(_dt(13), _dt(14), "c")])
    assert [sp.data for sp in updated] == ["a", "b", "c"]


def test_with_spans_empty_iterable_returns_equal_schedule() -> None:
    """``with_spans([])`` возвращает новый, но равный по составу ``Schedule``."""
    original = Schedule([Span(_dt(9), _dt(10), "a")])
    updated = original.with_spans([])
    assert updated is not original
    assert len(updated) == 1
    assert updated[0].data == "a"


def test_with_spans_preserves_policy() -> None:
    """``with_spans`` сохраняет политику исходного расписания (§7.2)."""
    original = Schedule([Span(_dt(9), _dt(10))], policy=ConflictPolicy.FORBID)
    assert original.with_spans([Span(_dt(11), _dt(12))]).policy is ConflictPolicy.FORBID


def test_with_spans_does_not_mutate_original() -> None:
    """``with_spans`` не меняет исходное расписание (иммутабельность, ADR-002)."""
    original = Schedule([Span(_dt(9), _dt(10), "a")])
    original.with_spans([Span(_dt(11), _dt(12), "b")])
    assert len(original) == 1


def test_with_spans_forbid_all_or_nothing_on_conflict_with_existing() -> None:
    """В ``FORBID`` если хоть один из пакета пересекает существующий — отклоняется весь пакет."""
    room = Schedule([Span(_dt(9), _dt(10), "standup")], policy=ConflictPolicy.FORBID)
    with pytest.raises(ConflictError):
        room.with_spans([Span(_dt(11), _dt(12), "ok"), Span(_dt(9, 30), _dt(10, 30), "clash")])
    assert len(room) == 1  # исходный неизменён — ничего не добавлено


def test_with_spans_forbid_all_or_nothing_on_conflict_within_batch() -> None:
    """В ``FORBID`` пересечение **внутри** пакета отклоняет весь пакет (§12.2)."""
    room: Schedule[str] = Schedule(policy=ConflictPolicy.FORBID)
    with pytest.raises(ConflictError):
        room.with_spans([Span(_dt(9), _dt(11), "a"), Span(_dt(10), _dt(12), "b")])
    assert len(room) == 0


def test_with_spans_forbid_accepts_disjoint_batch() -> None:
    """В ``FORBID`` непересекающийся пакет принимается целиком."""
    room = Schedule([Span(_dt(9), _dt(10), "standup")], policy=ConflictPolicy.FORBID)
    updated = room.with_spans([Span(_dt(10), _dt(11), "sync"), Span(_dt(14), _dt(15), "1:1")])
    assert len(updated) == 3


def test_with_spans_accepts_one_shot_iterator() -> None:
    """``with_spans`` принимает одноразовый итератор (материализуется единожды)."""
    original = Schedule([Span(_dt(9), _dt(10), "a")])
    updated = original.with_spans(iter([Span(_dt(11), _dt(12), "b")]))
    assert len(updated) == 2


# ── without: удаляет ВСЕ равные вхождения (§17.1, §18 №11) ─────────────────────


def test_without_removes_matching_span() -> None:
    """``without`` удаляет span, равный аргументу по ``(start, end, data)`` (§17.1)."""
    target = Span(_dt(9), _dt(10), "standup")
    schedule = Schedule([target, Span(_dt(14), _dt(15), "1:1")])
    result = schedule.without(target)
    assert [sp.data for sp in result] == ["1:1"]


def test_without_removes_all_equal_occurrences() -> None:
    """``Schedule([a, a]).without(a)`` → пусто: удаляются **все** равные (§17.1, §18 №11)."""
    a = Span(_dt(9), _dt(10), "x")
    assert len(Schedule([a, a]).without(a)) == 0


def test_without_removes_by_value_not_identity() -> None:
    """Удаляется вхождение, равное по значению, даже если это другой объект (§17.1)."""
    schedule = Schedule([Span(_dt(9), _dt(10), "x")])
    equal_but_distinct = Span(_dt(9), _dt(10), "x")
    assert len(schedule.without(equal_but_distinct)) == 0


def test_without_distinguishes_by_data() -> None:
    """Разные ``data`` при равных границах — разные span'ы: удаляется только совпавший (§17.1)."""
    schedule = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(9), _dt(10), "b")])
    result = schedule.without(Span(_dt(9), _dt(10), "a"))
    assert [sp.data for sp in result] == ["b"]


def test_without_absent_span_is_noop() -> None:
    """Удаление отсутствующего span'а возвращает равный по составу ``Schedule``."""
    schedule = Schedule([Span(_dt(9), _dt(10), "a")])
    result = schedule.without(Span(_dt(14), _dt(15), "absent"))
    assert len(result) == 1
    assert result[0].data == "a"


def test_without_does_not_mutate_original() -> None:
    """``without`` не меняет исходное расписание (иммутабельность, ADR-002)."""
    a = Span(_dt(9), _dt(10), "x")
    schedule = Schedule([a, a])
    schedule.without(a)
    assert len(schedule) == 2


def test_without_preserves_policy() -> None:
    """``without`` сохраняет политику исходного расписания (§7.2)."""
    schedule = Schedule([Span(_dt(9), _dt(10))], policy=ConflictPolicy.FORBID)
    assert schedule.without(Span(_dt(9), _dt(10))).policy is ConflictPolicy.FORBID


def test_without_works_the_same_under_forbid() -> None:
    """``without`` не зависит от политики: в ``FORBID`` удаляет все равные так же (§12.2)."""
    a = Span(_dt(9), _dt(10), "x")
    b = Span(_dt(10), _dt(11), "y")
    schedule = Schedule([a, b], policy=ConflictPolicy.FORBID)
    result = schedule.without(a)
    assert [sp.data for sp in result] == ["y"]


def test_without_handles_unhashable_data() -> None:
    """``without`` сравнивает span'ы без хеширования — работает и для ``dict``-``data`` (§17.2)."""
    payload = {"label": "Standup"}
    schedule = Schedule([Span(_dt(9), _dt(10), payload)])
    result = schedule.without(Span(_dt(9), _dt(10), {"label": "Standup"}))
    assert len(result) == 0


def test_without_awareness_mismatch_is_noop_not_error() -> None:
    """``without`` со span'ом иной awareness ничего не удаляет и **не** бросает (§17.6).

    ``without`` не входит в перечень §17.6 (проверка awareness — только у «добавляющих»
    трансформаций и запросов). Сравнение naive/aware ``datetime`` через ``==`` даёт
    ``False``, поэтому ничего не совпадает — расписание возвращается неизменным.
    """
    schedule = Schedule([Span(_aware(9), _aware(10), "x")])
    result = schedule.without(Span(_dt(9), _dt(10), "x"))
    assert len(result) == 1


# ── filter: запрос-подмножество по метаданным ─────────────────────────────────


def test_filter_selects_by_metadata() -> None:
    """``filter`` возвращает ``Schedule`` из span'ов, удовлетворяющих предикату (§7.4)."""
    schedule = Schedule(
        [
            Span(_dt(9), _dt(10), {"team": "backend"}),
            Span(_dt(9, 30), _dt(11), {"team": "frontend"}),
            Span(_dt(14), _dt(15), {"team": "backend"}),
        ]
    )
    backend = schedule.filter(lambda sp: sp.data["team"] == "backend")
    assert [sp.data["team"] for sp in backend] == ["backend", "backend"]
    assert len(backend) == 2


def test_filter_empty_result() -> None:
    """Предикат, никого не выбравший, даёт пустой ``Schedule``."""
    schedule = Schedule([Span(_dt(9), _dt(10), "a")])
    assert len(schedule.filter(lambda sp: sp.data == "absent")) == 0


def test_filter_all_result() -> None:
    """Предикат, выбравший всех, сохраняет полный состав."""
    schedule = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(11), _dt(12), "b")])
    assert len(schedule.filter(lambda sp: True)) == 2


def test_filter_preserves_policy() -> None:
    """``filter`` сохраняет политику исходного расписания (§7.2)."""
    schedule = Schedule(
        [Span(_dt(9), _dt(10), "a"), Span(_dt(14), _dt(15), "b")],
        policy=ConflictPolicy.FORBID,
    )
    assert schedule.filter(lambda sp: sp.data == "a").policy is ConflictPolicy.FORBID


def test_filter_does_not_mutate_original() -> None:
    """``filter`` не меняет исходное расписание (иммутабельность, ADR-002)."""
    schedule = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(14), _dt(15), "b")])
    schedule.filter(lambda sp: sp.data == "a")
    assert len(schedule) == 2


def test_filter_subset_of_forbid_stays_conflict_free() -> None:
    """Подмножество бесконфликтного ``FORBID``-расписания конструируется без ошибок (§12.2)."""
    schedule = Schedule(
        [Span(_dt(9), _dt(10), "a"), Span(_dt(10), _dt(11), "b"), Span(_dt(14), _dt(15), "c")],
        policy=ConflictPolicy.FORBID,
    )
    result = schedule.filter(lambda sp: sp.data in {"a", "c"})
    assert [sp.data for sp in result] == ["a", "c"]


# ── property-инварианты (§12.1) ───────────────────────────────────────────────

_SAFE_MIN = datetime(2000, 1, 1)
_SAFE_MAX = datetime(2100, 1, 1)


@st.composite
def _forbid_chain_and_candidate(draw: st.DrawFn) -> tuple[list[Span[int]], Span[int]]:
    """Непересекающаяся цепочка span'ов (валидна для ``FORBID``) + произвольный кандидат.

    Цепочка строится курсором слева направо с неотрицательными зазорами (заведомо
    бесконфликтна); кандидат — произвольный интервал той же naive-awareness.
    """
    cursor = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    spans: list[Span[int]] = []
    for index in range(draw(st.integers(min_value=0, max_value=8))):
        duration = draw(st.timedeltas(min_value=timedelta(minutes=1), max_value=timedelta(hours=6)))
        spans.append(Span(cursor, cursor + duration, index))
        gap = draw(st.timedeltas(min_value=timedelta(0), max_value=timedelta(hours=6)))
        cursor = cursor + duration + gap
    candidate_start = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    candidate_delta = draw(
        st.timedeltas(min_value=timedelta(minutes=1), max_value=timedelta(hours=6))
    )
    return spans, Span(candidate_start, candidate_start + candidate_delta, draw(st.integers()))


@given(_forbid_chain_and_candidate())
def test_can_add_iff_with_span_does_not_raise_property(
    chain_and_candidate: tuple[list[Span[int]], Span[int]],
) -> None:
    """В ``FORBID`` ``can_add(x)`` истинно ⟺ ``with_span(x)`` не бросает (инвариант §12.1, §7.2)."""
    spans, candidate = chain_and_candidate
    schedule = Schedule(spans, policy=ConflictPolicy.FORBID)
    if schedule.can_add(candidate):
        updated = schedule.with_span(candidate)
        assert len(updated) == len(spans) + 1
    else:
        with pytest.raises(ConflictError):
            schedule.with_span(candidate)


@given(_forbid_chain_and_candidate())
def test_with_span_never_mutates_original_property(
    chain_and_candidate: tuple[list[Span[int]], Span[int]],
) -> None:
    """Исходное ``FORBID``-расписание неизменно независимо от исхода ``with_span`` (§12.2)."""
    spans, candidate = chain_and_candidate
    schedule = Schedule(spans, policy=ConflictPolicy.FORBID)
    with contextlib.suppress(ConflictError):
        schedule.with_span(candidate)
    assert len(schedule) == len(spans)


@st.composite
def _naive_spans(draw: st.DrawFn) -> Span[int]:
    """Стратегия валидных naive-``Span[int]`` (строго положительная длительность)."""
    start = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    delta = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    return Span(start, start + delta, draw(st.integers()))


@given(spans=st.lists(_naive_spans(), max_size=8), threshold=st.integers())
def test_filter_partitions_schedule_property(spans: list[Span[int]], threshold: int) -> None:
    """``filter`` и его дополнение вместе покрывают весь состав без пересечения (§12.1)."""
    schedule = Schedule(spans)
    kept = schedule.filter(lambda sp: sp.data < threshold)
    dropped = schedule.filter(lambda sp: sp.data >= threshold)
    assert len(kept) + len(dropped) == len(schedule)


@given(spans=st.lists(_naive_spans(), min_size=1, max_size=8), pick=st.integers(min_value=0))
def test_without_removes_all_equal_property(spans: list[Span[int]], pick: int) -> None:
    """После ``without(x)`` в расписании не остаётся ни одного span'а, равного ``x`` (§17.1)."""
    schedule = Schedule(spans)
    target = spans[pick % len(spans)]
    result = schedule.without(target)
    assert all(sp != target for sp in result)
    expected_removed = sum(1 for sp in spans if sp == target)
    assert len(result) == len(spans) - expected_removed
