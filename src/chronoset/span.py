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

Геометрия (``overlaps``/``contains_point``/``abuts``/``intersection``) и смена
метаданных (``with_data``) реализованы здесь по полуоткрытой семантике (ADR-001):
смежные ``[09,10)``/``[10,11)`` **не** пересекаются, но стыкуются. Равенство и хеш —
поведение frozen dataclass по умолчанию (контракт кортежа полей ``(start, end, data)``,
§17.1–17.2). Отношения Аллена (``relation``) и сериализация (``to_dict``/``from_dict``)
добавляются в задачах Э2/Э5.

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

# ``with_data`` меняет параметр метаданных: свежая переменная типа ``U`` **без** default
# (новое значение обязательно) даёт вывод ``Span[str].with_data(d) -> Span[type(d)]``.
U = TypeVar("U")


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

    def overlaps(self, other: Span[Any]) -> bool:
        """Вернуть ``True`` при **положительном** пересечении с ``other`` (ADR-001).

        Полуоткрытость ``[start, end)`` делает смежные интервалы непересекающимися:
        для ``[09,10)`` и ``[10,11)`` результат ложен (граница не учитывается дважды).
        Симметрично: ``a.overlaps(b) == b.overlaps(a)``.

        Example:
            >>> a = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 11))
            >>> a.overlaps(Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 12)))
            True
            >>> a.overlaps(Span(datetime(2026, 7, 3, 11), datetime(2026, 7, 3, 12)))
            False
        """
        return self.start < other.end and other.start < self.end

    def contains_point(self, t: datetime) -> bool:
        """Вернуть ``True``, если точка ``t`` лежит в ``[start, end)`` (``start <= t < end``).

        Начало включается, конец — нет (полуоткрытость, ADR-001).

        Example:
            >>> span = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10))
            >>> span.contains_point(datetime(2026, 7, 3, 9))
            True
            >>> span.contains_point(datetime(2026, 7, 3, 10))
            False
        """
        return self.start <= t < self.end

    def abuts(self, other: Span[Any]) -> bool:
        """Вернуть ``True``, если интервалы **стыкуются без пересечения** (§17.5).

        Стык — это ровно совпадение конца одного с началом другого
        (``self.end == other.start`` или ``other.end == self.start``): отношения
        Аллена ``MEETS``/``MET_BY``. В силу полуоткрытости стык и пересечение
        взаимоисключающи. Симметрично.

        Example:
            >>> a = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10))
            >>> b = Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 11))
            >>> a.abuts(b)
            True
            >>> a.overlaps(b)
            False
        """
        return self.end == other.start or other.end == self.start

    def intersection(self, other: Span[Any]) -> Span[None] | None:
        """Вернуть общий кусок как ``Span[None]`` или ``None``, если пересечения нет.

        Пересечение — ``[max(start), min(end))``. Метаданные отбрасываются (``None``):
        чьи ``data`` унаследовать, неопределимо. Для смежных/непересекающихся →
        ``None`` (§17.7). Коммутативно: ``a.intersection(b) == b.intersection(a)``.

        Example:
            >>> a = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 11), "standup")
            >>> b = Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 12), "review")
            >>> a.intersection(b).duration
            datetime.timedelta(seconds=3600)
            >>> a.intersection(Span(datetime(2026, 7, 3, 11), datetime(2026, 7, 3, 12))) is None
            True
        """
        start = max(self.start, other.start)
        end = min(self.end, other.end)
        if start < end:
            return Span(start, end)
        return None

    def with_data(self, data: U) -> Span[U]:
        """Вернуть копию span'а с новыми метаданными ``data`` типа ``U`` (§7.1).

        Границы ``start``/``end`` сохраняются, исходный ``Span`` не мутирует
        (иммутабельность, ADR-002). Тип результата — ``Span[U]``: метод типобезопасно
        меняет параметр метаданных (``Span[str]`` → ``Span[dict]`` и т. п.).

        Example:
            >>> span = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10), "standup")
            >>> span.with_data("review").data
            'review'
            >>> span.data  # исходный span неизменён
            'standup'
        """
        return Span(self.start, self.end, data)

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
