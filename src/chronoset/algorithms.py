"""Sweep-line анализ ``Schedule``: ``conflicts`` (пересекающиеся пары) и ``is_conflict_free``.

Модуль — «алгебра-проекция» над отсортированным хранилищем ``Schedule`` (ADR-004/007):
сам ``Schedule`` хранит span'ы как мультимножество, а анализ конфликтов и (на Э4)
занятости вынесен в отдельные операции. Все функции принимают последовательность span'ов,
**уже отсортированную по ключу ``(start, end)``** (инвариант хранения ``Schedule``, §17.4),
и опираются на этот порядок — так заметающая прямая работает без повторной сортировки и без
квадратичного перебора пар (ADR-007).

``conflicts`` перечисляет все пары положительно пересекающихся вхождений (полуоткрытость
ADR-001: смежные ``[09,10)``/``[10,11)`` **не** конфликтуют, §17.5); порядок внутри пары —
раньше по ``(start, end)``, затем второй (§17.7). ``is_conflict_free`` отвечает, есть ли хоть
одно пересечение, за один линейный проход с ранним выходом.

``busy`` сливает занятость: пересекающиеся **и смежные** (contiguous) интервалы схлопываются
в единый непрерывный блок (§17.7) тем же заметающим проходом. Без reducer'а метаданные
отбрасываются у **всех** блоков (``Schedule[None]``); с reducer'ом слитые комбинируются, а
одиночные сохраняют свои (§18 №10).

``free_slots`` возвращает **дополнение** занятости внутри окна ``within``: промежутки
``[within_start, within_end)``, не покрытые ни одним блоком ``busy`` (границы блоков
обрезаются по окну, §17.7). Порог ``min_duration`` **включителен** — окна короче порога
отбрасываются, ровно в порог сохраняются. Вместе с занятостью они дают партицию границ
``free_slots ∪ (busy ∩ within) = within`` при ``min_duration=None`` (§12.1).

Спецификация: docs/spec/chronoset-v1.md §7.2, §6 (ADR-007), §17.5, §17.7, §18 №10, §12.1.
"""

from __future__ import annotations

from functools import reduce
from typing import TYPE_CHECKING, Any, overload

from typing_extensions import TypeVar

from chronoset.span import Span

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import datetime, timedelta

# Дженерик по метаданным — как у ``Span``/``Schedule`` (PEP 696, ADR-010): ``conflicts``
# возвращает пары исходных span'ов, сохраняя их тип ``T``.
T = TypeVar("T", default=None)


def conflicts(spans: Sequence[Span[T]]) -> list[tuple[Span[T], Span[T]]]:
    """Вернуть все пары **положительно пересекающихся** span'ов (заметающая прямая, ADR-007).

    ``spans`` обязаны быть отсортированы по ключу ``(start, end)`` (инвариант хранения
    ``Schedule``, §17.4). Для каждого span'а ``earlier`` просматриваются идущие за ним
    ``later`` до первого, чьё начало не раньше конца ``earlier`` (``later.start >=
    earlier.end``): в силу сортировки по началу все последующие начинаются ещё позже и тоже
    не пересекаются — поэтому просмотр обрывается (``break``). Всё, что просмотрено до
    обрыва, пересекается с ``earlier`` положительно (полуоткрытость, ADR-001): из сортировки
    ``earlier.start <= later.start < earlier.end`` и ``earlier.start < later.end``.

    Каждая пара упорядочена «раньше по ``(start, end)``, затем второй» (§17.7): ``earlier``
    предшествует ``later`` в порядке хранения. Span не сравнивается сам с собой (внутренний
    цикл идёт по **последующим** вхождениям), но два **разных** равных вхождения
    (мультимножество, ADR-004) конфликтуют. Список пар детерминирован — упорядочен по
    ``earlier`` (внешний проход), затем по ``later`` (внутренний), что фиксирует вывод для
    golden-тестов.

    Сложность — O(n log n + k), где ``k`` — число конфликтующих пар: сортировка уже оплачена
    при конструировании ``Schedule``, а сам проход линеен по входу плюс выходу (каждая
    просмотренная не-обрывающая позиция становится парой). Квадратичного перебора пар нет
    (ADR-007); ``k`` неизбежно квадратично лишь тогда, когда столько пар и пересекается.

    Args:
        spans: span'ы, отсортированные по ``(start, end)`` (хранилище ``Schedule``).

    Returns:
        Пары ``(earlier, later)`` пересекающихся span'ов в порядке ``(earlier, later)``.

    Examples:
        >>> from datetime import datetime
        >>> from chronoset import Span
        >>> from chronoset.algorithms import conflicts
        >>> standup = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10), "standup")
        >>> review = Span(datetime(2026, 7, 3, 9, 30), datetime(2026, 7, 3, 11), "review")
        >>> [(a.data, b.data) for a, b in conflicts([standup, review])]
        [('standup', 'review')]
    """
    pairs: list[tuple[Span[T], Span[T]]] = []
    total = len(spans)
    for i in range(total):
        earlier = spans[i]
        for j in range(i + 1, total):
            later = spans[j]
            if later.start >= earlier.end:
                # Сортировка по началу: дальше начала только позже — пересечений больше нет.
                break
            pairs.append((earlier, later))
    return pairs


