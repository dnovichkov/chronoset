"""Тесты политики конфликтов ``Schedule``: ``ConflictPolicy``, FORBID, ``can_add`` (Э3 Task 12).

Спецификация: docs/spec/chronoset-v1.md §7.2, §6 (ADR-009), §4, §11, §12.1, §12.2.

``Schedule`` создаётся с политикой :class:`ConflictPolicy`: ``ALLOW`` (по умолчанию) —
пересечения разрешены (мультимножество, ADR-004); ``FORBID`` — бесконфликтное расписание,
где пересечения невозможны по построению. В режиме ``FORBID`` инвариант «нет пересечений»
проверяется при конструировании (пересечения во входе → :class:`ConflictError`), а предикат
``can_add`` отвечает, поместится ли слот без пересечения (в ``ALLOW`` — всегда ``True``).
Смежные ``[09,10)``/``[10,11)`` не пересекаются (полуоткрытость, ADR-001), поэтому в
``FORBID`` допустимы. Здесь проверяются только политика, конструирование и ``can_add``;
``with_span``/``with_spans``/``without`` — Task 13.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

import chronoset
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


# ── ConflictPolicy: значения enum и публичный фасад ───────────────────────────


def test_conflict_policy_has_allow_and_forbid() -> None:
    """``ConflictPolicy`` — enum со строковыми значениями ``allow``/``forbid`` (§7.2)."""
    assert ConflictPolicy.ALLOW.value == "allow"
    assert ConflictPolicy.FORBID.value == "forbid"


def test_conflict_policy_exported_from_public_facade() -> None:
    """``ConflictPolicy`` доступен через фасад ``chronoset`` и объявлен в ``__all__`` (§5)."""
    assert hasattr(chronoset, "ConflictPolicy")
    assert "ConflictPolicy" in chronoset.__all__


# ── свойство policy: по умолчанию ALLOW, фиксируется при создании ──────────────


def test_default_policy_is_allow() -> None:
    """Политика по умолчанию — ``ALLOW`` (пересечения разрешены, §4, §7.2)."""
    assert Schedule().policy is ConflictPolicy.ALLOW
    assert Schedule([Span(_dt(9), _dt(10))]).policy is ConflictPolicy.ALLOW


def test_policy_is_stored_and_readable() -> None:
    """Заданная политика читается через свойство ``policy`` (ADR-009)."""
    schedule = Schedule([Span(_dt(9), _dt(10))], policy=ConflictPolicy.FORBID)
    assert schedule.policy is ConflictPolicy.FORBID


# ── ALLOW: пересечения во входе разрешены (мультимножество, ADR-004) ───────────


def test_allow_permits_overlapping_input() -> None:
    """В ``ALLOW`` пересекающиеся span'ы во входе сохраняются, ошибки нет (мультимножество)."""
    schedule = Schedule(
        [Span(_dt(9), _dt(11), "a"), Span(_dt(10), _dt(12), "b")],
        policy=ConflictPolicy.ALLOW,
    )
    assert len(schedule) == 2


def test_allow_permits_duplicate_input() -> None:
    """В ``ALLOW`` полные дубли сохраняются с кратностью (мультимножество, ADR-004)."""
    a = Span(_dt(9), _dt(10), "x")
    assert len(Schedule([a, a])) == 2


# ── FORBID: конструирование из пересекающихся данных → ConflictError (§12.2) ───


def test_forbid_rejects_overlapping_construction() -> None:
    """Конструирование ``FORBID`` из пересекающихся span'ов → ``ConflictError`` (§11, §12.2)."""
    with pytest.raises(ConflictError):
        Schedule(
            [Span(_dt(9), _dt(11), "a"), Span(_dt(10), _dt(12), "b")],
            policy=ConflictPolicy.FORBID,
        )


