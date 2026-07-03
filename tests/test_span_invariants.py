"""Тесты каркаса и инвариантов ``Span`` (Э1 Task 6).

Спецификация: docs/spec/chronoset-v1.md §7.1, §4, §6 (ADR-001…003, ADR-010), §17.6.

Порядок TDD по §12.4.1: сначала падающий ``test_span_rejects_non_positive_duration``
(Red), затем ``__post_init__`` доводит до зелёного (Green). Проверяются инварианты
создания (§11): строго положительная длительность и согласованность awareness полей
``start``/``end`` (§17.6, span-уровень), а также иммутабельность (ADR-002) и умолчание
метаданных.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, timezone

import pytest

import chronoset
from chronoset import InvalidSpanError, Span, TimezoneMismatchError

UTC = timezone.utc


def test_valid_aware_span_is_created() -> None:
    """Валидный aware-``Span`` создаётся, поля доступны как есть (§7.1)."""
    start = datetime(2026, 7, 3, 9, tzinfo=UTC)
    end = datetime(2026, 7, 3, 10, tzinfo=UTC)
    span = Span(start, end, "standup")
    assert span.start == start
    assert span.end == end
    assert span.data == "standup"


def test_valid_naive_span_is_created() -> None:
    """Валидный naive-``Span`` (оба поля без tz) — тоже допустим (§17.6)."""
    span = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10))
    assert span.start == datetime(2026, 7, 3, 9)
    assert span.end == datetime(2026, 7, 3, 10)


def test_data_defaults_to_none() -> None:
    """Метаданные ``data`` по умолчанию — ``None`` (PEP 696 default, ADR-010)."""
    span = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10))
    assert span.data is None


def test_span_rejects_non_positive_duration() -> None:
    """``end == start`` (нулевая длительность) → ``InvalidSpanError`` (§12.4.1)."""
    with pytest.raises(InvalidSpanError):
        Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 9))


def test_span_rejects_reversed_bounds() -> None:
    """``end < start`` («обратный» интервал) → ``InvalidSpanError`` (§4, §11)."""
    with pytest.raises(InvalidSpanError):
        Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 9))


def test_duration_returns_timedelta() -> None:
    """``duration`` возвращает ``timedelta`` длиной ``end - start`` (§7.1)."""
    span = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10, 30))
    assert isinstance(span.duration, timedelta)
    assert span.duration == timedelta(hours=1, minutes=30)


def test_span_rejects_aware_start_naive_end() -> None:
    """Смешение awareness (aware ``start``, naive ``end``) → ``TimezoneMismatchError`` (§17.6)."""
    with pytest.raises(TimezoneMismatchError):
        Span(datetime(2026, 7, 3, 9, tzinfo=UTC), datetime(2026, 7, 3, 10))


def test_span_rejects_naive_start_aware_end() -> None:
    """Смешение awareness (naive ``start``, aware ``end``) → ``TimezoneMismatchError`` (§17.6)."""
    with pytest.raises(TimezoneMismatchError):
        Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10, tzinfo=UTC))


def test_tz_mismatch_is_checked_before_duration() -> None:
    """При несовпадении awareness — именно ``TimezoneMismatchError``, а не «голый».

    ``TypeError`` из сравнения naive/aware ``datetime`` и не ``InvalidSpanError``:
    проверка tz предшествует проверке ``end > start`` (§17.6).
    """
    with pytest.raises(TimezoneMismatchError):
        Span(datetime(2026, 7, 3, 10, tzinfo=UTC), datetime(2026, 7, 3, 9))


def test_span_is_frozen() -> None:
    """Иммутабельность (ADR-002): переприсваивание поля → ``FrozenInstanceError``."""
    span = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10))
    with pytest.raises(dataclasses.FrozenInstanceError):
        span.start = datetime(2026, 7, 3, 8)  # type: ignore[misc]


def test_span_exported_from_public_facade() -> None:
    """``Span`` доступен через публичный фасад ``chronoset`` и объявлен в ``__all__`` (§5)."""
    assert hasattr(chronoset, "Span")
    assert "Span" in chronoset.__all__


def test_to_dict_is_stub_until_stage_5() -> None:
    """``to_dict`` — сигнатура-заглушка; полная реализация на Э5 (Task 18)."""
    span = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10))
    with pytest.raises(NotImplementedError):
        span.to_dict()


def test_from_dict_is_stub_until_stage_5() -> None:
    """``from_dict`` — сигнатура-заглушка; полная реализация на Э5 (Task 18)."""
    with pytest.raises(NotImplementedError):
        Span.from_dict({})
