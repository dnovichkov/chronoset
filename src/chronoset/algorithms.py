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

Слияние занятости (``busy``) и свободные окна (``free_slots``) добавляются в этом же модуле
в задачах Э4 (Tasks 16–17).

Спецификация: docs/spec/chronoset-v1.md §7.2, §6 (ADR-007), §17.5, §17.7, §12.1.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from typing_extensions import TypeVar

if TYPE_CHECKING:
    from collections.abc import Sequence

    from chronoset.span import Span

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

    Example:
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

    Example:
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
