"""Тесты иерархии исключений chronoset (§11).

Спецификация: docs/spec/chronoset-v1.md §11.

Проверяется контракт §11: единый корень ``ChronosetError``; ``ConflictError``
несёт ссылки на конфликтующие span'ы (``incoming`` — отклонённый, ``existing`` —
пересекающийся с ним). Реальных ``Span`` здесь ещё нет (появятся в Э1 Task 6+),
поэтому в роли «span'ов» выступают простые объекты-заглушки — на уровне
исключения их конкретный тип не важен.
"""

import pytest

import chronoset
from chronoset.exceptions import (
    ChronosetError,
    ConflictError,
    InvalidSpanError,
    RecurrenceError,
    TimezoneMismatchError,
)

# Все доменные подтипы, кроме самого корня, — для параметризованных проверок.
LEAF_EXCEPTIONS: list[type[ChronosetError]] = [
    InvalidSpanError,
    TimezoneMismatchError,
    ConflictError,
    RecurrenceError,
]


@pytest.mark.parametrize("exc_type", LEAF_EXCEPTIONS)
def test_every_exception_subclasses_chronoset_error(
    exc_type: type[ChronosetError],
) -> None:
    """Каждое доменное исключение — потомок ChronosetError (§11)."""
    assert issubclass(exc_type, ChronosetError)


def test_chronoset_error_subclasses_exception() -> None:
    """Корень иерархии — обычный Exception (ловится штатным ``except Exception``)."""
    assert issubclass(ChronosetError, Exception)


def test_single_root_catches_all_leaf_exceptions() -> None:
    """``except ChronosetError`` перехватывает любое доменное исключение (§11)."""
    for exc in (
        InvalidSpanError("end <= start"),
        TimezoneMismatchError("naive/aware mixed"),
        RecurrenceError("infinite rule without bound"),
    ):
        with pytest.raises(ChronosetError):
            raise exc


def test_conflict_error_carries_incoming_and_existing() -> None:
    """ConflictError хранит отклонённый (incoming) и пересекающийся (existing) span (§11)."""
    incoming = object()
    existing = object()
    err = ConflictError(incoming, existing)
    assert err.incoming is incoming
    assert err.existing is existing


def test_conflict_error_message_names_both_sides() -> None:
    """Сообщение ConflictError непустое и упоминает обе стороны — «понятное» по §11."""
    with pytest.raises(ChronosetError) as excinfo:
        raise ConflictError("incoming-span", "existing-span")
    message = str(excinfo.value)
    assert message
    assert "incoming-span" in message
    assert "existing-span" in message


@pytest.mark.parametrize(
    "name",
    [
        "ChronosetError",
        "InvalidSpanError",
        "TimezoneMismatchError",
        "ConflictError",
        "RecurrenceError",
    ],
)
def test_exceptions_exported_from_public_facade(name: str) -> None:
    """Исключения доступны через публичный фасад ``chronoset`` и объявлены в __all__ (§11)."""
    assert hasattr(chronoset, name)
    assert name in chronoset.__all__
