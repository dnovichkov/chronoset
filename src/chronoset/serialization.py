"""Сериализация JSON: round-trip ``Span``/``Schedule`` (ISO 8601, aware/naive).

Модуль держит **переиспользуемые** функции сериализации, к которым делегируют публичные
методы: :meth:`chronoset.span.Span.to_dict`/``from_dict`` (Task 18) и
:meth:`chronoset.schedule.Schedule.to_json`/``from_json`` (Task 19) — последние собирают
и разбирают список span'ов теми же :func:`span_to_dict`/:func:`span_from_dict`, добавляя
конверт ``{"version", "policy", "spans"}`` (§8).

Контракт round-trip (§8): ``start``/``end`` пишутся как ISO 8601 через
:meth:`datetime.datetime.isoformat` — со смещением для aware, без — для naive; обратно
парсятся :meth:`datetime.datetime.fromisoformat`, документированной **инверсией**
``isoformat`` (поэтому awareness сохраняется на 3.10+). ``data`` на уровне ``Span`` —
чистый проброс: словарь получает объект ``data`` как есть, кодирование в строку JSON
происходит уровнем ``Schedule.to_json`` (общий ``json.dumps`` всего конверта). Не-JSON-точные
``data`` (``set``, ``datetime``, dataclass) готовятся к ``json.dumps`` парными хуками
``data_encoder``/``data_decoder`` — это ответственность вызывающего кода (§8).

Формат конверта (§8) — ``{"version": 1, "policy": "allow"|"forbid", "spans": [...]}``:
``version`` фиксирует формат (несовпадение → :class:`ChronosetError`: читать чужой формат
вслепую небезопасно, поэтому строгая, а не «умолчательная», реакция); ``policy``
восстанавливает режим конфликтов (:class:`ConflictPolicy`) для корректного
``from_json(to_json(s)) == s`` по §17.3 (при отсутствии поля — ``allow``, §8); ``spans``
идут в порядке хранения ``Schedule`` — по ключу ``(start, end)`` (§17.4).

Импорт устроен так, чтобы не образовать цикл: этот модуль импортирует ``Span``/``Schedule``
на верхнем уровне, а ``span.py``/``schedule.py`` тянут отсюда функции **лениво**, внутри
методов, — поэтому оба остаются без обратного ребра к сериализации в графе импортов.

Спецификация: ``docs/spec/chronoset-v1.md`` §7.1, §7.2, §8, §17.3, §17.4.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any

from typing_extensions import TypeVar

from chronoset.exceptions import ChronosetError
from chronoset.schedule import ConflictPolicy, Schedule
from chronoset.span import Span

if TYPE_CHECKING:
    from collections.abc import Callable

# Дженерик по метаданным — как у ``Span`` (PEP 696, ADR-010): умолчание ``None`` даёт
# ``span_from_dict(d) -> Span[None]``, когда декодер не задан.
T = TypeVar("T", default=None)

# Версия формата сериализации (§8). Пишется в поле ``version`` и требуется точным при
# чтении: единственная поддерживаемая версия V1.0 — ``1``.
SCHEDULE_VERSION = 1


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

    Raises:
        ChronosetError: ``d`` не объект, нет ключа ``start``/``end`` или значение —
            не ISO 8601 (читать чужой формат вслепую небезопасно, §8).
        InvalidSpanError: восстановленный интервал нарушает ``end > start`` (§11).
        TimezoneMismatchError: ``start``/``end`` различаются по awareness (§11, §17.6).
    """
    if not isinstance(d, dict):
        raise ChronosetError(
            f"span serialization entry must be a JSON object {{start, end, data}} (§8), "
            f"got {type(d).__name__}"
        )
    try:
        start = datetime.fromisoformat(d["start"])
        end = datetime.fromisoformat(d["end"])
    except KeyError as exc:
        raise ChronosetError(
            f"span serialization entry is missing required key {exc} (§8): expected both "
            "'start' and 'end' as ISO 8601 strings"
        ) from exc
    except (TypeError, ValueError) as exc:
        raise ChronosetError(
            f"span serialization entry has an invalid ISO 8601 'start'/'end' (§8): {exc}"
        ) from exc
    raw: Any = d.get("data")
    data: T = raw if data_decoder is None else data_decoder(raw)
    return Span(start, end, data)


