"""Тесты ``Schedule.conflicts`` / ``is_conflict_free`` (Э4 Task 15, sweep-line).

Спецификация: docs/spec/chronoset-v1.md §7.2, §6 (ADR-007), §17.5, §17.7, §12.1, §12.4.4.

``conflicts()`` перечисляет все пары **положительно пересекающихся** вхождений
(полуоткрытость ADR-001: смежные ``[09,10)``/``[10,11)`` **не** конфликтуют). Порядок
внутри пары — раньше по ``(start, end)``, затем второй (§17.7); список пар детерминирован
(по ``earlier``, затем ``later``). Симметрия (§12.4.4, §12.1): пара ``{a, b}`` присутствует
ровно один раз (с точностью до порядка) ⟺ ``a.overlaps(b)`` для **различных** вхождений;
вхождение не конфликтует само с собой, но два разных равных вхождения (мультимножество,
ADR-004) — конфликтуют. ``is_conflict_free()`` истинно ⟺ пересечений нет; для ``FORBID``
всегда истинно по построению (ADR-009), но проверяется напрямую и от политики не зависит.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from chronoset import ConflictError, ConflictPolicy, Schedule, Span


def _dt(hour: int, minute: int = 0) -> datetime:
    """Naive-``datetime`` того же дня — краткая запись границ ``[H, H)``."""
    return datetime(2026, 7, 3, hour, minute)


# ── conflicts: базовые случаи и края (§12.2, §17.7) ─────────────────────────────


def test_empty_schedule_has_no_conflicts() -> None:
    """Пустое расписание → ``conflicts()`` пуст (край, §12.2)."""
    assert Schedule().conflicts() == []


def test_single_span_has_no_conflicts() -> None:
    """Один интервал не конфликтует сам с собой → ``[]`` (§12.1, §12.2)."""
    assert Schedule([Span(_dt(9), _dt(10), "solo")]).conflicts() == []


def test_adjacent_spans_do_not_conflict() -> None:
    """Смежные ``[09,10)``/``[10,11)`` не пересекаются (полуоткрытость, ADR-001, §12.2)."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(10), _dt(11), "b")])
    assert s.conflicts() == []


def test_disjoint_spans_do_not_conflict() -> None:
    """Разнесённые во времени интервалы не конфликтуют."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(14), _dt(15), "b")])
    assert s.conflicts() == []


def test_overlapping_spans_conflict_once() -> None:
    """Положительно пересекающиеся span'ы дают ровно одну пару (§12.4.4)."""
    a = Span(_dt(9), _dt(10), "standup")
    b = Span(_dt(9, 30), _dt(11), "review")
    assert Schedule([a, b]).conflicts() == [(a, b)]


def test_nested_spans_conflict() -> None:
    """Полностью вложенный интервал конфликтует с объемлющим (§12.2)."""
    outer = Span(_dt(9), _dt(12), "outer")
    inner = Span(_dt(10), _dt(11), "inner")
    # Хранение сортирует по (start, end): outer (9,12) раньше inner (10,11).
    s = Schedule([inner, outer])  # порядок добавления обратный — не влияет
    assert s.conflicts() == [(outer, inner)]


def test_coinciding_spans_conflict() -> None:
    """Полностью совпадающие по границам span'ы (разные ``data``) конфликтуют (§12.2)."""
    a = Span(_dt(9), _dt(10), "a")
    b = Span(_dt(9), _dt(10), "b")
    s = Schedule([a, b])
    # Ничья по (start, end) → порядок хранения = порядок добавления (§17.4).
    assert s.conflicts() == [(s[0], s[1])]


def test_identical_occurrences_conflict() -> None:
    """Два **разных** равных вхождения (мультимножество) конфликтуют (ADR-004, §12.1)."""
    a = Span(_dt(9), _dt(10), "x")
    assert Schedule([a, a]).conflicts() == [(a, a)]


def test_pair_ordered_earlier_by_start_end_first() -> None:
    """Внутри пары первый — раньше по ``(start, end)``, даже при обратном добавлении (§17.7)."""
    earlier = Span(_dt(9), _dt(10), "standup")
    later = Span(_dt(9, 30), _dt(11), "review")
    # Добавляем в обратном порядке: сортировка хранилища всё равно ставит earlier первым.
    pair = Schedule([later, earlier]).conflicts()[0]
    assert pair == (earlier, later)


def test_conflicts_deterministic_pair_order() -> None:
    """Список пар детерминирован: по ``earlier``, затем по ``later`` (§17.4, §7.4)."""
    a = Span(_dt(9), _dt(12), "a")  # объемлет b и c
    b = Span(_dt(9, 30), _dt(10, 30), "b")  # пересекает c
    c = Span(_dt(10), _dt(11), "c")
    s = Schedule([a, b, c])
    assert s.conflicts() == [(a, b), (a, c), (b, c)]


def test_conflicts_matches_acceptance_meeting_room() -> None:
    """Конфликт из acceptance-примера §7.4: Standup × Design review, ровно одна пара."""

    def dt(hour: int, minute: int = 0) -> datetime:
        return datetime(2026, 6, 8, hour, minute)

    s: Schedule[dict[str, str]] = Schedule(
        [
            Span(dt(9), dt(10), {"label": "Standup", "team": "backend"}),
            Span(dt(9, 30), dt(11), {"label": "Design review", "team": "frontend"}),
            Span(dt(14), dt(15), {"label": "1:1", "team": "backend"}),
        ]
    )
    result = s.conflicts()
    assert len(result) == 1
    earlier, later = result[0]
    assert earlier.data["label"] == "Standup"
    assert later.data["label"] == "Design review"


