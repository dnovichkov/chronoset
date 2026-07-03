"""Отношения Аллена: перечисление ``AllenRelation`` (13 значений) и ``.inverse``.

Алгебра интервалов Аллена описывает **все** качественно различные способы, которыми
два интервала на прямой времени могут располагаться друг относительно друга. Для
полуоткрытых ``[start, end)`` их ровно 13, и они взаимоисключающи и полны: любая пара
интервалов находится в **ровно одном** отношении (property-инвариант §12.1 проверяется
в Task 10).

Здесь — только само перечисление и свойство :attr:`AllenRelation.inverse` («взгляд с
другой стороны»: ``A before B`` ⟺ ``B after A``). Вычисление отношения по геометрии —
:meth:`chronoset.span.Span.relation` — добавляется в Task 10 по таблице §17.5.

Спецификация: docs/spec/chronoset-v1.md §7.3, §17.5.
"""

from __future__ import annotations

from enum import Enum


class AllenRelation(Enum):
    """13 отношений Аллена для полуоткрытых интервалов ``[start, end)`` (§7.3).

    Значения — строковые (для сериализации и читаемости). Порядок членов —
    от ``BEFORE`` к ``AFTER`` «по нарастанию перекрытия» и **симметричен**: i-е с
    начала и i-е с конца взаимно обратны (``EQUALS`` — центр-палиндром), что делает
    структуру :attr:`inverse` наглядной.

    Attributes:
        BEFORE: ``A`` целиком раньше ``B`` с зазором (``a2 < b1``).
        MEETS: конец ``A`` совпадает с началом ``B`` (``a2 == b1``); стык без перекрытия.
        OVERLAPS: ``A`` начинается раньше и заканчивается внутри ``B``.
        STARTS: общий старт, ``A`` короче (``a1 == b1`` и ``a2 < b2``).
        DURING: ``A`` целиком внутри ``B`` (``a1 > b1`` и ``a2 < b2``).
        FINISHES: общий конец, ``A`` начинается позже (``a1 > b1`` и ``a2 == b2``).
        EQUALS: границы совпадают (``a1 == b1`` и ``a2 == b2``); обратно самому себе.
        FINISHED_BY: обратное к ``FINISHES``.
        CONTAINS: ``A`` целиком объемлет ``B``; обратное к ``DURING``.
        STARTED_BY: обратное к ``STARTS``.
        OVERLAPPED_BY: обратное к ``OVERLAPS``.
        MET_BY: обратное к ``MEETS``.
        AFTER: обратное к ``BEFORE``.

    Examples:
        >>> AllenRelation.BEFORE.inverse
        <AllenRelation.AFTER: 'after'>
        >>> AllenRelation.EQUALS.inverse is AllenRelation.EQUALS
        True
    """

    BEFORE = "before"
    MEETS = "meets"
    OVERLAPS = "overlaps"
    STARTS = "starts"
    DURING = "during"
    FINISHES = "finishes"
    EQUALS = "equals"
    FINISHED_BY = "finished_by"
    CONTAINS = "contains"
    STARTED_BY = "started_by"
    OVERLAPPED_BY = "overlapped_by"
    MET_BY = "met_by"
    AFTER = "after"

    @property
    def inverse(self) -> AllenRelation:
        """Вернуть обратное отношение: ``A.relation(B).inverse == B.relation(A)`` (§17.5).

        Инволютивно по построению (см. :data:`_INVERSE`): ``r.inverse.inverse == r``
        для всех 13 значений, а ``EQUALS`` — неподвижная точка.

        Examples:
            >>> AllenRelation.OVERLAPS.inverse
            <AllenRelation.OVERLAPPED_BY: 'overlapped_by'>
            >>> AllenRelation.DURING.inverse.inverse is AllenRelation.DURING
            True
        """
        return _INVERSE[self]


# Взаимно обратные пары (§17.5) — единственный источник истины. Полный словарь
# ``_INVERSE`` разворачивается из них в обе стороны, поэтому инволютивность
# ``r.inverse.inverse == r`` гарантируется **структурно**, а не ручной сверкой 13
# строк: каждая пара порождает ровно две записи (``EQUALS`` — одну, к себе).
_INVERSE_PAIRS: tuple[tuple[AllenRelation, AllenRelation], ...] = (
    (AllenRelation.BEFORE, AllenRelation.AFTER),
    (AllenRelation.MEETS, AllenRelation.MET_BY),
    (AllenRelation.OVERLAPS, AllenRelation.OVERLAPPED_BY),
    (AllenRelation.STARTS, AllenRelation.STARTED_BY),
    (AllenRelation.DURING, AllenRelation.CONTAINS),
    (AllenRelation.FINISHES, AllenRelation.FINISHED_BY),
    (AllenRelation.EQUALS, AllenRelation.EQUALS),
)

_INVERSE: dict[AllenRelation, AllenRelation] = dict(
    directed for left, right in _INVERSE_PAIRS for directed in ((left, right), (right, left))
)