def is_conflict_free(spans: Sequence[Span[Any]]) -> bool:
    """Вернуть ``True``, если среди ``spans`` нет ни одного пересечения (§7.2, §12.1).

    ``spans`` обязаны быть отсортированы по ``(start, end)`` (инвариант хранения
    ``Schedule``, §17.4). Проход линейный с ранним выходом: достаточно сверять начало
    очередного span'а лишь с концом **непосредственно предыдущего**. Пока пересечений не
    встречено, просмотренный префикс бесконфликтен, а в такой отсортированной по началу
    последовательности концы строго возрастают — значит предыдущий span имеет максимальный
    конец. Если очередное начало раньше него (``span.start < previous.end``) — это
    пересечение (полуоткрытость: смежность ``start == previous.end`` пересечением не
    считается, ADR-001); иначе span не пересекает ни одного из ранее просмотренных.

    Для ``Schedule`` с ``policy=FORBID`` результат всегда ``True`` по построению (инвариант
    ADR-009), но функция ни на что не полагается и проверяет состав напрямую — это делает её
    независимой от политики (§12.1). Сложность — O(n).

    Args:
        spans: span'ы, отсортированные по ``(start, end)`` (хранилище ``Schedule``).

    Returns:
        ``True`` ⟺ никакие два вхождения не пересекаются положительно.

    Examples:
        >>> from datetime import datetime
        >>> from chronoset import Span
        >>> from chronoset.algorithms import is_conflict_free
        >>> a = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10))
        >>> b = Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 11))
        >>> is_conflict_free([a, b])  # смежные — не конфликтуют
        True
        >>> late = Span(datetime(2026, 7, 3, 9, 30), datetime(2026, 7, 3, 11))
        >>> is_conflict_free([a, late])
        False
    """
    previous: Span[Any] | None = None
    for span in spans:
        if previous is not None and span.start < previous.end:
            return False
        previous = span
    return True


def _merge_block(
    members: list[Span[T]],
    end: datetime,
    data_reducer: Callable[[T, T], T] | None,
) -> Span[Any]:
    """Свернуть один блок занятости (список слитых span'ов) в единый ``Span`` (§18 №10).

    ``members`` — вхождения одного блока в порядке хранения ``(start, end)``, поэтому
    ``members[0].start`` — минимальное начало блока; ``end`` — накопленный максимум концов
    (не обязательно конец последнего члена: широкий ранний span ``[09,12)`` объемлет
    поздний узкий ``[10,11)``). Метаданные:

    - **без reducer'а** (``data_reducer is None``) → ``Span[None]``: ``data`` отброшены у
      **всех** блоков, и слитых, и одиночных;
    - **с reducer'ом** → ``Span[T]``: ``data`` членов сворачиваются слева
      :func:`functools.reduce`. Блок из одного члена возвращает своё ``data`` без вызова
      reducer'а — так одиночные сохраняют собственные метаданные (§18 №10).
    """
    start = members[0].start
    if data_reducer is None:
        return Span(start, end)
    return Span(start, end, reduce(data_reducer, [member.data for member in members]))


