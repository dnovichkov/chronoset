"""chronoset — иммутабельные расписания интервалов времени.

Предметно-независимая библиотека для работы с полуоткрытыми интервалами времени
``[start, end)`` с метаданными (:class:`Span`) и их иммутабельными коллекциями
(:class:`Schedule`).

Ядро зависит только от stdlib (``datetime``, ``zoneinfo``, ``json``) и
``typing_extensions`` (PEP 696, ADR-010). Повторения (:mod:`chronoset.recurrence`)
— опциональный extra ``[recurrence]`` поверх ``python-dateutil`` с ленивым импортом.

Публичный фасад наполняется по мере реализации этапов (см. ``docs/plans``).
Спецификация: ``docs/spec/chronoset-v1.md`` §5, §7.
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