def test_forbid_conflict_error_reports_incoming_and_existing() -> None:
    """``ConflictError`` несёт ``incoming`` (позже по сортировке) и ``existing`` (§11, ADR-009).

    Вход сортируется по ``(start, end)``: ``[09,11)`` идёт раньше ``[10,12)``, поэтому
    отклоняется как ``incoming`` именно ``[10,12)``, а ``existing`` — ``[09,11)``.
    Порядок входа на это не влияет (проверяется обоими порядками).
    """
    a = Span(_dt(9), _dt(11), "a")
    b = Span(_dt(10), _dt(12), "b")
    for order in ([a, b], [b, a]):
        with pytest.raises(ConflictError) as exc_info:
            Schedule(order, policy=ConflictPolicy.FORBID)
        assert exc_info.value.incoming == b
        assert exc_info.value.existing == a


def test_forbid_rejects_nested_construction() -> None:
    """Полностью вложенный интервал пересекается с объемлющим → ``ConflictError`` (§12.2)."""
    with pytest.raises(ConflictError):
        Schedule(
            [Span(_dt(9), _dt(18), "outer"), Span(_dt(10), _dt(11), "inner")],
            policy=ConflictPolicy.FORBID,
        )


def test_forbid_rejects_identical_bounds_construction() -> None:
    """Совпадающие ``(start, end)`` (даже с разными ``data``) пересекаются → ``ConflictError``."""
    with pytest.raises(ConflictError):
        Schedule(
            [Span(_dt(9), _dt(10), "first"), Span(_dt(9), _dt(10), "second")],
            policy=ConflictPolicy.FORBID,
        )


def test_forbid_rejects_duplicate_construction() -> None:
    """Полные дубли ``[a, a]`` пересекаются сами с собой → ``ConflictError`` в ``FORBID``."""
    a = Span(_dt(9), _dt(10), "x")
    with pytest.raises(ConflictError):
        Schedule([a, a], policy=ConflictPolicy.FORBID)


# ── FORBID: смежные/непересекающиеся/пустые — конструирование проходит (§12.2) ─


def test_forbid_allows_adjacent_construction() -> None:
    """Смежные ``[09,10)``/``[10,11)`` не пересекаются → ``FORBID`` их принимает (ADR-001)."""
    schedule = Schedule(
        [Span(_dt(9), _dt(10), "a"), Span(_dt(10), _dt(11), "b")],
        policy=ConflictPolicy.FORBID,
    )
    assert len(schedule) == 2


def test_forbid_allows_disjoint_construction() -> None:
    """Непересекающиеся с зазором интервалы → ``FORBID`` их принимает."""
    schedule = Schedule(
        [Span(_dt(9), _dt(10), "a"), Span(_dt(14), _dt(15), "b")],
        policy=ConflictPolicy.FORBID,
    )
    assert len(schedule) == 2


def test_forbid_empty_schedule_is_allowed() -> None:
    """Пустой ``FORBID``-``Schedule`` конструируется (нет пар — нет конфликтов)."""
    empty: Schedule[None] = Schedule(policy=ConflictPolicy.FORBID)
    assert len(empty) == 0
    assert empty.policy is ConflictPolicy.FORBID


def test_forbid_single_span_is_allowed() -> None:
    """Один span не конфликтует сам с собой → ``FORBID`` его принимает."""
    assert len(Schedule([Span(_dt(9), _dt(10))], policy=ConflictPolicy.FORBID)) == 1


def test_forbid_allows_many_disjoint_spans() -> None:
    """Цепочка непересекающихся span'ов принимается целиком (проверка полного прохода)."""
    spans = [Span(_dt(h), _dt(h + 1), h) for h in range(9, 18)]
    assert len(Schedule(spans, policy=ConflictPolicy.FORBID)) == 9


# ── can_add: ALLOW — всегда True ──────────────────────────────────────────────


def test_allow_can_add_true_for_disjoint() -> None:
    """В ``ALLOW`` ``can_add`` непересекающегося слота — ``True``."""
    schedule = Schedule([Span(_dt(9), _dt(10))])
    assert schedule.can_add(Span(_dt(14), _dt(15))) is True


