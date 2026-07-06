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
трансформации (``with_span``/``with_spans``/``without``/``filter``) возвращают **новый**
``Schedule`` с той же политикой, не меняя исходный. ``with_span``/``with_spans`` —
«добавляющие»: в режиме ``FORBID`` пересечение отклоняется :class:`ConflictError`
(``with_spans`` — атомарно, всё-или-ничего), исходное расписание неизменно.
``without``/``filter`` — «вычитающие»: от политики не зависят (подмножество
бесконфликтного расписания бесконфликтно); ``without`` удаляет **все** равные вхождения
(§17.1, §18 №11), ``filter`` отбирает по предикату. Политика конфликтов
(:class:`ConflictPolicy`, свойство ``policy``, предикат ``can_add``) фиксируется при
создании и неизменна: в ``FORBID`` пересечения во входных данных отклоняются уже при
конструировании (ADR-009), а ``can_add`` отвечает, поместится ли слот без пересечения.

Равенство (``__eq__``) — по **мультимножеству** span'ов (независимо от порядка добавления)
**и** ``policy`` (§17.3); сравнение состава — без хеширования (группировка по ``(start, end)``,
затем ``==``), поэтому работает и при нехешируемых ``data``. Запросы ``at`` (все span'ы,
содержащие точку) и ``overlapping`` (пересекающие диапазон) сужают кандидатов ``bisect``-ом
по началам (ADR-007) и, как и трансформации, сверяют awareness аргументов с режимом
расписания (§17.6). Анализ конфликтов (``conflicts``/``is_conflict_free``) и слияние
занятости (``busy``: сливает пересекающиеся **и** смежные блоки, метаданные — по §18 №10)
— заметающей прямой над отсортированным хранилищем (ADR-007, O(n log n)). Свободные окна
(``free_slots``) — **дополнение** занятости внутри окна ``within``: границы обрезаются по
окну, порог ``min_duration`` включителен (§17.7), метаданные отброшены (``Span[None]``).