@overload
def busy(spans: Sequence[Span[Any]], data_reducer: None = None) -> list[Span[None]]: ...


@overload
def busy(spans: Sequence[Span[T]], data_reducer: Callable[[T, T], T]) -> list[Span[T]]: ...


def busy(
    spans: Sequence[Span[T]],
    data_reducer: Callable[[T, T], T] | None = None,
) -> list[Span[T]] | list[Span[None]]:
    """Слить занятость в непересекающиеся блоки заметающей прямой (§7.2, §17.7, §18 №10).

    ``spans`` обязаны быть отсортированы по ключу ``(start, end)`` (инвариант хранения
    ``Schedule``, §17.4). Один линейный проход накапливает текущий блок ``[start, end)`` как
    список членов и бегущий максимум концов ``end``. Очередной span **вливается** в блок, если
    его начало не позже накопленного конца (``span.start <= end``): строгое ``<`` — это
    пересечение, равенство ``==`` — **смежность** (``[09,10)``/``[10,11)``). Оба схлопываются в
    единый блок — ключевое отличие ``busy`` от ``conflicts``, где смежность пересечением не
    считается (полуоткрытость, ADR-001, §17.7). Иначе (``span.start > end``, между блоками есть
    зазор) текущий блок закрывается и начинается новый.

    Условие вливания сверяется именно с **максимумом** концов, а не с концом предыдущего члена:
    span, вложенный в уже открытый широкий блок, продолжает его, а не открывает новый. Поэтому
    результат бесконфликтен и блоки разделены строго положительными зазорами (``next.start >
    prev.end``) — отсюда идемпотентность ``busy(busy(s)) == busy(s)`` (повторный проход сливать
    уже нечего) и ``busy(s).is_conflict_free() is True`` (§12.1).

    Метаданные блока задаёт :func:`_merge_block`: без reducer'а — ``None`` у всех, с reducer'ом
    — свёртка слитых и сохранение одиночных (§18 №10). Тип результата отражают перегрузки:
    ``busy(spans)`` → ``list[Span[None]]``, ``busy(spans, reducer)`` → ``list[Span[T]]``.

    Сложность — O(n log n) с уже оплаченной при конструировании ``Schedule`` сортировкой; сам
    проход линеен (ADR-007), без квадратичного перебора.

    Args:
        spans: span'ы, отсортированные по ``(start, end)`` (хранилище ``Schedule``).
        data_reducer: бинарная свёртка ``data`` слитых блоков; ``None`` отбрасывает метаданные.

    Returns:
        Блоки занятости в порядке ``(start, end)``, непересекающиеся и с зазорами между собой.

    Examples:
        >>> from datetime import datetime
        >>> from chronoset import Span
        >>> from chronoset.algorithms import busy
        >>> overlapping = Span(datetime(2026, 7, 3, 9, 30), datetime(2026, 7, 3, 11), "review")
        >>> standup = Span(datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 10), "standup")
        >>> [(b.start.hour, b.end.hour, b.data) for b in busy([standup, overlapping])]
        [(9, 11, None)]
    """
    blocks: list[Span[Any]] = []
    current: tuple[list[Span[T]], datetime] | None = None
    for span in spans:
        if current is not None and span.start <= current[1]:
            members, end = current
            members.append(span)
            current = (members, max(end, span.end))
        else:
            if current is not None:
                members, end = current
                blocks.append(_merge_block(members, end, data_reducer))
            current = ([span], span.end)
    if current is not None:
        members, end = current
        blocks.append(_merge_block(members, end, data_reducer))
    return blocks