def test_allow_can_add_true_even_when_overlapping() -> None:
    """В ``ALLOW`` ``can_add`` истинно **всегда** — даже для пересекающегося слота (§7.2)."""
    schedule = Schedule([Span(_dt(9), _dt(11))])
    assert schedule.can_add(Span(_dt(10), _dt(12))) is True


def test_allow_can_add_true_on_empty() -> None:
    """В ``ALLOW`` пустое расписание принимает любой слот."""
    assert Schedule().can_add(Span(_dt(9), _dt(10))) is True


# ── can_add: FORBID — True ⟺ слот поместится без пересечения ───────────────────


def test_forbid_can_add_true_for_disjoint() -> None:
    """В ``FORBID`` непересекающийся слот помещается → ``can_add`` истинно."""
    room = Schedule([Span(_dt(9), _dt(10), "standup")], policy=ConflictPolicy.FORBID)
    assert room.can_add(Span(_dt(14), _dt(15))) is True


def test_forbid_can_add_true_for_adjacent() -> None:
    """В ``FORBID`` смежный слот ``[10,11)`` к ``[09,10)`` не пересекается → ``True`` (ADR-001)."""
    room = Schedule([Span(_dt(9), _dt(10), "standup")], policy=ConflictPolicy.FORBID)
    assert room.can_add(Span(_dt(10), _dt(11), "sync")) is True


def test_forbid_can_add_false_for_overlapping() -> None:
    """В ``FORBID`` пересекающийся слот отклоняется предикатом → ``can_add`` ложно (§7.4)."""
    room = Schedule([Span(_dt(9), _dt(10), "standup")], policy=ConflictPolicy.FORBID)
    assert room.can_add(Span(_dt(9, 30), _dt(10, 30), "review")) is False


def test_forbid_can_add_false_for_containing_slot() -> None:
    """В ``FORBID`` слот, объемлющий существующий, пересекается → ``can_add`` ложно."""
    room = Schedule([Span(_dt(10), _dt(11), "inner")], policy=ConflictPolicy.FORBID)
    assert room.can_add(Span(_dt(9), _dt(18), "outer")) is False


def test_forbid_can_add_true_on_empty() -> None:
    """В ``FORBID`` пустое расписание принимает любой слот — пересекаться не с чем."""
    empty: Schedule[None] = Schedule(policy=ConflictPolicy.FORBID)
    assert empty.can_add(Span(_dt(9), _dt(10))) is True


def test_forbid_can_add_does_not_mutate_schedule() -> None:
    """``can_add`` — чистый предикат: расписание не меняется (иммутабельность, ADR-002)."""
    room = Schedule([Span(_dt(9), _dt(10), "standup")], policy=ConflictPolicy.FORBID)
    room.can_add(Span(_dt(14), _dt(15)))
    assert len(room) == 1
    assert room[0].data == "standup"


# ── awareness аргумента can_add в FORBID (§17.6) ──────────────────────────────


def test_forbid_can_add_awareness_mismatch_raises() -> None:
    """В ``FORBID`` naive-слот к aware-расписанию → ``TimezoneMismatchError`` (§17.6)."""
    room = Schedule([Span(_aware(9), _aware(10))], policy=ConflictPolicy.FORBID)
    with pytest.raises(TimezoneMismatchError):
        room.can_add(Span(_dt(9, 30), _dt(10, 30)))


def test_forbid_can_add_matching_awareness_ok() -> None:
    """В ``FORBID`` aware-слот к aware-расписанию сверяется корректно (§17.6)."""
    room = Schedule([Span(_aware(9), _aware(10))], policy=ConflictPolicy.FORBID)
    assert room.can_add(Span(_aware(14), _aware(15))) is True


# ── awareness аргумента can_add в ALLOW (§17.6) — сверяется в обоих режимах ────