def schedule_to_json(
    schedule: Schedule[T],
    data_encoder: Callable[[T], Any] | None = None,
    indent: int | None = None,
) -> str:
    """Сериализовать ``schedule`` в JSON-строку конверта ``{version, policy, spans}`` (§8).

    Собирает конверт формата §8 и один раз пропускает его через :func:`json.dumps`:

    - ``version`` — :data:`SCHEDULE_VERSION` (``1``): маркер формата для :func:`schedule_from_json`;
    - ``policy`` — строковое значение :class:`~chronoset.schedule.ConflictPolicy`
      (``"allow"``/``"forbid"``); сохранение режима делает ``from_json(to_json(s)) == s``
      корректным по §17.3;
    - ``spans`` — каждый span через :func:`span_to_dict` в порядке хранения ``Schedule`` по
      ``(start, end)`` (§17.4); ``data_encoder`` (если задан) готовит не-JSON-точные ``data``
      к общему ``json.dumps``.

    Args:
        schedule: расписание для сериализации.
        data_encoder: необязательный кодировщик ``data`` каждого span'а (§8).
        indent: отступ для «pretty»-вывода; проброс в :func:`json.dumps` (``None`` — компактно).

    Returns:
        JSON-строка вида ``{"version": 1, "policy": ..., "spans": [...]}`` (§8).
    """
    payload: dict[str, Any] = {
        "version": SCHEDULE_VERSION,
        "policy": schedule.policy.value,
        "spans": [span_to_dict(span, data_encoder) for span in schedule],
    }
    return json.dumps(payload, indent=indent)


def schedule_from_json(s: str, data_decoder: Callable[[Any], T] | None = None) -> Schedule[T]:
    """Восстановить ``Schedule`` из JSON-строки ``s`` (§8), обратно к :func:`schedule_to_json`.

    Разбирает конверт §8: сверяет ``version`` (несовпадение — включая отсутствие поля —
    → :class:`~chronoset.exceptions.ChronosetError`: интерпретировать незнакомый формат
    вслепую небезопасно, поэтому реакция строгая, в отличие от «умолчательного» ``policy``);
    восстанавливает :class:`~chronoset.schedule.ConflictPolicy` из поля ``policy`` (при
    отсутствии — ``allow``, §8); разбирает каждый span :func:`span_from_dict` и пересобирает
    ``Schedule`` — его конструктор заново сортирует состав по ``(start, end)`` и проверяет
    инварианты (единообразие tz; при ``FORBID`` — отсутствие пересечений), поэтому битый
    конверт не создаст нарушающее инварианты расписание.

    Args:
        s: JSON-строка конверта (см. :func:`schedule_to_json`).
        data_decoder: необязательный декодер ``data``, парный к ``data_encoder`` (§8).

    Returns:
        Восстановленный ``Schedule[T]`` с исходными span'ами и ``policy``.

    Raises:
        ChronosetError: строка не JSON, конверт не объект, ``version`` не равно
            :data:`SCHEDULE_VERSION` (или отсутствует), ``policy`` неизвестна или
            ``spans`` не массив — любой изъян конверта (читать чужой формат вслепую
            небезопасно, §8).
        InvalidSpanError, TimezoneMismatchError, ConflictError: конверт разобран, но
            восстановленные span'ы нарушают инварианты ``Schedule`` (§11).
    """
    try:
        payload: Any = json.loads(s)
    except json.JSONDecodeError as exc:
        raise ChronosetError(
            f"invalid chronoset serialization payload: not valid JSON (§8): {exc}"
        ) from exc
    if not isinstance(payload, dict):
        raise ChronosetError(
            "chronoset serialization payload must be a JSON object "
            f"{{version, policy, spans}} (§8), got {type(payload).__name__}: reading an "
            "unknown format blindly is unsafe"
        )
    version = payload.get("version")
    if version != SCHEDULE_VERSION:
        raise ChronosetError(
            f"unsupported chronoset serialization version {version!r}: this build reads "
            f"only version {SCHEDULE_VERSION} (§8); re-export with a matching chronoset "
            f"release or migrate the payload"
        )
    policy_value = payload.get("policy", ConflictPolicy.ALLOW.value)
    try:
        policy = ConflictPolicy(policy_value)
    except ValueError as exc:
        raise ChronosetError(
            f"unknown conflict policy {policy_value!r} in serialization payload (§8): "
            f"expected one of {[member.value for member in ConflictPolicy]}"
        ) from exc
    raw_spans = payload.get("spans", [])
    if not isinstance(raw_spans, list):
        raise ChronosetError(
            f"'spans' in serialization payload must be a JSON array (§8), got "
            f"{type(raw_spans).__name__}"
        )
    spans = [span_from_dict(raw, data_decoder) for raw in raw_spans]
    return Schedule(spans, policy=policy)
