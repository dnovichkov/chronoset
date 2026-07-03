"""Тесты сериализации ``Span.to_dict``/``Span.from_dict`` (Э5 Task 18).

Спецификация: docs/spec/chronoset-v1.md §7.1, §8.

Round-trip без потерь: ``start``/``end`` — ISO 8601 (со смещением для aware, без — для
naive), awareness сохраняется. ``data`` кладётся в словарь как есть (для JSON-точных
типов) либо преобразуется парными ``data_encoder``/``data_decoder`` (§8). На уровне
``Span`` сериализация ``data`` — это чистый проброс в ``dict`` (кодирование в строку JSON
происходит только у ``Schedule.to_json``, Task 19); encoder/decoder готовят не-JSON-точные
``data`` к последующему ``json.dumps``.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from chronoset import ChronosetError, Span, TimezoneMismatchError

# Фиксированное смещение +02:00 — как в примере §8. round-trip восстанавливает тот же
# ``timezone``, поэтому равенство aware-span'ов точное, без DST-неоднозначности.
PLUS_TWO = timezone(timedelta(hours=2))


def _dt(hour: int, minute: int = 0) -> datetime:
    """Naive-``datetime`` фиксированного дня — для краткой записи интервалов."""
    return datetime(2026, 6, 8, hour, minute)


def _aware(hour: int, minute: int = 0) -> datetime:
    """Aware-``datetime`` того же дня со смещением ``+02:00`` (пример §8)."""
    return datetime(2026, 6, 8, hour, minute, tzinfo=PLUS_TWO)


def _encode_tags(tags: set[str]) -> list[str]:
    """Кодировщик не-JSON-точных ``data``: ``set`` → отсортированный ``list``."""
    return sorted(tags)


def _decode_tags(raw: Any) -> set[str]:
    """Парный декодер: ``list`` → ``set`` (обратно к :func:`_encode_tags`)."""
    return set(raw)


# ── round-trip и ISO 8601: awareness сохраняется (§8) ──────────────────────────


def test_to_dict_aware_uses_iso_with_offset() -> None:
    """aware-``Span``: ``start``/``end`` — ISO 8601 **со смещением** (§8)."""
    d = Span(_aware(9), _aware(10), {"label": "Standup"}).to_dict()
    assert d["start"] == "2026-06-08T09:00:00+02:00"
    assert d["end"] == "2026-06-08T10:00:00+02:00"


def test_to_dict_naive_uses_iso_without_offset() -> None:
    """naive-``Span``: ISO 8601 **без смещения** (§8)."""
    d = Span(_dt(9), _dt(10), {"label": "Standup"}).to_dict()
    assert d["start"] == "2026-06-08T09:00:00"
    assert d["end"] == "2026-06-08T10:00:00"


def test_round_trip_aware_span_preserves_offset() -> None:
    """round-trip aware-``Span``: равенство и awareness сохраняются (§8)."""
    span = Span(_aware(9), _aware(10), {"label": "Standup"})
    # Без декодера ``from_dict`` статически ``Span[None]`` (``data`` — проброс as-is);
    # аннотируем ``Span[Any]``, чтобы сравнение с типизированным оригиналом было честным.
    restored: Span[Any] = Span.from_dict(span.to_dict())
    assert restored == span
    assert restored.start.utcoffset() == timedelta(hours=2)
    assert restored.end.tzinfo is not None


def test_round_trip_naive_span_stays_naive() -> None:
    """round-trip naive-``Span``: равенство и «наивность» сохраняются (§8)."""
    span = Span(_dt(9), _dt(10), {"label": "Standup"})
    restored: Span[Any] = Span.from_dict(span.to_dict())
    assert restored == span
    assert restored.start.tzinfo is None
    assert restored.end.tzinfo is None


def test_from_dict_parses_offset_as_aware() -> None:
    """``from_dict`` со смещением в строке → aware-поля."""
    d = {"start": "2026-06-08T09:00:00+02:00", "end": "2026-06-08T10:00:00+02:00", "data": None}
    restored: Span[None] = Span.from_dict(d)
    assert restored.start.utcoffset() == timedelta(hours=2)


def test_from_dict_parses_no_offset_as_naive() -> None:
    """``from_dict`` без смещения в строке → naive-поля."""
    d = {"start": "2026-06-08T09:00:00", "end": "2026-06-08T10:00:00", "data": None}
    restored: Span[None] = Span.from_dict(d)
    assert restored.start.tzinfo is None


# ── data: как есть для JSON-точных; encoder/decoder для прочих (§8) ─────────────


def test_to_dict_passes_json_exact_data_as_is() -> None:
    """JSON-точная ``data`` (``dict``) попадает в словарь как есть (§8)."""
    d = Span(_dt(9), _dt(10), {"label": "Standup", "team": "backend"}).to_dict()
    assert d["data"] == {"label": "Standup", "team": "backend"}


def test_to_dict_none_data_is_null() -> None:
    """Умолчание ``data=None`` сериализуется как ``None`` (JSON ``null``)."""
    assert Span(_dt(9), _dt(10)).to_dict()["data"] is None


def test_to_dict_output_is_json_serializable() -> None:
    """Для JSON-точных ``data`` результат ``to_dict`` реально проходит ``json.dumps``."""
    d = Span(_aware(9), _aware(10), {"label": "Standup", "n": 3, "ok": True}).to_dict()
    assert json.loads(json.dumps(d)) == d


def test_to_dict_applies_data_encoder() -> None:
    """``data_encoder`` кодирует не-JSON-точную ``data`` (``set`` → ``list``, §8)."""
    d = Span(_dt(9), _dt(10), {"b", "a"}).to_dict(data_encoder=_encode_tags)
    assert d["data"] == ["a", "b"]


def test_from_dict_applies_data_decoder() -> None:
    """``data_decoder`` восстанавливает ``data`` из JSON-точного представления (§8)."""
    d = {"start": "2026-06-08T09:00:00", "end": "2026-06-08T10:00:00", "data": ["a", "b"]}
    restored = Span.from_dict(d, data_decoder=_decode_tags)
    assert restored.data == {"a", "b"}


def test_encoder_decoder_round_trip_non_json_data() -> None:
    """Парные encoder/decoder дают round-trip для не-JSON-точной ``data`` (``set``, §8)."""
    span = Span(_dt(9), _dt(10), {"a", "b"})
    d = span.to_dict(data_encoder=_encode_tags)
    json.dumps(d)  # промежуточный словарь уже JSON-совместим
    restored = Span.from_dict(d, data_decoder=_decode_tags)
    assert restored == span


def test_from_dict_missing_data_key_defaults_to_none() -> None:
    """Отсутствие ключа ``data`` → ``None`` (устойчивость к рукописному словарю)."""
    d = {"start": "2026-06-08T09:00:00", "end": "2026-06-08T10:00:00"}
    restored: Span[None] = Span.from_dict(d)
    assert restored.data is None


def test_from_dict_enforces_span_invariants() -> None:
    """``from_dict`` пропускает данные через конструктор ``Span`` — инварианты держатся (§17.6)."""
    mixed = {"start": "2026-06-08T09:00:00+02:00", "end": "2026-06-08T10:00:00", "data": None}
    with pytest.raises(TimezoneMismatchError):
        Span.from_dict(mixed)


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        ("notadict", "не объект (строка)"),
        ({"end": "2026-06-08T10:00:00"}, "нет ключа start"),
        ({"start": "2026-06-08T09:00:00"}, "нет ключа end"),
        ({"start": "not-a-date", "end": "2026-06-08T10:00:00"}, "start — не ISO 8601"),
        ({"start": "2026-06-08T09:00:00", "end": 123}, "end — не строка"),
    ],
)
def test_from_dict_malformed_input_raises_chronoset_error(payload: Any, reason: str) -> None:
    """Битый словарь span'а → ``ChronosetError``, а не «голый» ``KeyError``/``TypeError`` (§8, §11).

    ``d["start"]`` на словаре без ключа дал бы ``KeyError``, а ``fromisoformat`` на числе —
    ``TypeError``; оба минуют контракт «одним ``except ChronosetError``» (§11). Каждый
    случай (``reason``) должен заворачиваться в доменную ошибку.
    """
    with pytest.raises(ChronosetError):
        Span.from_dict(payload)


# ── property-тест round-trip: JSON-точные data, aware и naive (§12.1) ──────────


@st.composite
def _json_exact_spans(draw: st.DrawFn) -> Span[Any]:
    """Стратегия валидных ``Span`` с JSON-точной ``data`` (для round-trip §12.1)."""
    base = draw(st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1)))
    delta = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    tz = draw(
        st.sampled_from([None, timezone.utc, PLUS_TWO, timezone(timedelta(hours=-5, minutes=-30))])
    )
    data = draw(st.one_of(st.none(), st.text(), st.integers(), st.booleans()))
    start = base if tz is None else base.replace(tzinfo=tz)
    return Span(start, start + delta, data)


@given(span=_json_exact_spans())
def test_round_trip_property_json_exact_data(span: Span[Any]) -> None:
    """``from_dict(to_dict(span)) == span`` для JSON-точных ``data``, aware и naive (§12.1)."""
    assert Span.from_dict(span.to_dict()) == span