def free_slots(
    spans: Sequence[Span[Any]],
    within: tuple[datetime, datetime],
    min_duration: timedelta | None = None,
) -> list[Span[None]]:
    """Вернуть свободные окна внутри ``within`` — дополнение занятости (§7.2, §17.7, §12.1).

    Свободное окно — промежуток внутри ``within = [within_start, within_end)``, не покрытый
    ни одним блоком занятости. Занятость берётся у :func:`busy`: пересекающиеся **и смежные**
    интервалы уже слиты в непересекающиеся блоки с зазорами, поэтому смежные ``[09,10)`` и
    ``[10,11)`` дают единый занятый блок и **не** порождают ложного нулевого зазора на стыке.

    Один линейный проход по блокам занятости ведёт ``cursor`` — правую границу уже покрытой
    части окна (старт — ``within_start``). Каждый блок **обрезается по окну**
    (``[max(start, within_start), min(end, within_end))``, §17.7); блоки, не пересекающие окно
    после обрезки, пропускаются. Если обрезанный блок начинается правее курсора — промежуток
    ``[cursor, occupied_start)`` свободен; затем курсор сдвигается за конец блока. После всех
    блоков остаток ``[cursor, within_end)`` (если положителен) — последнее свободное окно. Все
    окна лежат строго внутри ``within`` (обрезка по границам) и попарно не пересекаются.

    Порог ``min_duration`` **включителен** (§17.7): окно сохраняется ⟺ его длительность
    ``>= min_duration``; ``None`` не отбрасывает ничего. При ``min_duration=None`` окна и
    обрезанная занятость дают **партицию** ``within``: ``free_slots ∪ (busy ∩ within) = within``
    без взаимных пересечений (§12.1). Вырожденное окно (``within_start >= within_end``) → ``[]``.

    Метаданные отброшены (``Span[None]``): свободное время «ничьё», как и в
    :meth:`Span.intersection`. ``spans`` обязаны быть отсортированы по ``(start, end)``
    (инвариант хранения ``Schedule``, §17.4); сложность — O(n log n) с уже оплаченной
    при конструировании ``Schedule`` сортировкой (ADR-007), сам проход линеен.

    Args:
        spans: span'ы, отсортированные по ``(start, end)`` (хранилище ``Schedule``).
        within: окно поиска ``[within_start, within_end)``.
        min_duration: включительный порог длины окна; ``None`` — без фильтра.

    Returns:
        Свободные окна ``Span[None]`` в порядке ``(start, end)`` — непересекающиеся, внутри окна.

    Examples:
        >>> from datetime import datetime
        >>> from chronoset import Span
        >>> from chronoset.algorithms import free_slots
        >>> meeting = Span(datetime(2026, 7, 3, 10), datetime(2026, 7, 3, 11), "sync")
        >>> within = (datetime(2026, 7, 3, 9), datetime(2026, 7, 3, 12))
        >>> [(f.start.hour, f.end.hour) for f in free_slots([meeting], within)]
        [(9, 10), (11, 12)]
    """
    within_start, within_end = within
    slots: list[Span[None]] = []
    cursor = within_start
    for block in busy(spans):
        occupied_start = max(block.start, within_start)
        occupied_end = min(block.end, within_end)
        if occupied_start >= occupied_end:
            # Блок не пересекает окно (целиком вне ``within`` либо обнулился обрезкой).
            continue
        if cursor < occupied_start:
            slots.append(Span(cursor, occupied_start))
        cursor = max(cursor, occupied_end)
    if cursor < within_end:
        slots.append(Span(cursor, within_end))
    if min_duration is not None:
        slots = [slot for slot in slots if slot.duration >= min_duration]
    return slots
