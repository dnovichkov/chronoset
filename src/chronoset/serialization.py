"""Сериализация JSON: round-trip ``Span``/``Schedule`` (ISO 8601, aware/naive).

Модуль держит **переиспользуемые** функции сериализации, к которым делегируют публичные
методы: :meth:`chronoset.span.Span.to_dict`/``from_dict`` (Task 18) и — на Task 19 —
``Schedule.to_json``/``from_json``, которые собирают/разбирают список span'ов теми же
:func:`span_to_dict`/:func:`span_from_dict`.

Контракт round-trip (§8): ``start``/``end`` пишутся как ISO 8601 через
:meth:`datetime.datetime.isoformat` — со смещением для aware, без — для naive; обратно
парсятся :meth:`datetime.datetime.fromisoformat`, документированной **инверсией**
``isoformat`` (поэтому awareness сохраняется на 3.10+). ``data`` на уровне ``Span`` —
чистый проброс: словарь получает объект ``data`` как есть, кодирование в строку JSON
происходит уровнем выше (``Schedule.to_json``). Не-JSON-точные ``data`` (``set``,
``datetime``, dataclass) готовятся к последующему ``json.dumps`` парными хуками
``data_encoder``/``data_decoder`` — это ответственность вызывающего кода (§8).

Импорт устроен так, чтобы не образовать цикл: этот модуль импортирует ``Span`` на
верхнем уровне (как :mod:`chronoset.algorithms`), а ``span.py`` тянет отсюда функции
**лениво**, внутри методов, — поэтому ``span`` остаётся листом графа импортов.

Спецификация: ``docs/spec/chronoset-v1.md`` §7.1, §7.2, §8.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from typing_extensions import TypeVar

from chronoset.span import Span

if TYPE_CHECKING:
    from collections.abc import Callable

# Дженерик по метаданным — как у ``Span`` (PEP 696, ADR-010): умолчание ``None`` даёт
# ``span_from_dict(d) -> Span[None]``, когда декодер не задан.
T = TypeVar("T", default=None)


def span_to_dict(span: Span[T], data_encoder: Callable[[T], Any] | None = None) -> dict[str, Any]:
    """Сериализовать ``span`` в JSON-совместимый ``dict`` (§8).

    ``start``/``end`` — ISO 8601 (смещение для aware, без — для naive). ``data`` кладётся
    как есть; ``data_encoder``, если задан, кодирует не-JSON-точную ``data`` в JSON-точное
    значение перед последующим ``json.dumps`` (§8).

    Args:
        span: интервал для сериализации.
        data_encoder: необязательный кодировщик ``data``.

    Returns:
        Словарь ``{"start", "end", "data"}`` (§8).
    """
    encoded: Any = span.data if data_encoder is None else data_encoder(span.data)
    return {
        "start": span.start.isoformat(),
        "end": span.end.isoformat(),
        "data": encoded,
    }


def span_from_dict(d: dict[str, Any], data_decoder: Callable[[Any], T] | None = None) -> Span[T]:
    """Восстановить ``Span`` из словаря ``d`` (§8), обратно к :func:`span_to_dict`.

    ``start``/``end`` парсятся из ISO 8601 (:meth:`datetime.datetime.fromisoformat`),
    awareness сохраняется. ``data`` берётся как есть (отсутствие ключа → ``None``);
    ``data_decoder``, если задан, декодирует ``data`` парно к ``data_encoder`` (§8).
    Значения проходят через конструктор :class:`~chronoset.span.Span`, поэтому его
    инварианты (``end > start``, согласованность tz) проверяются и при десериализации.

    Args:
        d: словарь ``{"start", "end", "data"}`` (см. :func:`span_to_dict`).
        data_decoder: необязательный декодер ``data``.

    Returns:
        Восстановленный ``Span[T]``.
    """
    start = datetime.fromisoformat(d["start"])
    end = datetime.fromisoformat(d["end"])
    raw: Any = d.get("data")
    data: T = raw if data_decoder is None else data_decoder(raw)
    return Span(start, end, data)