def test_conflicts_returns_all_pairs_when_all_overlap() -> None:
    """Три взаимно пересекающихся span'а дают все три пары (полный граф)."""
    a = Span(_dt(9), _dt(12), "a")
    b = Span(_dt(9), _dt(12), "b")
    c = Span(_dt(9), _dt(12), "c")
    s = Schedule([a, b, c])
    assert s.conflicts() == [(a, b), (a, c), (b, c)]


# ── is_conflict_free: край и согласованность с conflicts (§7.2, §12.1) ──────────


def test_is_conflict_free_empty_is_true() -> None:
    """Пустое расписание бесконфликтно."""
    assert Schedule().is_conflict_free() is True


def test_is_conflict_free_single_is_true() -> None:
    """Один интервал бесконфликтен."""
    assert Schedule([Span(_dt(9), _dt(10))]).is_conflict_free() is True


def test_is_conflict_free_adjacent_is_true() -> None:
    """Смежные интервалы бесконфликтны (полуоткрытость, ADR-001)."""
    s = Schedule([Span(_dt(9), _dt(10)), Span(_dt(10), _dt(11))])
    assert s.is_conflict_free() is True


def test_is_conflict_free_overlap_is_false() -> None:
    """Пересечение делает расписание конфликтным."""
    s = Schedule([Span(_dt(9), _dt(11)), Span(_dt(10), _dt(12))])
    assert s.is_conflict_free() is False


def test_is_conflict_free_detects_conflict_with_earlier_wide_span() -> None:
    """Проверка идёт с максимальным концом префикса: широкий ранний span ловит поздний."""
    # (9,18) объемлет всё; (10,11) с ним пересекается, хотя (9,10) между ними — нет.
    s = Schedule([Span(_dt(9), _dt(18)), Span(_dt(10), _dt(11))])
    assert s.is_conflict_free() is False


def test_is_conflict_free_forbid_schedule_is_true() -> None:
    """``FORBID``-расписание всегда бесконфликтно по построению (ADR-009, §12.1)."""
    s = Schedule(
        [Span(_dt(9), _dt(10)), Span(_dt(10), _dt(11))],
        policy=ConflictPolicy.FORBID,
    )
    assert s.is_conflict_free() is True


# ── property-инварианты (§12.1, §12.4.4) ────────────────────────────────────────

_SAFE_MIN = datetime(2000, 1, 1)
_SAFE_MAX = datetime(2100, 1, 1)


@st.composite
def _naive_spans(draw: st.DrawFn) -> Span[int]:
    """Стратегия валидных naive-``Span[int]`` (строго положительная длительность)."""
    start = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    delta = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    return Span(start, start + delta, draw(st.integers()))


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_conflicts_symmetry_property(spans: list[Span[int]]) -> None:
    """Симметрия конфликтов (§12.4.4, §12.1): пара присутствует ровно ⟺ ``overlaps``.

    Эталон — наивный двойной перебор по **отсортированному** хранилищу с фильтром
    ``overlaps``: он даёт ровно множество пар различных вхождений, пересекающихся
    положительно, в том же порядке ``(earlier, later)``, что и sweep-line. Совпадение
    списков подтверждает и полноту (ни одна пересекающаяся пара не потеряна), и
    отсутствие лишних (никакая непересекающаяся пара не добавлена), и порядок §17.7.
    """
    schedule = Schedule(spans)
    sorted_spans = list(schedule)
    expected = [
        (sorted_spans[i], sorted_spans[j])
        for i in range(len(sorted_spans))
        for j in range(i + 1, len(sorted_spans))
        if sorted_spans[i].overlaps(sorted_spans[j])
    ]
    result = schedule.conflicts()
    assert result == expected
    # Каждая пара — положительное пересечение, упорядочена по (start, end) (§17.7).
    for earlier, later in result:
        assert earlier.overlaps(later)
        assert (earlier.start, earlier.end) <= (later.start, later.end)


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_no_span_conflicts_with_itself_property(spans: list[Span[int]]) -> None:
    """Вхождение не конфликтует само с собой (§12.1): в паре — всегда разные объекты."""
    for earlier, later in Schedule(spans).conflicts():
        assert earlier is not later


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_is_conflict_free_iff_no_conflicts_property(spans: list[Span[int]]) -> None:
    """``is_conflict_free()`` ⟺ ``conflicts()`` пуст (§12.1) — две операции согласованы."""
    schedule = Schedule(spans)
    assert schedule.is_conflict_free() == (schedule.conflicts() == [])


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_forbid_schedule_is_conflict_free_property(spans: list[Span[int]]) -> None:
    """Инвариант FORBID (§12.1): построенное ``FORBID``-расписание всегда бесконфликтно.

    Пересекающийся вход ``FORBID`` отвергает :class:`ConflictError` уже при конструировании
    (ADR-009) — тогда проверять нечего; иначе получившееся расписание обязано быть
    бесконфликтным.
    """
    try:
        schedule = Schedule(spans, policy=ConflictPolicy.FORBID)
    except ConflictError:
        return
    assert schedule.is_conflict_free() is True
