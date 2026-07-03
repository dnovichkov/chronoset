"""Тесты ``Schedule.busy`` — слияние занятости (Э4 Task 16, sweep-line).

Спецификация: docs/spec/chronoset-v1.md §7.2, §18 №10, §17.7, §12.1.

``busy()`` схлопывает расписание-мультимножество в непересекающиеся блоки занятости.
Сливаются пересекающиеся **и смежные** (contiguous) интервалы: ``[09,10)`` и ``[10,11)``
дают единый блок ``[09,11)`` (§17.7, Q3) — в отличие от :meth:`Schedule.conflicts`, где
смежность пересечением не считается (полуоткрытость, ADR-001). Метаданные (§18 №10): без
reducer'а отброшены у **всех** блоков (``Schedule[None]``); с reducer'ом слитые
комбинируются свёрткой, одиночные сохраняют своё (``Schedule[T]``). ``policy`` результата
наследуется от исходного. Инварианты (§12.1): идемпотентность ``busy(busy(s)) == busy(s)``
и бесконфликтность ``busy(s).is_conflict_free() is True`` — блоки разделены зазорами.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from itertools import pairwise

from hypothesis import given
from hypothesis import strategies as st

from chronoset import ConflictPolicy, Schedule, Span


def _dt(hour: int, minute: int = 0) -> datetime:
    """Naive-``datetime`` того же дня — краткая запись границ ``[H, H)``."""
    return datetime(2026, 7, 3, hour, minute)


def _concat(left: str, right: str) -> str:
    """Reducer-пример: склейка меток слитых блоков (демонстрирует свёртку ``data``)."""
    return f"{left}+{right}"


# ── семантика слияния: пересечение, смежность, зазоры (§17.7) ────────────────────


def test_busy_merges_overlapping_into_single_block() -> None:
    """Положительно пересекающиеся интервалы → один блок занятости (§7.2)."""
    s = Schedule([Span(_dt(9), _dt(10), "standup"), Span(_dt(9, 30), _dt(11), "review")])
    blocks = list(s.busy())
    assert [(b.start, b.end) for b in blocks] == [(_dt(9), _dt(11))]


def test_busy_merges_adjacent_into_single_block() -> None:
    """Смежные ``[09,10)``/``[10,11)`` сливаются в единый блок ``[09,11)`` (§17.7, Q3).

    Ключевое отличие ``busy`` от ``conflicts``: смежность пересечением **не** считается
    (полуоткрытость, ADR-001), но ``busy`` намеренно склеивает контигуальные блоки.
    """
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(10), _dt(11), "b")])
    blocks = list(s.busy())
    assert [(b.start, b.end) for b in blocks] == [(_dt(9), _dt(11))]


def test_busy_keeps_disjoint_blocks_separate() -> None:
    """Разнесённые интервалы (с зазором) остаются отдельными блоками."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(14), _dt(15), "b")])
    blocks = list(s.busy())
    assert [(b.start, b.end) for b in blocks] == [(_dt(9), _dt(10)), (_dt(14), _dt(15))]


def test_busy_merges_nested_span_using_max_end() -> None:
    """Вложенный узкий интервал продолжает широкий блок, конец берётся максимальный."""
    # (9,12) объемлет (10,11): условие вливания сверяется с максимумом концов, не концом
    # предыдущего члена — иначе (10,11) ошибочно открыл бы новый блок.
    s = Schedule([Span(_dt(9), _dt(12), "outer"), Span(_dt(10), _dt(11), "inner")])
    blocks = list(s.busy())
    assert [(b.start, b.end) for b in blocks] == [(_dt(9), _dt(12))]


def test_busy_merges_chain_transitively() -> None:
    """Цепочка перекрытий сливается целиком, хотя крайние члены не пересекаются напрямую."""
    # (9,10) и (10:30,12) не пересекаются, но (9:30,11) связывает их в один блок (9,12).
    s = Schedule(
        [
            Span(_dt(9), _dt(10), "a"),
            Span(_dt(9, 30), _dt(11), "b"),
            Span(_dt(10, 30), _dt(12), "c"),
        ]
    )
    blocks = list(s.busy())
    assert [(b.start, b.end) for b in blocks] == [(_dt(9), _dt(12))]


