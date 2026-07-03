"""``Schedule[T]`` — иммутабельная коллекция-мультимножество ``Span[T]``.

Расписание хранит span'ы как **мультимножество** (ADR-004): перекрытия и полные
дубли сохраняются, ничего не сливается молча — так одновременно доступны идентичность
броней (метаданные, конфликты) и алгебра множеств (слияние — отдельная проекция
``busy()`` на Э4). Внутреннее хранилище — неизменяемый ``tuple``, отсортированный по
ключу ``(start, end)`` по возрастанию; при равных границах и разных ``data`` порядок —
**стабильно по добавлению** (§17.4), поскольку ``data`` в общем случае не сравнима.
Этот порядок определяет вывод ``__iter__`` (а на Э4 — ``conflicts``/``free_slots`` и
сериализацию).

Таймзоны единообразны по всему расписанию: либо все span'ы naive, либо все aware;
смешение → :class:`TimezoneMismatchError` (§17.6). Среди aware **разные IANA-зоны
допускаются** — сравнение идёт по абсолютному моменту (§10). Проверка выполняется
**до** сортировки: сравнение naive/aware ``datetime`` иначе бросило бы «голый»
``TypeError`` вместо доменной ошибки. У пустого расписания режим tz ещё не зафиксирован.

Иммутабельность (ADR-002) — структурная (``__slots__`` + отсутствие мутаторов):
трансформации (``with_span``/``without``/``filter``, Task 13) возвращают новый
``Schedule``. Политика конфликтов (``ConflictPolicy``/``policy``/``can_add``, Task 12)
и запросы (``at``/``overlapping``, Task 14) добавляются в следующих задачах Э3.

Спецификация: docs/spec/chronoset-v1.md §7.2, §4, §6 (ADR-004/005), §17.4, §17.6, §10.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Generic

from typing_extensions import TypeVar

from chronoset.exceptions import TimezoneMismatchError
from chronoset.span import Span, _is_aware

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence
    from datetime import datetime
    from typing import Any

# PEP 696: умолчание ``None`` даёт вывод ``Schedule() -> Schedule[None]`` под
# mypy --strict, симметрично ``Span`` (ADR-010).
T = TypeVar("T", default=None)


def _require_uniform_awareness(spans: Sequence[Span[Any]]) -> None:
    """Проверить единообразие awareness span'ов; иначе бросить ошибку (§17.6).

    Awareness span'а определяется его ``start`` (``Span`` гарантирует согласованность
    ``start``/``end``), поэтому достаточно свериться по одному полю. Пустая
    последовательность допустима — режим tz расписания ещё не зафиксирован.

    Raises:
        TimezoneMismatchError: часть span'ов naive, часть aware.
    """
    if not spans:
        return
    reference_aware = _is_aware(spans[0].start)
    for span in spans:
        if _is_aware(span.start) != reference_aware:
            reference_kind = "aware" if reference_aware else "naive"
            offending_kind = "naive" if reference_aware else "aware"
            raise TimezoneMismatchError(
                "schedule spans must be uniformly timezone-aware or naive (§17.6): "
                f"found a {offending_kind} span {span!r} mixed with {reference_kind} "
                f"spans; different IANA zones among aware spans are allowed, but "
                f"naive and aware must not be combined"
            )


class Schedule(Generic[T]):
    """Иммутабельная коллекция-мультимножество ``Span[T]``, отсортированная по ``(start, end)``.

    Перекрытия и дубли сохраняются (ADR-004); порядок — по ключу ``(start, end)``,
    ничьи — стабильно по добавлению (§17.4). Все span'ы единообразны по awareness
    (§17.6). Дженерик — по типу метаданных ``T`` (умолчание ``None``, PEP 696).

    Args:
        spans: исходные интервалы; материализуются и сортируются при создании.

    Raises:
        TimezoneMismatchError: смешение naive и aware span'ов (§17.6).

    Example:
        >>> from datetime import datetime
        >>> from chronoset import Schedule, Span
        >>> schedule = Schedule([
        ...     Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 11), "review"),
        ...     Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10), "standup"),
        ... ])
        >>> [sp.data for sp in schedule]
        ['standup', 'review']
        >>> len(schedule)
        2
        >>> schedule.bounds()
        (datetime.datetime(2026, 7, 3, 9, 0), datetime.datetime(2026, 7, 3, 11, 0))
    """

    __slots__ = ("_spans",)

    # Хранилище — неизменяемый кортеж (иммутабельность структурна, ADR-002).
    # Аннотация-объявление: реального класс-атрибута нет (значение — в __slots__).
    _spans: tuple[Span[T], ...]

    def __init__(self, spans: Iterable[Span[T]] = ()) -> None:
        """Материализовать, проверить tz и отсортировать span'ы по ``(start, end)``.

        Проверка awareness — **до** сортировки: ключ сравнения содержит ``datetime``,
        и смешение naive/aware дало бы «голый» ``TypeError`` вместо
        :class:`TimezoneMismatchError` (§17.6). Сортировка Python стабильна, поэтому
        равные ``(start, end)`` сохраняют порядок добавления (§17.4).
        """
        materialized = list(spans)
        _require_uniform_awareness(materialized)
        self._spans = tuple(sorted(materialized, key=lambda span: (span.start, span.end)))

    def __iter__(self) -> Iterator[Span[T]]:
        """Итерировать span'ы в порядке хранения ``(start, end)`` (§17.4)."""
        return iter(self._spans)

    def __len__(self) -> int:
        """Число span'ов с учётом кратности (мультимножество, ADR-004)."""
        return len(self._spans)

    def __getitem__(self, index: int) -> Span[T]:
        """Вернуть ``index``-й span в порядке хранения (семантика последовательности)."""
        return self._spans[index]

    def bounds(self) -> tuple[datetime, datetime] | None:
        """Вернуть ``(минимальный start, максимальный end)`` либо ``None`` для пустого (§7.2).

        Нижняя граница — ``start`` первого span'а (инвариант сортировки по
        ``(start, end)``). Верхняя — **максимум** по ``end``: интервал с самым поздним
        концом не обязан быть последним в порядке хранения (напр. ``[09,18)`` стоит
        раньше ``[10,11)``, но задаёт верхнюю границу).

        Example:
            >>> from datetime import datetime
            >>> from chronoset import Schedule, Span
            >>> Schedule().bounds() is None
            True
            >>> schedule = Schedule([
            ...     Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 18)),
            ...     Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 11)),
            ... ])
            >>> schedule.bounds()
            (datetime.datetime(2026, 7, 3, 9, 0), datetime.datetime(2026, 7, 3, 18, 0))
        """
        if not self._spans:
            return None
        earliest_start = self._spans[0].start
        latest_end = max(span.end for span in self._spans)
        return (earliest_start, latest_end)
