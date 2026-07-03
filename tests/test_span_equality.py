"""Тесты равенства, хеша и ``with_data`` ``Span`` (Э1 Task 8; критерий готовности Э1).

Спецификация: docs/spec/chronoset-v1.md §7.1, §17.1, §17.2, §18 №11.

Равенство и хеш ``Span`` — поведение frozen dataclass по умолчанию (контракт кортежа
полей ``(start, end, data)``): равенство покомпонентно, метаданные — часть идентичности
(§17.1); хешируемость **условная** — ровно тогда, когда хешируема ``data`` (§17.2),
``__hash__`` не отключён. ``with_data`` — типобезопасная смена параметра метаданных:
возвращает ``Span[U]``, прочие поля сохраняет, исходный ``Span`` не мутирует
(иммутабельность, ADR-002).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from chronoset import Span

UTC = timezone.utc


def _dt(hour: int, minute: int = 0) -> datetime:
    """Построить naive-``datetime`` того же дня — для краткой записи ``[H, H)``."""
    return datetime(2026, 7, 3, hour, minute)


# ── равенство по (start, end, data): метаданные в идентичности (§17.1) ─────────


def test_equal_spans_are_equal() -> None:
    """Совпадение всех трёх полей ``(start, end, data)`` → span'ы равны (§17.1)."""
    a = Span(_dt(9), _dt(10), "standup")
    b = Span(_dt(9), _dt(10), "standup")
    assert a == b


def test_same_time_different_data_are_distinct() -> None:
    """Две брони на одно время с разными ``data`` **различны** — ``data`` в идентичности (§17.1)."""
    a = Span(_dt(9), _dt(10), {"label": "Standup"})
    b = Span(_dt(9), _dt(10), {"label": "Design review"})
    assert a != b


def test_different_start_are_distinct() -> None:
    """Различие в ``start`` → span'ы не равны."""
    assert Span(_dt(9), _dt(11), "x") != Span(_dt(10), _dt(11), "x")


def test_different_end_are_distinct() -> None:
    """Различие в ``end`` → span'ы не равны."""
    assert Span(_dt(9), _dt(10), "x") != Span(_dt(9), _dt(11), "x")


def test_equality_compares_dict_data_componentwise() -> None:
    """``data``-``dict`` сравнивается ``==`` покомпонентно, порядок ключей неважен (§17.1)."""
    a = Span(_dt(9), _dt(10), {"team": "backend", "label": "Standup"})
    b = Span(_dt(9), _dt(10), {"label": "Standup", "team": "backend"})
    assert a == b


def test_equality_compares_list_data_componentwise() -> None:
    """``data``-``list`` сравнивается ``==`` покомпонентно, порядок значим (§17.1)."""
    assert Span(_dt(9), _dt(10), [1, 2, 3]) == Span(_dt(9), _dt(10), [1, 2, 3])
    assert Span(_dt(9), _dt(10), [1, 2, 3]) != Span(_dt(9), _dt(10), [3, 2, 1])


def test_default_none_data_spans_are_equal() -> None:
    """Два span'а с умолчанием ``data=None`` на одном интервале равны (PEP 696 default)."""
    assert Span(_dt(9), _dt(10)) == Span(_dt(9), _dt(10))


def test_span_not_equal_to_other_type() -> None:
    """Сравнение с не-``Span`` объектом → не равно (``__eq__`` даёт ``NotImplemented``).

    Операнды объявлены как ``object``, иначе ``mypy --strict`` (``--strict-equality``)
    справедливо ругается на заведомо непересекающиеся типы — а проверить контракт
    ``__eq__`` в рантайме мы хотим именно на разнотипных значениях.
    """
    not_a_span: object = ("standup",)
    also_not_a_span: object = _dt(9)
    assert Span(_dt(9), _dt(10), "x") != not_a_span
    assert Span(_dt(9), _dt(10)) != also_not_a_span


# ── хешируемость: условный контракт кортежа полей (§17.2) ──────────────────────


def test_hash_is_not_disabled() -> None:
    """``__hash__`` **не** отключён — frozen dataclass его сохраняет (§17.2)."""
    assert Span.__hash__ is not None


def test_span_with_str_data_is_hashable() -> None:
    """При строковых ``data`` равные span'ы схлопываются в ``set`` (хешируемо, §17.2)."""
    a = Span(_dt(9), _dt(10), "standup")
    b = Span(_dt(9), _dt(10), "standup")
    assert len({a, b}) == 1  # равные хешируются одинаково → дубликат схлопывается