def test_busy_empty_schedule_is_empty() -> None:
    """Пустое расписание → пустая занятость (край)."""
    assert list(Schedule().busy()) == []


def test_busy_single_span_preserves_boundaries() -> None:
    """Одиночный интервал сохраняет границы; без reducer'а ``data`` отброшены."""
    blocks = list(Schedule([Span(_dt(9), _dt(10), "solo")]).busy())
    assert len(blocks) == 1
    assert (blocks[0].start, blocks[0].end, blocks[0].data) == (_dt(9), _dt(10), None)


# ── метаданные: reducer / его отсутствие (§18 №10) ──────────────────────────────


def test_busy_without_reducer_drops_all_data() -> None:
    """Без reducer'а ``data`` отброшены у **всех** блоков — и слитых, и одиночных (§18 №10)."""
    s = Schedule(
        [
            Span(_dt(9), _dt(10), "a"),  # сольётся с review
            Span(_dt(9, 30), _dt(11), "b"),
            Span(_dt(14), _dt(15), "c"),  # одиночный
        ]
    )
    blocks = list(s.busy())
    assert [b.data for b in blocks] == [None, None]


def test_busy_with_reducer_combines_merged_data() -> None:
    """С reducer'ом слитые блоки комбинируют ``data`` свёрткой (§18 №10)."""
    s = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(9, 30), _dt(11), "b")])
    blocks = list(s.busy(_concat))
    assert [(b.start, b.end, b.data) for b in blocks] == [(_dt(9), _dt(11), "a+b")]


def test_busy_with_reducer_singleton_keeps_own_data() -> None:
    """Одиночный блок сохраняет своё ``data`` — reducer к нему не применяется (§18 №10)."""
    s = Schedule(
        [
            Span(_dt(9), _dt(10), "a"),  # сливается с b → "a+b"
            Span(_dt(9, 30), _dt(11), "b"),
            Span(_dt(14), _dt(15), "c"),  # одиночный → "c" без изменений
        ]
    )
    blocks = list(s.busy(_concat))
    assert [b.data for b in blocks] == ["a+b", "c"]


def test_busy_with_reducer_folds_multiple_left_to_right() -> None:
    """Три слитых члена сворачиваются слева направо: ``reduce`` даёт ``a+b+c``."""
    s = Schedule(
        [
            Span(_dt(9), _dt(10), "a"),
            Span(_dt(9, 30), _dt(11), "b"),
            Span(_dt(10, 30), _dt(12), "c"),
        ]
    )
    assert [b.data for b in Schedule.busy(s, _concat)] == ["a+b+c"]


# ── наследование policy и бесконфликтность результата (§18 №10, §12.1) ───────────


def test_busy_inherits_allow_policy() -> None:
    """``policy`` результата наследуется: ``ALLOW`` → ``ALLOW`` (§18 №10)."""
    s = Schedule([Span(_dt(9), _dt(10)), Span(_dt(9, 30), _dt(11))])
    assert s.busy().policy is ConflictPolicy.ALLOW


def test_busy_inherits_forbid_policy() -> None:
    """``policy`` результата наследуется: ``FORBID`` → ``FORBID``; пересборка не бросает.

    Блоки занятости не пересекаются по построению, поэтому инвариант ``FORBID`` (ADR-009)
    при наследовании политики не нарушается — конструктор результата не бросит ``ConflictError``.
    """
    # Исходное FORBID-расписание должно быть бесконфликтным — берём смежные интервалы.
    s = Schedule(
        [Span(_dt(9), _dt(10)), Span(_dt(10), _dt(11))],
        policy=ConflictPolicy.FORBID,
    )
    result = s.busy()
    assert result.policy is ConflictPolicy.FORBID
    assert [(b.start, b.end) for b in result] == [(_dt(9), _dt(11))]  # смежные слиты


def test_busy_result_is_conflict_free() -> None:
    """Результат ``busy`` бесконфликтен даже для сильно пересекающегося входа (§12.1)."""
    s = Schedule(
        [
            Span(_dt(9), _dt(12), "a"),
            Span(_dt(10), _dt(11), "b"),
            Span(_dt(10, 30), _dt(13), "c"),
        ]
    )
    assert s.busy().is_conflict_free() is True


