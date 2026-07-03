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
``Schedule``. Политика конфликтов (:class:`ConflictPolicy`, свойство ``policy``,
предикат ``can_add``) фиксируется при создании и неизменна: в режиме ``FORBID``
пересечения во входных данных отклоняются :class:`ConflictError` уже при
конструировании (ADR-009), а ``can_add`` отвечает, поместится ли слот без пересечения.
Запросы (``at``/``overlapping``, Task 14) добавляются в следующей задаче Э3.

Спецификация: docs/spec/chronoset-v1.md §7.2, §4, §6 (ADR-004/005/009), §11, §17.4,
§17.6, §10.
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, Generic

from typing_extensions import TypeVar

from chronoset.exceptions import ConflictError, TimezoneMismatchError
from chronoset.span import Span, _is_aware

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence
    from datetime import datetime
    from typing import Any

# PEP 696: умолчание ``None`` даёт вывод ``Schedule() -> Schedule[None]`` под
# mypy --strict, симметрично ``Span`` (ADR-010).
T = TypeVar("T", default=None)


class ConflictPolicy(Enum):
    """Режим ``Schedule`` по отношению к пересечениям (ADR-009, §7.2).

    ``ALLOW`` (по умолчанию) — пересечения разрешены: расписание остаётся
    мультимножеством (ADR-004), перекрытия — нормальное состояние (§1, §4). ``FORBID``
    — бесконфликтное расписание: пересечения невозможны по построению, конструирование
    или добавление пересекающегося слота отклоняется :class:`ConflictError`. Смежные
    ``[09,10)``/``[10,11)`` не пересекаются (полуоткрытость, ADR-001), поэтому в
    ``FORBID`` допустимы.

    Политика фиксируется при создании и неизменна: все трансформации сохраняют её
    (иммутабельность, ADR-002). ``FORBID`` — осознанный opt-in для неделимого ресурса
    (переговорка, станок), а не умолчание, так как библиотека домен-независима.
    Значения строковые — для сериализации (`§8`) и читаемости.

    Attributes:
        ALLOW: пересечения разрешены (мультимножество) — значение по умолчанию.
        FORBID: пересекающийся слот отклоняется; расписание бесконфликтно.

    Example:
        >>> ConflictPolicy.ALLOW.value
        'allow'
        >>> ConflictPolicy.FORBID.value
        'forbid'
    """

    ALLOW = "allow"
    FORBID = "forbid"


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


def _require_conflict_free(spans: Sequence[Span[Any]]) -> None:
    """Проверить отсутствие пересечений в отсортированных span'ах; иначе ошибка (ADR-009).

    Вызывается только при ``policy=FORBID`` и **после** сортировки по ``(start, end)``.
    Один линейный проход достаточен и полон, и достаточно сверяться лишь с
    **непосредственно предыдущим** span'ом: проход бросает на первом же пересечении,
    поэтому любой уже пройденный префикс бесконфликтен, а в бесконфликтной
    отсортированной по началу последовательности концы строго возрастают — значит
    предыдущий span всегда имеет максимальный конец. Если он «торчит» правее начала
    очередного (``span.start < previous.end``) — пересечение (полуоткрытость: смежность
    ``start == previous.end`` пересечением не считается, ADR-001); если нет — очередной
    span не пересекается ни с одним из ранее просмотренных. Это заметающая прямая за
    O(n), без перебора пар (ADR-007); полный ``conflicts()`` — отдельная операция на Э4.

    Порядок сторон в :class:`ConflictError` задаётся сортировкой: предыдущий span —
    ``existing`` («уже в расписании»), очередной — ``incoming`` (отклоняемый), что
    согласуется с семантикой добавления (:meth:`Schedule.can_add`/``with_span``).

    Raises:
        ConflictError: найдена пара пересекающихся span'ов.
    """
    previous: Span[Any] | None = None
    for span in spans:
        if previous is not None and span.start < previous.end:
            raise ConflictError(incoming=span, existing=previous)
        previous = span