def test_allow_can_add_awareness_mismatch_raises() -> None:
    """В ``ALLOW`` naive-слот к aware-расписанию тоже → ``TimezoneMismatchError`` (§17.6).

    Регрессия: раньше ``ALLOW`` возвращал ``True`` без сверки awareness, из-за чего
    ``can_add`` лгал относительно ``with_span`` (который всё равно бросал). Теперь сверка
    идёт в обоих режимах.
    """
    schedule = Schedule([Span(_aware(9), _aware(10))])  # ALLOW по умолчанию, aware
    with pytest.raises(TimezoneMismatchError):
        schedule.can_add(Span(_dt(14), _dt(15)))


def test_allow_can_add_is_honest_predicate_for_with_span_on_awareness() -> None:
    """В ``ALLOW`` ``can_add(x)`` истинно ⟺ ``with_span(x)`` не бросает — и для awareness.

    Для awareness-несовместимого ``x`` **оба** бросают ``TimezoneMismatchError`` (предикат
    не возвращает ``True`` там, где ``with_span`` упал бы), §12.1 в духе честного предиката.
    """
    schedule = Schedule([Span(_aware(9), _aware(10))])
    naive = Span(_dt(14), _dt(15))
    with pytest.raises(TimezoneMismatchError):
        schedule.can_add(naive)
    with pytest.raises(TimezoneMismatchError):
        schedule.with_span(naive)


def test_allow_can_add_empty_accepts_any_awareness() -> None:
    """У пустого ``ALLOW``-расписания режим не зафиксирован — awareness не сверяется (§17.6)."""
    empty: Schedule[None] = Schedule()
    assert empty.can_add(Span(_aware(9), _aware(10))) is True
    assert empty.can_add(Span(_dt(9), _dt(10))) is True


# ── property-инварианты (§12.1): конструирование FORBID и предикат can_add ─────

_SAFE_MIN = datetime(2000, 1, 1)
_SAFE_MAX = datetime(2100, 1, 1)


@st.composite
def _naive_spans(draw: st.DrawFn) -> Span[int]:
    """Стратегия валидных naive-``Span[int]`` (строго положительная длительность)."""
    start = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    delta = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    return Span(start, start + delta, draw(st.integers()))


def _has_overlap(spans: list[Span[int]]) -> bool:
    """Есть ли среди ``spans`` хотя бы одна пересекающаяся пара (эталон O(n²))."""
    return any(a.overlaps(b) for i, a in enumerate(spans) for b in spans[i + 1 :])


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_forbid_construction_matches_pairwise_overlap_property(spans: list[Span[int]]) -> None:
    """``FORBID`` бросает ⟺ во входе есть пересекающаяся пара (эталон — полный перебор, §12.1)."""
    if _has_overlap(spans):
        with pytest.raises(ConflictError):
            Schedule(spans, policy=ConflictPolicy.FORBID)
    else:
        schedule = Schedule(spans, policy=ConflictPolicy.FORBID)
        assert len(schedule) == len(spans)


@st.composite
def _forbid_schedule_and_candidate(
    draw: st.DrawFn,
) -> tuple[list[Span[int]], Span[int]]:
    """Непересекающаяся цепочка span'ов (валидна для ``FORBID``) + произвольный кандидат.

    Цепочка строится курсором слева направо с неотрицательными зазорами, поэтому
    конструирование ``FORBID`` заведомо проходит; кандидат — произвольный интервал.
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


@given(_forbid_schedule_and_candidate())
def test_forbid_can_add_iff_no_overlap_property(
    schedule_and_candidate: tuple[list[Span[int]], Span[int]],
) -> None:
    """В ``FORBID`` ``can_add(x)`` истинно ⟺ ``x`` не пересекает ни один span (§12.1)."""
    spans, candidate = schedule_and_candidate
    schedule = Schedule(spans, policy=ConflictPolicy.FORBID)
    expected = not any(candidate.overlaps(existing) for existing in spans)
    assert schedule.can_add(candidate) is expected