Спецификация: docs/spec/chronoset-v1.md §7.2, §4, §6 (ADR-004/005/009), §11, §17.3, §17.4,
§17.6, §10.
"""

from __future__ import annotations

import bisect
from enum import Enum
from itertools import groupby
from typing import TYPE_CHECKING, Generic, overload

from typing_extensions import TypeVar

from chronoset import algorithms
from chronoset.exceptions import ConflictError, TimezoneMismatchError
from chronoset.span import Span, _is_aware

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Sequence
    from datetime import datetime, timedelta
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

    Examples:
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


def _span_start(span: Span[Any]) -> datetime:
    """Ключ ``bisect``-поиска кандидатов запросов — начало интервала (ADR-007).

    Хранилище отсортировано по ``(start, end)``, значит и по ``start`` (первый компонент
    ключа монотонен), поэтому по ``start`` корректно бинарно искать: span'ы, начавшиеся
    правее точки/окна, гарантированно не попадают в ответ. Уточняющий фильтр по концу —
    линейный (:meth:`Schedule.at`/:meth:`Schedule.overlapping`).
    """
    return span.start


def _start_end(span: Span[Any]) -> tuple[datetime, datetime]:
    """Ключ сортировки и группировки хранилища — ``(start, end)`` по возрастанию (§17.4)."""
    return (span.start, span.end)


def _multiset_equal(left: Sequence[Span[Any]], right: Sequence[Span[Any]]) -> bool:
    """Сравнить две последовательности span'ов как **мультимножества** через ``==`` (§17.3).

    Сравнение идёт **без хеширования**: каждый элемент ``left`` вычёркивает первое равное
    (по ``==``) вхождение из копии ``right``; расписания равны по составу, если вычеркнулось
    всё. Это O(k²) на группу, но применяется лишь к «ничьим» по ``(start, end)`` — обычно
    группа из одного элемента. Хеширование недопустимо: ``data`` бывает нехешируема (``dict``
    из acceptance-примера §7.4, §17.2), а :class:`Schedule` span'ы никогда не хеширует.

    Returns:
        ``True``, если ``left`` — перестановка-с-кратностями ``right`` по ``==``.
    """
    if len(left) != len(right):
        return False
    remaining: list[Span[Any]] = list(right)
    for item in left:
        for index, candidate in enumerate(remaining):
            if item == candidate:
                del remaining[index]
                break
        else:
            return False
    return True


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

    Examples:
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
        self._spans = tuple(sorted(materialized, key=_start_end))
        if policy is ConflictPolicy.FORBID:
            _require_conflict_free(self._spans)

    @property
    def policy(self) -> ConflictPolicy:
        """Политика конфликтов расписания — неизменна с момента создания (ADR-009).

        Examples:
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

        Examples:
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

    def __eq__(self, other: object) -> bool:
        """Вернуть ``True``, если совпадают **мультимножество** span'ов и ``policy`` (§17.3).

        Равенство — по составу с учётом кратностей и **независимо от порядка добавления**
        (порядок хранения канонизирует лишь ключ ``(start, end)``, но не «ничьи» по нему,
        §17.4), **плюс** политика конфликтов: учёт ``policy`` делает инвариант
        ``from_json(to_json(s)) == s`` корректным (политика сериализуется, §8, ADR-009).

        Состав сравнивается **без хеширования** span'ов: оба хранилища уже отсортированы по
        ``(start, end)``, поэтому равные ключи образуют смежные группы — их выделяет
        :func:`itertools.groupby`, а внутри группы (обычно из одного элемента) состав
        сверяется через ``==`` (:func:`_multiset_equal`). Так равенство работает и при
        нехешируемых ``data`` (``dict``, §17.2). Определение ``__eq__`` делает ``Schedule``
        нехешируемым (как ``list``) — это ожидаемо: расписание — коллекция, а не ключ.

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import ConflictPolicy, Schedule, Span
            >>> a = Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10), "x")
            >>> b = Span(dt(2026, 7, 3, 14), dt(2026, 7, 3, 15), "y")
            >>> Schedule([a, b]) == Schedule([b, a])  # порядок добавления не важен
            True
            >>> Schedule([a]) == Schedule([a], policy=ConflictPolicy.FORBID)  # policy важна
            False
        """
        if self is other:
            return True
        if not isinstance(other, Schedule):
            return NotImplemented
        if self._policy is not other._policy:
            return False
        if len(self._spans) != len(other._spans):
            return False
        self_groups = [(key, list(group)) for key, group in groupby(self._spans, key=_start_end)]
        other_groups = [(key, list(group)) for key, group in groupby(other._spans, key=_start_end)]
        if len(self_groups) != len(other_groups):
            return False
        return all(
            self_key == other_key and _multiset_equal(self_group, other_group)
            for (self_key, self_group), (other_key, other_group) in zip(
                self_groups, other_groups, strict=True
            )
        )

    def with_span(self, span: Span[T]) -> Schedule[T]:
        """Вернуть новый ``Schedule`` с добавленным ``span`` и той же политикой (§7.2).

        Исходное расписание не мутирует (иммутабельность, ADR-002): результат — отдельный
        экземпляр, span встаёт на своё место в порядке ``(start, end)`` (§17.4). В режиме
        ``FORBID`` пересечение с любым уже присутствующим span'ом отклоняется
        :class:`ConflictError` — добавляемый span здесь всегда ``incoming``, найденный
        существующий — ``existing`` (семантика добавления, а не сортировки); исходный
        ``Schedule`` при отклонении остаётся неизменным. В ``ALLOW`` пересечения допускаются
        (мультимножество, ADR-004). Предикат-двойник — :meth:`can_add`: в ``FORBID``
        ``can_add(span)`` истинно ⟺ ``with_span(span)`` не бросит (§12.1).

        Awareness ``span`` сверяется с режимом расписания (§17.6): несовпадение →
        :class:`TimezoneMismatchError`, а не «голый» ``TypeError``. Проверка на пересечение
        для ``FORBID`` явная (даёт корректный ``incoming``), после чего расписание
        пересобирается конструктором — он же ловит awareness в ``ALLOW`` и восстанавливает
        порядок хранения.

        Raises:
            ConflictError: ``policy=FORBID`` и ``span`` пересекает существующий (§11).
            TimezoneMismatchError: awareness ``span`` не совпадает с режимом (§17.6).

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import ConflictPolicy, Schedule, Span
            >>> room = Schedule(
            ...     [Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10), "standup")],
            ...     policy=ConflictPolicy.FORBID,
            ... )
            >>> updated = room.with_span(Span(dt(2026, 7, 3, 10), dt(2026, 7, 3, 11), "sync"))
            >>> [sp.data for sp in updated]
            ['standup', 'sync']
            >>> len(room)  # исходное расписание неизменно
            1
        """
        if self._policy is ConflictPolicy.FORBID:
            self._require_argument_awareness(span.start)
            for existing in self._spans:
                if span.overlaps(existing):
                    raise ConflictError(incoming=span, existing=existing)
        return Schedule([*self._spans, span], policy=self._policy)

    def with_spans(self, spans: Iterable[Span[T]]) -> Schedule[T]:
        """Вернуть новый ``Schedule`` с добавленным пакетом ``spans`` — «всё-или-ничего» (§7.2).

        Пакетный аналог :meth:`with_span`: та же политика, исходное расписание неизменно.
        В режиме ``FORBID`` действует **атомарно** — если хоть один добавляемый span
        пересекает существующий *или* другой span из того же пакета, отклоняется весь пакет
        (:class:`ConflictError`), и добавлено не будет ничего. Атомарность даётся тем, что
        расписание пересобирается конструктором из объединённого списка: проверка инварианта
        ``FORBID`` идёт по всему составу разом, а новый ``Schedule`` возвращается лишь при
        её успехе (§12.2). Awareness каждого span'а сверяется конструктором (§17.6).

        Raises:
            ConflictError: ``policy=FORBID`` и в объединении есть пересечение (§11).
            TimezoneMismatchError: awareness одного из ``spans`` не совпадает с режимом (§17.6).

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import Schedule, Span
            >>> base = Schedule([Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10), "a")])
            >>> more = base.with_spans([
            ...     Span(dt(2026, 7, 3, 11), dt(2026, 7, 3, 12), "b"),
            ...     Span(dt(2026, 7, 3, 13), dt(2026, 7, 3, 14), "c"),
            ... ])
            >>> [sp.data for sp in more]
            ['a', 'b', 'c']
        """
        return Schedule([*self._spans, *spans], policy=self._policy)

    def without(self, span: Span[T]) -> Schedule[T]:
        """Вернуть новый ``Schedule`` без **всех** вхождений, равных ``span`` (§17.1, §18 №11).

        Равенство — по ``(start, end, data)`` (контракт ``Span``, §17.1): удаляются все span'ы,
        для которых ``existing == span``, поэтому ``Schedule([a, a]).without(a)`` даёт пустое
        расписание. Удаление ровно одного вхождения, если понадобится, выражается через
        :meth:`filter`. Сравнение идёт через ``==`` **без хеширования**, значит работает и при
        нехешируемых ``data`` (``dict``, §17.2). От политики метод не зависит: подмножество
        бесконфликтного расписания заведомо бесконфликтно, так что ``FORBID`` при пересоздании
        не сработает (§12.2). Awareness аргумента не проверяется (§17.6 перечисляет лишь
        «добавляющие» трансформации и запросы): span иной awareness просто ничему не равен
        (``datetime`` сравниваются через ``==`` без ошибки) — ничего не удаляется.

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import Schedule, Span
            >>> a = Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10), "x")
            >>> len(Schedule([a, a]).without(a))  # удалены все равные
            0
        """
        return Schedule(
            [existing for existing in self._spans if existing != span],
            policy=self._policy,
        )

    def filter(self, predicate: Callable[[Span[T]], bool]) -> Schedule[T]:
        """Вернуть новый ``Schedule`` из span'ов, для которых ``predicate`` истинен (§7.2, §7.4).

        Запрос-подмножество по метаданным (или любому свойству span'а): например,
        ``filter(lambda sp: sp.data["team"] == "backend")``. Порядок хранения сохраняется,
        политика наследуется, исходное расписание неизменно (ADR-002). Как и :meth:`without`,
        от политики не зависит и не может нарушить ``FORBID`` — подмножество бесконфликтного
        расписания бесконфликтно.

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import Schedule, Span
            >>> s = Schedule([
            ...     Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10), {"team": "backend"}),
            ...     Span(dt(2026, 7, 3, 14), dt(2026, 7, 3, 15), {"team": "frontend"}),
            ... ])
            >>> backend = s.filter(lambda sp: sp.data["team"] == "backend")
            >>> [sp.data["team"] for sp in backend]
            ['backend']
        """
        return Schedule(
            [span for span in self._spans if predicate(span)],
            policy=self._policy,
        )

    def can_add(self, span: Span[T]) -> bool:
        """Вернуть ``True``, если ``span`` можно добавить, не нарушив политику (ADR-009).

        В режиме ``ALLOW`` — ``True`` для любого awareness-совместимого ``span``: пересечения
        разрешены (мультимножество), новый span лишь увеличивает кратность. В режиме
        ``FORBID`` — ``True`` тогда и только тогда, когда ``span`` не пересекается ни с одним
        из уже присутствующих (смежные допускаются, полуоткрытость ADR-001). Метод чист —
        расписание не меняется — и служит **честным** предикатом к :meth:`with_span`:
        ``can_add(s)`` истинно ⟺ ``with_span(s)`` не бросит (§12.1) — в **обоих** режимах.

        Awareness ``span`` сверяется с режимом расписания в **обоих** режимах (§17.6): иначе
        ``can_add`` возвращал бы ``True`` в ``ALLOW``, а последующий ``with_span`` бросал бы
        :class:`TimezoneMismatchError` при пересборке — предикат солгал бы. Поэтому сверка
        awareness идёт **до** ветвления по политике. Для пустого расписания режим ещё не
        зафиксирован — проверка пропускается (§17.6).

        Raises:
            TimezoneMismatchError: awareness ``span`` не совпадает с режимом расписания (§17.6).

        Examples:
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
        self._require_argument_awareness(span.start)
        if self._policy is ConflictPolicy.ALLOW:
            return True
        return not any(span.overlaps(existing) for existing in self._spans)

    def at(self, t: datetime) -> list[Span[T]]:
        """Вернуть **все** span'ы, содержащие точку ``t`` (``start <= t < end``), по порядку (§7.2).

        Полуоткрытость (ADR-001): начало включается, конец — нет, поэтому в момент стыка
        ``[09,10)``/``[10,11)`` точка ``10:00`` принадлежит только второму span'у. При
        перекрытии возвращаются **все** совпавшие (в acceptance-примере §7.4 ``at(09:45)``
        → и Standup, и Design review) — так конфликт виден как данные.

        Кандидаты сужаются :func:`bisect.bisect_right` по началам: span'ы с ``start > t``
        отсекаются за O(log n) (они заведомо не содержат ``t``), остаток фильтруется
        :meth:`Span.contains_point` — линейно лишь при сильном перекрытии (ADR-007).
        Awareness ``t`` сверяется с режимом расписания (§17.6): иначе сравнение naive/aware
        ``datetime`` дало бы «голый» ``TypeError``. Для пустого расписания режим не
        зафиксирован — проверка пропускается, результат пуст.

        Raises:
            TimezoneMismatchError: awareness ``t`` не совпадает с режимом расписания (§17.6).

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import Schedule, Span
            >>> s = Schedule([
            ...     Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10), "standup"),
            ...     Span(dt(2026, 7, 3, 9, 30), dt(2026, 7, 3, 11), "review"),
            ... ])
            >>> [sp.data for sp in s.at(dt(2026, 7, 3, 9, 45))]  # оба — конфликт виден
            ['standup', 'review']
            >>> [sp.data for sp in s.at(dt(2026, 7, 3, 10))]  # конец standup исключён
            ['review']
        """
        self._require_argument_awareness(t)
        candidate_stop = bisect.bisect_right(self._spans, t, key=_span_start)
        return [span for span in self._spans[:candidate_stop] if span.contains_point(t)]

    def overlapping(self, start: datetime, end: datetime) -> list[Span[T]]:
        """Вернуть span'ы, **пересекающие** диапазон ``[start, end)``, в порядке хранения (§7.2).

        Пересечение — положительное и полуоткрытое (ADR-001): span ``[s, e)`` попадает в
        ответ ⟺ ``s < end`` и ``start < e``. Смежные к границам диапазона (``e == start``
        или ``s == end``) **не** пересекают его и не возвращаются — как и в
        :meth:`Span.overlaps`.

        Кандидаты сужаются :func:`bisect.bisect_left` по началам: span'ы с ``start >= end``
        отсекаются за O(log n), остаток фильтруется по концу (``start < span.end``) —
        линейно лишь при сильном перекрытии (ADR-007). Awareness **обоих** аргументов
        сверяется с режимом расписания (§17.6): иначе сравнение naive/aware дало бы «голый»
        ``TypeError``. Диапазон трактуется как полуоткрытый ``[start, end)`` (штатно
        ``start < end``) и как аргумент запроса не обязан быть валидным ``Span``; условие
        попадания — ровно то же положительное пересечение, что у :meth:`Span.overlaps`.

        Raises:
            TimezoneMismatchError: awareness ``start`` или ``end`` не совпадает с режимом (§17.6).

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import Schedule, Span
            >>> s = Schedule([
            ...     Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10), "standup"),
            ...     Span(dt(2026, 7, 3, 9, 30), dt(2026, 7, 3, 11), "review"),
            ... ])
            >>> [sp.data for sp in s.overlapping(dt(2026, 7, 3, 10, 30), dt(2026, 7, 3, 12))]
            ['review']
            >>> s.overlapping(dt(2026, 7, 3, 11), dt(2026, 7, 3, 12))  # смежно к review
            []
        """
        self._require_argument_awareness(start)
        self._require_argument_awareness(end)
        candidate_stop = bisect.bisect_left(self._spans, end, key=_span_start)
        return [span for span in self._spans[:candidate_stop] if start < span.end]

    def conflicts(self) -> list[tuple[Span[T], Span[T]]]:
        """Вернуть все пары **пересекающихся** span'ов расписания (§7.2, ADR-007).

        Делегирует заметающей прямой :func:`chronoset.algorithms.conflicts` над
        отсортированным хранилищем (§17.4). Каждая пара — ``(earlier, later)``, раньше по
        ``(start, end)`` первым (§17.7); смежные интервалы не конфликтуют (полуоткрытость,
        ADR-001), а два **разных** равных вхождения — конфликтуют (мультимножество, ADR-004).
        Порядок пар детерминирован (по ``earlier``, затем ``later``), что фиксирует golden-вывод
        (§7.4). Сложность — O(n log n + k) по числу пар ``k``, без квадратичного перебора (ADR-007).

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import Schedule, Span
            >>> s = Schedule([
            ...     Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10), "standup"),
            ...     Span(dt(2026, 7, 3, 9, 30), dt(2026, 7, 3, 11), "review"),
            ...     Span(dt(2026, 7, 3, 14), dt(2026, 7, 3, 15), "1:1"),
            ... ])
            >>> [(a.data, b.data) for a, b in s.conflicts()]
            [('standup', 'review')]
        """
        return algorithms.conflicts(self._spans)

    def is_conflict_free(self) -> bool:
        """Вернуть ``True``, если в расписании нет ни одного пересечения (§7.2, §12.1).

        Делегирует линейной проверке :func:`chronoset.algorithms.is_conflict_free` над
        отсортированным хранилищем. Смежные интервалы пересечением не считаются
        (полуоткрытость, ADR-001). Для ``policy=FORBID`` результат всегда ``True`` по
        построению (инвариант ADR-009), но метод проверяет состав напрямую и от политики
        не зависит.

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import Schedule, Span
            >>> adjacent = Schedule([
            ...     Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10)),
            ...     Span(dt(2026, 7, 3, 10), dt(2026, 7, 3, 11)),
            ... ])
            >>> adjacent.is_conflict_free()  # смежные — бесконфликтно
            True
            >>> overlapping = Schedule([
            ...     Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 11)),
            ...     Span(dt(2026, 7, 3, 10), dt(2026, 7, 3, 12)),
            ... ])
            >>> overlapping.is_conflict_free()
            False
        """
        return algorithms.is_conflict_free(self._spans)

    @overload
    def busy(self, data_reducer: None = None) -> Schedule[None]: ...

    @overload
    def busy(self, data_reducer: Callable[[T, T], T]) -> Schedule[T]: ...

    def busy(self, data_reducer: Callable[[T, T], T] | None = None) -> Schedule[T] | Schedule[None]:
        """Вернуть занятость — непересекающиеся блоки времени — новым ``Schedule`` (§7.2, §18 №10).

        Проекция-слияние (§1): расписание-мультимножество схлопывается в блоки занятости.
        Делегирует заметающей прямой :func:`chronoset.algorithms.busy` над отсортированным
        хранилищем (§17.4): сливаются пересекающиеся **и смежные** (contiguous) интервалы —
        ``[09,10)`` и ``[10,11)`` дают единый блок ``[09,11)`` (§17.7), в отличие от
        :meth:`conflicts`, где смежность пересечением не считается (полуоткрытость, ADR-001).

        Метаданные (§18 №10):

        - **без reducer'а** → ``Schedule[None]``: ``data`` отброшены у **всех** блоков (и
          слитых, и одиночных) — «чьи ``data`` унаследовать» неопределимо, как и в
          :meth:`Span.intersection`;
        - **с reducer'ом** ``data_reducer(a, b) -> c`` → ``Schedule[T]``: у слитых блоков
          ``data`` сворачиваются reducer'ом слева, одиночные сохраняют своё (reducer к ним не
          применяется). Перегрузки выражают это в типах: ``s.busy()`` — ``Schedule[None]``,
          ``s.busy(reducer)`` — ``Schedule[T]``.

        ``policy`` результата **наследуется** от исходного расписания. Наследование безопасно
        и для ``FORBID``: блоки занятости не пересекаются по построению, поэтому инвариант
        ``FORBID`` (ADR-009) при пересборке не нарушается. Результат бесконфликтен
        (``busy(s).is_conflict_free() is True``) и идемпотентен (``busy(busy(s)) == busy(s)``):
        блоки разделены зазорами, повторному проходу сливать нечего (§12.1). Исходное
        расписание не мутирует (иммутабельность, ADR-002).

        Args:
            data_reducer: бинарная свёртка ``data`` слитых блоков; ``None`` отбрасывает
                метаданные у всех блоков.

        Returns:
            Новый ``Schedule`` блоков занятости: без reducer'а — ``Schedule[None]``, с
            reducer'ом — ``Schedule[T]``; ``policy`` — как у исходного.

        Examples:
            >>> from datetime import datetime as dt
            >>> from chronoset import Schedule, Span
            >>> s = Schedule([
            ...     Span(dt(2026, 7, 3, 9), dt(2026, 7, 3, 10), "standup"),
            ...     Span(dt(2026, 7, 3, 9, 30), dt(2026, 7, 3, 11), "review"),
            ...     Span(dt(2026, 7, 3, 14), dt(2026, 7, 3, 15), "1:1"),
            ... ])
            >>> [(b.start.hour, b.end.hour, b.data) for b in s.busy()]  # data отброшены
            [(9, 11, None), (14, 15, None)]
            >>> combine = lambda a, b: f"{a}+{b}"  # слитые комбинируются, одиночные — свои
            >>> [(b.start.hour, b.end.hour, b.data) for b in s.busy(combine)]
            [(9, 11, 'standup+review'), (14, 15, '1:1')]
        """
        if data_reducer is None:
            return Schedule(algorithms.busy(self._spans), policy=self._policy)
        return Schedule(algorithms.busy(self._spans, data_reducer), policy=self._policy)

    def free_slots(
        self,
        within: tuple[datetime, datetime],
        min_duration: timedelta | None = None,
    ) -> list[Span[None]]:
        """Вернуть свободные окна внутри ``within`` — дополнение занятости (§7.2, §7.4, §17.7).

        Проекция-дополнение к :meth:`busy` (§1): делегирует заметающей прямой
        :func:`chronoset.algorithms.free_slots` над отсортированным хранилищем (§17.4).
        Возвращает промежутки окна ``within = [within_start, within_end)``, не покрытые ни
        одним блоком занятости. Занятость сливает пересекающиеся **и смежные** интервалы,
        поэтому смежные брони не создают ложного зазора на стыке; границы блоков обрезаются
        по окну (§17.7). Порог ``min_duration`` **включителен** (длительность окна
        ``>= min_duration``); ``None`` не отбрасывает ничего. Свободное время «ничьё» —
        метаданные отброшены (``Span[None]``), как и в :meth:`Span.intersection`.

        При ``min_duration=None`` свободные окна и обрезанная занятость образуют партицию
        ``within`` (``free_slots ∪ (busy ∩ within) = within``, §12.1). Полностью занятое окно
        → ``[]``; пустое расписание → весь ``within`` одним окном. Awareness **обоих** концов
        ``within`` сверяется с режимом расписания (§17.6): несовпадение →
        :class:`TimezoneMismatchError`, а не «голый» ``TypeError`` из сравнения ``datetime``.
        Исходное расписание не мутирует (иммутабельность, ADR-002).

        Args:
            within: окно ``[within_start, within_end)``, в котором ищутся свободные промежутки.
            min_duration: включительный порог длины окна; ``None`` — без фильтра.

        Returns:
            Свободные окна ``Span[None]`` в порядке ``(start, end)`` — непересекающиеся, в окне.

        Raises:
            TimezoneMismatchError: awareness конца ``within`` не совпадает с режимом (§17.6).

        Examples:
            >>> from datetime import datetime as dt, timedelta
            >>> from chronoset import Schedule, Span
            >>> s = Schedule([
            ...     Span(dt(2026, 6, 8, 9), dt(2026, 6, 8, 10), "Standup"),
            ...     Span(dt(2026, 6, 8, 9, 30), dt(2026, 6, 8, 11), "Design review"),
            ...     Span(dt(2026, 6, 8, 14), dt(2026, 6, 8, 15), "1:1"),
            ... ])
            >>> window = (dt(2026, 6, 8, 9), dt(2026, 6, 8, 18))
            >>> [(f.start.hour, f.end.hour) for f in s.free_slots(window, timedelta(minutes=30))]
            [(11, 14), (15, 18)]
        """
        within_start, within_end = within
        self._require_argument_awareness(within_start)
        self._require_argument_awareness(within_end)
        return algorithms.free_slots(self._spans, within, min_duration)

    def to_json(
        self,
        *,
        data_encoder: Callable[[T], Any] | None = None,
        indent: int | None = None,
    ) -> str:
        """Сериализовать расписание в JSON-строку конверта ``{version, policy, spans}`` (§8).

        Делегирует :func:`chronoset.serialization.schedule_to_json`: пишет поле ``version``
        (маркер формата), сериализует ``policy`` (:class:`ConflictPolicy` — сохранение
        режима делает round-trip корректным по §17.3) и список span'ов в порядке хранения
        ``(start, end)`` (§17.4). ``start``/``end`` — ISO 8601 (со смещением для aware, без
        — для naive; awareness сохраняется). ``data`` обязана быть JSON-совместимой; для
        прочих типов передайте ``data_encoder``, кодирующий ``data`` в JSON-точное значение
        (парно к ``data_decoder`` из :meth:`from_json`, §8). ``indent`` пробрасывается в
        :func:`json.dumps` для «pretty»-вывода.

        Args:
            data_encoder: необязательный кодировщик не-JSON-точных ``data`` (§8).
            indent: отступ для форматированного вывода; ``None`` — компактно.

        Returns:
            JSON-строка вида ``{"version": 1, "policy": ..., "spans": [...]}`` (§8).

        Examples:
            >>> import json
            >>> from datetime import datetime as dt
            >>> from chronoset import Schedule, Span
            >>> s = Schedule([Span(dt(2026, 6, 8, 9), dt(2026, 6, 8, 10), {"label": "Standup"})])
            >>> parsed = json.loads(s.to_json())
            >>> parsed["version"], parsed["policy"]
            (1, 'allow')
            >>> Schedule.from_json(s.to_json()) == s  # round-trip без потерь
            True
        """
        # Ленивый импорт рвёт цикл schedule↔serialization: ``serialization`` тянет
        # ``Schedule`` на верхнем уровне, поэтому ``schedule`` импортирует его лишь в вызове.
        from chronoset.serialization import schedule_to_json

        return schedule_to_json(self, data_encoder, indent)

    @classmethod
    def from_json(cls, s: str, *, data_decoder: Callable[[Any], T] | None = None) -> Schedule[T]:
        """Восстановить ``Schedule`` из JSON-строки ``s`` (§8), обратный к :meth:`to_json`.

        Делегирует :func:`chronoset.serialization.schedule_from_json`: сверяет ``version``
        (несовпадение — включая отсутствие поля — → :class:`~chronoset.exceptions.ChronosetError`:
        читать незнакомый формат вслепую небезопасно), восстанавливает ``policy`` (при
        отсутствии поля — ``allow``, §8) и разбирает span'ы (:meth:`Span.from_dict`).
        Расписание **пересобирается конструктором**, поэтому его инварианты (единообразие
        awareness; при ``FORBID`` — отсутствие пересечений) проверяются и при десериализации.
        Инвариант round-trip: ``from_json(to_json(s)) == s`` (включая ``policy``, §17.3) для
        JSON-точных ``data`` либо при парных ``data_encoder``/``data_decoder`` (§8).

        Args:
            s: JSON-строка конверта (см. :meth:`to_json`).
            data_decoder: необязательный декодер ``data``, парный к ``data_encoder`` (§8).

        Returns:
            Восстановленный ``Schedule[T]`` с исходными span'ами и ``policy``.

        Raises:
            ChronosetError: строка не JSON, конверт не объект, ``version`` не поддержана
                (или отсутствует), ``policy`` неизвестна либо ``spans`` не массив — любой
                изъян формата (§8). Нарушение инвариантов восстановленным составом даёт
                более точные подтипы (``InvalidSpanError``/``TimezoneMismatchError``/
                ``ConflictError``), тоже наследники ``ChronosetError`` (§11).

        Examples:
            >>> from chronoset import ConflictPolicy, Schedule
            >>> restored = Schedule.from_json('{"version": 1, "policy": "forbid", "spans": []}')
            >>> restored.policy
            <ConflictPolicy.FORBID: 'forbid'>
            >>> len(restored)
            0
        """
        from chronoset.serialization import schedule_from_json

        return schedule_from_json(s, data_decoder)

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