class Schedule(Generic[T]):
    """Иммутабельная коллекция-мультимножество ``Span[T]``, отсортированная по ``(start, end)``.

    Перекрытия и дубли сохраняются (ADR-004); порядок — по ключу ``(start, end)``,
    ничьи — стабильно по добавлению (§17.4). Все span'ы единообразны по awareness
    (§17.6). Дженерик — по типу метаданных ``T`` (умолчание ``None``, PEP 696).
    Политика конфликтов (:class:`ConflictPolicy`) фиксируется при создании: в режиме
    ``FORBID`` пересечения во входных данных отклоняются (ADR-009).

    Args:
        spans: исходные интервалы; материализуются и сортируются при создании.
        policy: режим конфликтов; по умолчанию :attr:`ConflictPolicy.ALLOW`.

    Raises:
        TimezoneMismatchError: смешение naive и aware span'ов (§17.6).
        ConflictError: ``policy=FORBID`` и во входных данных есть пересечение (ADR-009).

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

    __slots__ = ("_policy", "_spans")

    # Хранилище — неизменяемый кортеж (иммутабельность структурна, ADR-002).
    # Аннотации-объявления: реальных класс-атрибутов нет (значения — в __slots__).
    _spans: tuple[Span[T], ...]
    _policy: ConflictPolicy

    def __init__(
        self,
        spans: Iterable[Span[T]] = (),
        *,
        policy: ConflictPolicy = ConflictPolicy.ALLOW,
    ) -> None:
        """Материализовать, проверить tz/политику и отсортировать span'ы по ``(start, end)``.

        Проверка awareness — **до** сортировки: ключ сравнения содержит ``datetime``,
        и смешение naive/aware дало бы «голый» ``TypeError`` вместо
        :class:`TimezoneMismatchError` (§17.6). Сортировка Python стабильна, поэтому
        равные ``(start, end)`` сохраняют порядок добавления (§17.4). Инвариант
        ``FORBID`` (нет пересечений) проверяется **после** сортировки — обходу нужен
        порядок по ``(start, end)`` (ADR-009).
        """
        materialized = list(spans)
        _require_uniform_awareness(materialized)
        self._policy = policy
        self._spans = tuple(sorted(materialized, key=lambda span: (span.start, span.end)))
        if policy is ConflictPolicy.FORBID:
            _require_conflict_free(self._spans)

    @property
    def policy(self) -> ConflictPolicy:
        """Политика конфликтов расписания — неизменна с момента создания (ADR-009).

        Example:
            >>> from chronoset import ConflictPolicy, Schedule
            >>> Schedule().policy
            <ConflictPolicy.ALLOW: 'allow'>
        """
        return self._policy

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

    def can_add(self, span: Span[T]) -> bool:
        """Вернуть ``True``, если ``span`` можно добавить, не нарушив политику (ADR-009).

        В режиме ``ALLOW`` — всегда ``True``: пересечения разрешены (мультимножество),
        новый span лишь увеличивает кратность. В режиме ``FORBID`` — ``True`` тогда и
        только тогда, когда ``span`` не пересекается ни с одним из уже присутствующих
        (смежные допускаются, полуоткрытость ADR-001). Метод чист — расписание не
        меняется — и служит предикатом к ``with_span`` (Task 13): ``can_add(s)`` истинно
        ⟺ ``with_span(s)`` не бросит (§12.1).

        В ``ALLOW`` сравнения ``datetime`` не выполняются, поэтому ``True`` не зависит от
        awareness. В ``FORBID`` awareness ``span`` сверяется с режимом расписания
        (§17.6): иначе сравнение naive/aware дало бы «голый» ``TypeError``.

        Raises:
            TimezoneMismatchError: ``FORBID`` и awareness ``span`` не совпадает с режимом.

        Example:
            >>> from datetime import datetime
            >>> from chronoset import ConflictPolicy, Schedule, Span
            >>> room = Schedule(
            ...     [Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10), "standup")],
            ...     policy=ConflictPolicy.FORBID,
            ... )
            >>> room.can_add(Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 11)))
            True
            >>> room.can_add(Span(datetime(2026, 7, 3, 9, 30), datetime(2026, 7, 3, 10, 30)))
            False
        """
        if self._policy is ConflictPolicy.ALLOW:
            return True
        self._require_argument_awareness(span.start)
        return not any(span.overlaps(existing) for existing in self._spans)

    def _require_argument_awareness(self, moment: datetime) -> None:
        """Свериться, что awareness ``moment`` совпадает с режимом непустого расписания (§17.6).

        Превращает несовпадение awareness аргумента (запроса/добавления) с уже
        зафиксированным режимом расписания в доменный :class:`TimezoneMismatchError`
        вместо «голого» ``TypeError`` из сравнения naive/aware ``datetime``. Для пустого
        расписания режим ещё не зафиксирован — проверка пропускается (§17.6). Разные
        IANA-зоны среди aware допустимы: значима только awareness, не сама зона (§10).

        Raises:
            TimezoneMismatchError: awareness ``moment`` не совпадает с режимом расписания.
        """
        if not self._spans:
            return
        schedule_aware = _is_aware(self._spans[0].start)
        if _is_aware(moment) != schedule_aware:
            schedule_kind = "aware" if schedule_aware else "naive"
            moment_kind = "aware" if not schedule_aware else "naive"
            raise TimezoneMismatchError(
                "query/addition argument must match the schedule's timezone mode "
                f"(§17.6): schedule is {schedule_kind}, but got a {moment_kind} "
                f"datetime {moment!r}; different IANA zones among aware are allowed, "
                f"but naive and aware must not be combined"
            )