def test_busy_does_not_mutate_source() -> None:
    """Исходное расписание не изменяется (иммутабельность, ADR-002)."""
    original = Schedule([Span(_dt(9), _dt(10), "a"), Span(_dt(9, 30), _dt(11), "b")])
    original.busy()
    assert len(original) == 2
    assert [sp.data for sp in original] == ["a", "b"]


def test_busy_acceptance_meeting_room() -> None:
    """Занятость переговорки из §7.4: блоки ``[09–11)`` и ``[14–15)``, ``data`` отброшены."""

    def dt(hour: int, minute: int = 0) -> datetime:
        return datetime(2026, 6, 8, hour, minute)

    s: Schedule[dict[str, str]] = Schedule(
        [
            Span(dt(9), dt(10), {"label": "Standup"}),
            Span(dt(9, 30), dt(11), {"label": "Design review"}),
            Span(dt(14), dt(15), {"label": "1:1"}),
        ]
    )
    blocks = list(s.busy())
    assert [(b.start, b.end, b.data) for b in blocks] == [
        (dt(9), dt(11), None),
        (dt(14), dt(15), None),
    ]


def test_busy_preserves_awareness_of_aware_spans() -> None:
    """Aware-вход даёт aware-блоки: слитые границы — реальные ``datetime`` входа (§10, §17.6)."""
    utc = timezone.utc
    s = Schedule(
        [
            Span(datetime(2026, 7, 3, 9, tzinfo=utc), datetime(2026, 7, 3, 10, tzinfo=utc), "a"),
            Span(datetime(2026, 7, 3, 10, tzinfo=utc), datetime(2026, 7, 3, 11, tzinfo=utc), "b"),
        ]
    )
    blocks = list(s.busy())
    assert len(blocks) == 1
    assert blocks[0].start == datetime(2026, 7, 3, 9, tzinfo=utc)
    assert blocks[0].end == datetime(2026, 7, 3, 11, tzinfo=utc)


# ── property-инварианты (§12.1) ─────────────────────────────────────────────────

_SAFE_MIN = datetime(2000, 1, 1)
_SAFE_MAX = datetime(2100, 1, 1)


@st.composite
def _naive_spans(draw: st.DrawFn) -> Span[int]:
    """Стратегия валидных naive-``Span[int]`` (строго положительная длительность)."""
    start = draw(st.datetimes(min_value=_SAFE_MIN, max_value=_SAFE_MAX))
    delta = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    return Span(start, start + delta, draw(st.integers()))


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_busy_is_idempotent_property(spans: list[Span[int]]) -> None:
    """Идемпотентность занятости (§12.1): ``busy(busy(s)) == busy(s)``.

    Блоки ``busy(s)`` разделены строго положительными зазорами, поэтому повторный проход
    сливать нечего — второе применение даёт то же (оба — ``Schedule[None]``).
    """
    once = Schedule(spans).busy()
    assert once.busy() == once


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_busy_result_is_conflict_free_property(spans: list[Span[int]]) -> None:
    """Занятость непротиворечива (§12.1): ``busy(s).is_conflict_free() is True``."""
    assert Schedule(spans).busy().is_conflict_free() is True


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_busy_blocks_have_positive_gaps_property(spans: list[Span[int]]) -> None:
    """Соседние блоки занятости разделены зазором (``next.start > prev.end``).

    Строго сильнее бесконфликтности: подтверждает, что и смежные интервалы были слиты
    (иначе на стыке было бы ``next.start == prev.end``), а не просто «не пересекаются».
    """
    blocks = list(Schedule(spans).busy())
    for previous, following in pairwise(blocks):
        assert following.start > previous.end


@given(spans=st.lists(_naive_spans(), max_size=8))
def test_busy_covers_every_original_span_property(spans: list[Span[int]]) -> None:
    """Каждый исходный интервал целиком покрыт каким-то блоком занятости (§12.1).

    Независимая от алгоритма проверка полноты: ни одно вхождение не потеряно и не обрезано —
    для любого ``sp`` найдётся блок ``b`` с ``b.start <= sp.start`` и ``sp.end <= b.end``.
    """
    blocks = list(Schedule(spans).busy())
    for sp in spans:
        assert any(b.start <= sp.start and sp.end <= b.end for b in blocks)
