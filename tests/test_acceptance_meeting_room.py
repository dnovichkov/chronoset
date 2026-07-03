"""Acceptance / golden: сценарий переговорки §7.4 дословно (Э4 Task 17, §12.3, §12.4.3).

Спецификация: docs/spec/chronoset-v1.md §7.4, §12.3, §12.4.3.

Фиксирует целевой пользовательский код §7.4 как зафиксированный ожидаемый результат —
это критерий готовности этапа Э4. Расписание переговорки (Standup, Design review, 1:1)
проверяется по всем семи публичным операциям, задействованным в примере: конфликт
Standup × Design review; свободные окна ``[11:00–14:00)`` и ``[15:00–18:00)`` при
``min_duration=30min``; ``at(09:45)`` → оба пересекающихся события; ``filter`` по ``team``;
и строгий режим ``FORBID`` (смежное добавление проходит, пересекающееся — ``ConflictError``,
исходное расписание неизменно). Golden ``test_free_slots_meeting_room`` закрывает цикл
Red-Green-Refactor §12.4.3.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from chronoset import ConflictError, ConflictPolicy, Schedule, Span


def _dt(hour: int, minute: int = 0) -> datetime:
    """Момент дня сценария §7.4 (2026-06-08)."""
    return datetime(2026, 6, 8, hour, minute)


def _meeting_room() -> Schedule[dict[str, str]]:
    """Расписание переговорки §7.4: Standup, Design review (пересекается со Standup), 1:1.

    Политика по умолчанию ``ALLOW`` — конфликт допустим и виден как данные (§1, §4).
    """
    return Schedule(
        [
            Span(_dt(9), _dt(10), {"label": "Standup", "team": "backend"}),
            Span(_dt(9, 30), _dt(11), {"label": "Design review", "team": "frontend"}),
            Span(_dt(14), _dt(15), {"label": "1:1", "team": "backend"}),
        ]
    )


def test_free_slots_meeting_room() -> None:
    """Golden §7.4: свободные окна переговорки — ``[11:00–14:00)`` и ``[15:00–18:00)`` дословно.

    Занятость сливает Standup ``[09,10)`` и Design review ``[09:30,11)`` в блок ``[09,11)``,
    плюс отдельный ``[14,15)``. Внутри окна ``[09,18)`` при пороге 30 минут свободны ровно
    два промежутка; метаданные отброшены (``Span[None]``).
    """
    s = _meeting_room()
    slots = s.free_slots((_dt(9), _dt(18)), min_duration=timedelta(minutes=30))
    assert [(f.start, f.end) for f in slots] == [
        (_dt(11), _dt(14)),
        (_dt(15), _dt(18)),
    ]
    assert all(f.data is None for f in slots)


def test_meeting_room_conflict_is_standup_times_design_review() -> None:
    """Golden §7.4: единственный конфликт — Standup × Design review, в этом порядке."""
    s = _meeting_room()
    result = s.conflicts()
    assert len(result) == 1
    earlier, later = result[0]
    assert (earlier.data["label"], later.data["label"]) == ("Standup", "Design review")


def test_meeting_room_at_0945_returns_both_overlapping() -> None:
    """Golden §7.4: ``at(09:45)`` возвращает оба пересекающихся события — конфликт виден."""
    s = _meeting_room()
    assert [sp.data["label"] for sp in s.at(_dt(9, 45))] == ["Standup", "Design review"]


def test_meeting_room_filter_backend_team() -> None:
    """Golden §7.4: ``filter`` по ``team == 'backend'`` отбирает Standup и 1:1."""
    s = _meeting_room()
    backend = s.filter(lambda sp: sp.data["team"] == "backend")
    assert [sp.data["label"] for sp in backend] == ["Standup", "1:1"]


def test_meeting_room_forbid_mode_admits_adjacent_rejects_overlap() -> None:
    """Golden §7.4 (строгий режим): смежный слот проходит, пересекающийся — ``ConflictError``.

    ``room`` — бесконфликтная переговорка ``FORBID``. Смежный ``Sync [10,11)`` допустим
    (полуоткрытость, ADR-001) и даёт новый ``Schedule``; пересекающийся ``Review [09:30,10:30)``
    отклоняется, а исходный ``room`` остаётся неизменным (иммутабельность, ADR-002).
    """
    room = Schedule(
        [Span(_dt(9), _dt(10), {"label": "Standup"})],
        policy=ConflictPolicy.FORBID,
    )

    sync = Span(_dt(10), _dt(11), {"label": "Sync"})
    assert room.can_add(sync) is True
    updated = room.with_span(sync)
    assert [sp.data["label"] for sp in updated] == ["Standup", "Sync"]

    review = Span(_dt(9, 30), _dt(10, 30), {"label": "Review"})
    assert room.can_add(review) is False
    with pytest.raises(ConflictError):
        room.with_span(review)
    assert len(room) == 1  # room не изменён