def test_span_with_number_data_is_hashable() -> None:
    """При числовых ``data`` ``Span`` — валидный ключ ``dict`` (§17.2)."""
    mapping = {Span(_dt(9), _dt(10), 42): "value"}
    assert mapping[Span(_dt(9), _dt(10), 42)] == "value"


def test_span_with_tuple_data_is_hashable() -> None:
    """Кортеж — хешируемая ``data``: ``hash(span)`` возвращает ``int`` (§17.2)."""
    assert isinstance(hash(Span(_dt(9), _dt(10), (1, "a"))), int)


def test_equal_hashable_spans_have_equal_hash() -> None:
    """Контракт «равные объекты → равный хеш» для хешируемых ``data``."""
    a = Span(_dt(9), _dt(10), "standup")
    b = Span(_dt(9), _dt(10), "standup")
    assert a == b
    assert hash(a) == hash(b)


def test_span_with_dict_data_is_unhashable() -> None:
    """Нехешируемая ``data`` (``dict``) → ``hash(span)`` бросает ``TypeError`` (§17.2)."""
    span = Span(_dt(9), _dt(10), {"label": "Standup"})
    with pytest.raises(TypeError):
        hash(span)


def test_span_with_list_data_is_unhashable() -> None:
    """Нехешируемая ``data`` (``list``) → ``hash(span)`` бросает ``TypeError`` (§17.2)."""
    with pytest.raises(TypeError):
        hash(Span(_dt(9), _dt(10), [1, 2, 3]))


# ── with_data: типобезопасная смена метаданных (§7.1) ──────────────────────────


def test_with_data_sets_new_metadata() -> None:
    """``with_data`` возвращает ``Span`` с новыми ``data`` (§7.1)."""
    updated = Span(_dt(9), _dt(10), "standup").with_data("review")
    assert updated.data == "review"


def test_with_data_preserves_bounds() -> None:
    """``with_data`` сохраняет ``start``/``end`` — меняются только ``data``."""
    span = Span(_dt(9), _dt(10), "standup")
    updated = span.with_data(42)
    assert updated.start == span.start
    assert updated.end == span.end


def test_with_data_does_not_mutate_original() -> None:
    """Исходный ``Span`` неизменен — ``with_data`` возвращает новый (иммутабельность, ADR-002)."""
    span = Span(_dt(9), _dt(10), "standup")
    span.with_data("review")
    assert span.data == "standup"


def test_with_data_changes_metadata_type() -> None:
    """``with_data`` меняет тип метаданных: ``Span[str]`` → ``Span[dict]`` (§7.1)."""
    updated = Span(_dt(9), _dt(10), "standup").with_data({"label": "Standup"})
    assert updated.data == {"label": "Standup"}


def test_with_data_to_none_resets_metadata() -> None:
    """``with_data(None)`` возвращает ``Span[None]`` — метаданные сброшены."""
    updated = Span(_dt(9), _dt(10), "standup").with_data(None)
    assert updated.data is None


def test_with_data_preserves_awareness() -> None:
    """``with_data`` сохраняет awareness полей — инварианты не нарушаются (§17.6)."""
    span = Span(datetime(2026, 7, 3, 9, tzinfo=UTC), datetime(2026, 7, 3, 10, tzinfo=UTC), "x")
    updated = span.with_data("y")
    assert updated == Span(
        datetime(2026, 7, 3, 9, tzinfo=UTC), datetime(2026, 7, 3, 10, tzinfo=UTC), "y"
    )


# ── property-тесты (§12.1): равенство и with_data ──────────────────────────────


@given(a=st.datetimes(), b=st.datetimes(), data=st.text())
def test_reconstructed_span_is_equal_and_hashes_equally(
    a: datetime, b: datetime, data: str
) -> None:
    """Два независимо построенных из одних полей ``Span`` равны и хешируются равно (§17.1)."""
    assume(a != b)
    span1 = Span(min(a, b), max(a, b), data)
    span2 = Span(min(a, b), max(a, b), data)
    assert span1 == span2
    assert hash(span1) == hash(span2)


@given(a=st.datetimes(), b=st.datetimes(), data=st.integers())
def test_with_data_preserves_bounds_property(a: datetime, b: datetime, data: int) -> None:
    """``with_data`` меняет только ``data``, сохраняя ``start``/``end`` (§7.1)."""
    assume(a != b)
    span = Span(min(a, b), max(a, b), "original")
    updated = span.with_data(data)
    assert updated.start == span.start
    assert updated.end == span.end
    assert updated.data == data
