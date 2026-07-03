"""chronoset — иммутабельные расписания интервалов времени.

Предметно-независимая библиотека для работы с полуоткрытыми интервалами времени
``[start, end)`` с метаданными (:class:`Span`) и их иммутабельными коллекциями
(:class:`Schedule`).

Ядро зависит только от stdlib (``datetime``, ``zoneinfo``, ``json``) и
``typing_extensions`` (PEP 696, ADR-010). Повторения (:mod:`chronoset.recurrence`)
— опциональный extra ``[recurrence]`` поверх ``python-dateutil`` с ленивым импортом.

Публичный фасад: :class:`Span`, :class:`Schedule`, :class:`ConflictPolicy`,
:class:`AllenRelation` и иерархия исключений (§5, §7).

Examples:
    Сценарий переговорки §7.4 — одно расписание и семь операций ядра над ним.
    Политика по умолчанию — ``ALLOW``: пересечения допустимы и видны как данные
    (§1, §4). Пример исполняется в CI как doctest (``pytest --doctest-modules``).

    >>> from datetime import datetime, timedelta
    >>> from chronoset import Schedule, Span
    >>> def dt(hour, minute=0):
    ...     return datetime(2026, 6, 8, hour, minute)
    >>> s = Schedule([
    ...     Span(dt(9), dt(10), {"label": "Standup", "team": "backend"}),
    ...     Span(dt(9, 30), dt(11), {"label": "Design review", "team": "frontend"}),
    ...     Span(dt(14), dt(15), {"label": "1:1", "team": "backend"}),
    ... ])

    ``conflicts`` — пересекающиеся пары; единственный конфликт Standup × Design review:

    >>> [(a.data["label"], b.data["label"]) for a, b in s.conflicts()]
    [('Standup', 'Design review')]

    ``free_slots`` — свободные окна внутри ``[09,18)`` с порогом 30 минут:

    >>> window = (dt(9), dt(18))
    >>> [(f.start.hour, f.end.hour) for f in s.free_slots(window, timedelta(minutes=30))]
    [(11, 14), (15, 18)]

    ``at`` — запрос по точке: оба пересекающихся события в 09:45, конфликт виден:

    >>> [sp.data["label"] for sp in s.at(dt(9, 45))]
    ['Standup', 'Design review']

    ``filter`` — запрос по метаданным: только команда backend:

    >>> [sp.data["label"] for sp in s.filter(lambda sp: sp.data["team"] == "backend")]
    ['Standup', '1:1']

Спецификация: ``docs/spec/chronoset-v1.md`` §5, §7, §7.4.
"""

from chronoset.exceptions import (
    ChronosetError,
    ConflictError,
    InvalidSpanError,
    RecurrenceError,
    TimezoneMismatchError,
)
from chronoset.relations import AllenRelation
from chronoset.schedule import ConflictPolicy, Schedule
from chronoset.span import Span

__version__ = "0.1.0"

__all__ = [
    "AllenRelation",
    "ChronosetError",
    "ConflictError",
    "ConflictPolicy",
    "InvalidSpanError",
    "RecurrenceError",
    "Schedule",
    "Span",
    "TimezoneMismatchError",
]
