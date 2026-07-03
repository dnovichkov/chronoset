"""``Span[T]`` — иммутабельный полуоткрытый интервал ``[start, end)`` с метаданными.

Базовый тип-значение библиотеки: замкнутый слева, открытый справа промежуток
времени ``[start, end)`` (полуоткрытость, ADR-001) с произвольными метаданными
``data: T``. Инварианты проверяются при создании в :meth:`Span.__post_init__`:
строго положительная длительность (``end > start``) и согласованность awareness
полей ``start``/``end`` (§17.6, span-уровень). Класс — ``@dataclass(frozen=True,
slots=True)`` (иммутабельность, ADR-002), поэтому пригоден как значение и хешируем
ровно тогда, когда хешируемы его ``data`` (§17.2).

Дженерик — **только по метаданным** (ADR-003): ``start``/``end`` всегда ``datetime``,
``duration`` — ``timedelta``. Параметр типа ``T`` имеет умолчание ``None`` через
PEP 696 (``typing_extensions.TypeVar``, ADR-010), поэтому ``Span(a, b)`` выводится
как ``Span[None]``, а ``Span(a, b, "x")`` — как ``Span[str]``.

Геометрия (``overlaps``/``contains_point``/``abuts``/``intersection``), отношения
Аллена (``relation``/``with_data``) и сериализация (``to_dict``/``from_dict``)
добавляются в задачах Э1/Э2/Э5; здесь — каркас, инварианты и ``duration``.

Спецификация: docs/spec/chronoset-v1.md §7.1, §4, §6 (ADR-001…003, ADR-010), §17.6.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Generic, cast

from typing_extensions import TypeVar

from chronoset.exceptions import InvalidSpanError, TimezoneMismatchError

if TYPE_CHECKING:
    from collections.abc import Callable

# PEP 696: умолчание ``None`` даёт вывод ``Span(a, b) -> Span[None]`` под mypy
# --strict (ADR-010). В stdlib default у TypeVar появился только в 3.13, поэтому
# берётся рантайм-совместимый TypeVar из typing_extensions.
T = TypeVar("T", default=None)


def _is_aware(moment: datetime) -> bool:
    """Вернуть ``True``, если ``moment`` — timezone-aware ``datetime`` (§10, §17.6).

    Определение awareness — как в stdlib: ``tzinfo`` задан **и** возвращает
    определённое смещение. Используется для проверки согласованности полей ``Span``.
    """
    return moment.tzinfo is not None and moment.tzinfo.utcoffset(moment) is not None


@dataclass(frozen=True, slots=True)
class Span(Generic[T]):
    """Иммутабельный полуоткрытый интервал ``[start, end)`` с метаданными ``data``.

    Инвариант (проверяется при создании): ``end > start`` и поля ``start``/``end``
    единообразны по awareness (оба aware или оба naive, §17.6). Дженерик — только по
    метаданным (ADR-003); позиция всегда ``datetime``.

    Attributes:
        start: начало интервала (включительно).
        end: конец интервала (исключительно); строго позже ``start``.
        data: метаданные любого типа; по умолчанию ``None`` (PEP 696, ADR-010).

    Example:
        >>> from datetime import datetime
        >>> span = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10), "standup")
        >>> span.duration
        datetime.timedelta(seconds=3600)
        >>> span.data
        'standup'
    """

    start: datetime
    end: datetime
    # ``cast(T, None)`` — деталь реализации ADR-010: в рантайме значение = None, а
    # типобезопасность вызывающему коду даёт default у TypeVar, а не присваивание.
    # RUF009 (вызов в dataclass-default) здесь ложноположителен — ``cast`` чист.
    data: T = cast(T, None)  # noqa: RUF009

    def __post_init__(self) -> None:
        """Проверить инварианты интервала при создании (§4, §11, §17.6).

        Порядок важен: awareness сверяется **до** сравнения ``end`` и ``start`` —
        иначе сравнение naive/aware ``datetime`` бросило бы «голый» ``TypeError``
        вместо доменного ``TimezoneMismatchError``.

        Raises:
            TimezoneMismatchError: ``start`` и ``end`` различаются по awareness.
            InvalidSpanError: длительность не строго положительна (``end <= start``).
        """
        start_aware = _is_aware(self.start)
        end_aware = _is_aware(self.end)
        if start_aware != end_aware:
            start_kind = "aware" if start_aware else "naive"
            end_kind = "aware" if end_aware else "naive"
            raise TimezoneMismatchError(
                "span start and end must be both timezone-aware or both naive "
                f"(§17.6): start={self.start!r} is {start_kind}, "
                f"end={self.end!r} is {end_kind}"
            )
        if self.end <= self.start:
            raise InvalidSpanError(
                "span requires strictly positive duration for half-open [start, end): "
                f"end must be after start, got start={self.start!r}, end={self.end!r}"
            )

    @property
    def duration(self) -> timedelta:
        """Длительность интервала как ``timedelta`` (всегда строго положительна)."""
        return self.end - self.start

    def to_dict(self, data_encoder: Callable[[T], Any] | None = None) -> dict[str, Any]:
        """Сериализовать span в JSON-совместимый ``dict`` (§8).

        ``data_encoder`` кодирует не-JSON-точные ``data``. Заглушка: полная
        реализация — этап Э5 (Task 18).
        """
        raise NotImplementedError("Span.to_dict реализуется на этапе Э5 (Task 18)")

    @classmethod
    def from_dict(
        cls, d: dict[str, Any], data_decoder: Callable[[Any], T] | None = None
    ) -> Span[T]:
        """Восстановить span из ``dict`` (§8), обратно к :meth:`to_dict`.

        ``data_decoder`` декодирует ``data`` не-JSON-точных типов. Заглушка: полная
        реализация — этап Э5 (Task 18).
        """
        raise NotImplementedError("Span.from_dict реализуется на этапе Э5 (Task 18)")
