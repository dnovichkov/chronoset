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
§17.1–17.2). Отношения Аллена (``relation``) заданы таблицей §17.5. Сериализация
(``to_dict``/``from_dict``, §8) делегирует в :mod:`chronoset.serialization`
(ленивый импорт рвёт цикл): ISO 8601 со смещением для aware, без — для naive.

Спецификация: docs/spec/chronoset-v1.md §7.1, §4, §6 (ADR-001…003, ADR-010), §17.6.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Generic, cast

from typing_extensions import TypeVar

from chronoset.exceptions import InvalidSpanError, TimezoneMismatchError
from chronoset.relations import AllenRelation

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


def _cmp(left: datetime, right: datetime) -> int:
    """Трёхзначное сравнение моментов: ``-1`` / ``0`` / ``+1`` (замена ``cmp`` из Py2).

    Нужно, чтобы свести отношение Аллена при пересечении к паре знаков
    ``(начала, концы)`` — ключу :data:`_OVERLAP_RELATION`.
    """
    if left < right:
        return -1
    if left > right:
        return 1
    return 0


# Матрица отношений §17.5 для **положительно пересекающихся** интервалов: ключ —
# ``(знак(a1−b1), знак(a2−b2))``, значение — отношение ``A.relation(B)``. Ровно девять
# клеток, и это не совпадение: столько же отношений, для которых ``overlaps`` истинно,
# а при пересечении отношение полностью определяется взаимным порядком начал и концов.
# Четыре «краевых» отношения (BEFORE/MEETS/MET_BY/AFTER) сюда не попадают — они
# отсекаются проверками стыка раньше (см. :meth:`Span.relation`).
_OVERLAP_RELATION: dict[tuple[int, int], AllenRelation] = {
    (-1, -1): AllenRelation.OVERLAPS,
    (-1, 0): AllenRelation.FINISHED_BY,
    (-1, 1): AllenRelation.CONTAINS,
    (0, -1): AllenRelation.STARTS,
    (0, 0): AllenRelation.EQUALS,
    (0, 1): AllenRelation.STARTED_BY,
    (1, -1): AllenRelation.DURING,
    (1, 0): AllenRelation.FINISHES,
    (1, 1): AllenRelation.OVERLAPPED_BY,
}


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

    Examples:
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

        Examples:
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

        Examples:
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

        Examples:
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

        Examples:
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

    def relation(self, other: Span[Any]) -> AllenRelation:
        """Вернуть отношение Аллена ``self`` к ``other`` — ровно одно из 13 (§17.5).

        Для ``A = [a1, a2)`` и ``B = [b1, b2)`` результат вычисляется строго по таблице
        §17.5. Полуоткрытость (ADR-001) делает смежность **отдельным** отношением:
        ``[09,10)`` к ``[10,11)`` — это ``MEETS`` (стык), а не пересечение. Обратно
        ``other.relation(self)``: ``a.relation(b).inverse == b.relation(a)``.

        Четыре «краевых» отношения (``BEFORE``/``MEETS``/``MET_BY``/``AFTER``) — ровно
        те, при которых :meth:`overlaps` ложно; они отсекаются проверками стыка. Все
        остальные девять означают положительное пересечение и однозначно определяются
        знаками сравнения начал и концов (:data:`_OVERLAP_RELATION`).

        Examples:
            >>> a = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 11))
            >>> b = Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 12))
            >>> a.relation(b)
            <AllenRelation.OVERLAPS: 'overlaps'>
            >>> b.relation(a)
            <AllenRelation.OVERLAPPED_BY: 'overlapped_by'>
            >>> a.relation(Span(datetime(2026, 7, 3, 11), datetime(2026, 7, 3, 12)))
            <AllenRelation.MEETS: 'meets'>
        """
        # Непересекающиеся случаи (overlaps ложно) — по стыку концов/начал.
        if self.end < other.start:
            return AllenRelation.BEFORE
        if self.end == other.start:
            return AllenRelation.MEETS
        if self.start > other.end:
            return AllenRelation.AFTER
        if self.start == other.end:
            return AllenRelation.MET_BY
        # Здесь гарантировано положительное пересечение: отношение задаётся знаками
        # (start−start, end−end). Ключ всегда попадает в матрицу — все девять клеток
        # определены, поэтому лукап безопасен без запасной ветви.
        return _OVERLAP_RELATION[(_cmp(self.start, other.start), _cmp(self.end, other.end))]

    def with_data(self, data: U) -> Span[U]:
        """Вернуть копию span'а с новыми метаданными ``data`` типа ``U`` (§7.1).

        Границы ``start``/``end`` сохраняются, исходный ``Span`` не мутирует
        (иммутабельность, ADR-002). Тип результата — ``Span[U]``: метод типобезопасно
        меняет параметр метаданных (``Span[str]`` → ``Span[dict]`` и т. п.).

        Examples:
            >>> span = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10), "standup")
            >>> span.with_data("review").data
            'review'
            >>> span.data  # исходный span неизменён
            'standup'
        """
        return Span(self.start, self.end, data)

    def to_dict(self, data_encoder: Callable[[T], Any] | None = None) -> dict[str, Any]:
        """Сериализовать span в JSON-совместимый ``dict`` (§8).

        ``start``/``end`` пишутся как ISO 8601: со смещением для aware, без — для naive
        (awareness восстанавливается обратным :meth:`from_dict`). ``data`` попадает в
        словарь как есть — она обязана быть JSON-совместимой; для прочих типов передайте
        ``data_encoder``, кодирующий ``data`` в JSON-точное значение.

        Args:
            data_encoder: необязательный кодировщик не-JSON-точных ``data``.

        Returns:
            Словарь ``{"start", "end", "data"}`` (§8).

        Examples:
            >>> from datetime import datetime
            >>> span = Span(datetime(2026, 6, 8, 9), datetime(2026, 6, 8, 10), {"id": 7})
            >>> span.to_dict()
            {'start': '2026-06-08T09:00:00', 'end': '2026-06-08T10:00:00', 'data': {'id': 7}}
        """
        # Ленивый импорт рвёт цикл span↔serialization: ``serialization`` тянет ``Span``
        # на верхнем уровне, поэтому ``span`` не должен импортировать его при загрузке.
        from chronoset.serialization import span_to_dict

        return span_to_dict(self, data_encoder)

    @classmethod
    def from_dict(
        cls, d: dict[str, Any], data_decoder: Callable[[Any], T] | None = None
    ) -> Span[T]:
        """Восстановить span из ``dict`` (§8), обратный к :meth:`to_dict`.

        ``start``/``end`` парсятся из ISO 8601 (:func:`datetime.datetime.fromisoformat`),
        awareness сохраняется: строка со смещением → aware, без — naive. ``data`` берётся
        как есть (отсутствие ключа → ``None``); для не-JSON-точных типов передайте
        ``data_decoder``, парный к ``data_encoder`` из :meth:`to_dict`.

        Args:
            d: словарь ``{"start", "end", "data"}`` (см. :meth:`to_dict`).
            data_decoder: необязательный декодер ``data``.

        Returns:
            Восстановленный ``Span[T]``.

        Raises:
            ChronosetError: ``d`` не объект, нет ключа ``start``/``end`` или значение —
                не ISO 8601 (§8).
            InvalidSpanError: восстановленный интервал нарушает ``end > start`` (§11).
            TimezoneMismatchError: ``start``/``end`` различаются по awareness (§11, §17.6).

        Examples:
            >>> d = {"start": "2026-06-08T09:00:00+02:00",
            ...      "end": "2026-06-08T10:00:00+02:00", "data": {"label": "Standup"}}
            >>> restored = Span.from_dict(d)
            >>> restored.data
            {'label': 'Standup'}
            >>> restored.start.utcoffset()
            datetime.timedelta(seconds=7200)
        """
        from chronoset.serialization import span_from_dict

        return span_from_dict(d, data_decoder)
