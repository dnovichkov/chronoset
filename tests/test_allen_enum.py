"""Тесты перечисления ``AllenRelation`` и свойства ``.inverse`` (Task 9 [Э2]).

Спецификация: docs/spec/chronoset-v1.md §7.3, §17.5.

Вычисление отношения по геометрии (``Span.relation``) — отдельная Task 10. Здесь
проверяется само перечисление: полнота (ровно 13 значений), строковые значения §7.3 и
таблица обратных отношений §17.5, включая инволютивность ``r.inverse.inverse == r``.
"""

from __future__ import annotations

import pytest

from chronoset import AllenRelation

# Пары взаимно обратных отношений продублированы из таблицы §17.5 **вручную** (а не
# импортированы из ``relations._INVERSE_PAIRS``), чтобы тест оставался независимой
# сверкой реализации со спецификацией, а не тавтологией «реализация == реализация».
_INVERSE_TABLE = [
    (AllenRelation.BEFORE, AllenRelation.AFTER),
    (AllenRelation.MEETS, AllenRelation.MET_BY),
    (AllenRelation.OVERLAPS, AllenRelation.OVERLAPPED_BY),
    (AllenRelation.STARTS, AllenRelation.STARTED_BY),
    (AllenRelation.DURING, AllenRelation.CONTAINS),
    (AllenRelation.FINISHES, AllenRelation.FINISHED_BY),
    (AllenRelation.EQUALS, AllenRelation.EQUALS),
]


# ── Полнота и значения перечисления (§7.3) ────────────────────────────────────


def test_allen_relation_has_13_members() -> None:
    """Отношений Аллена ровно 13 — полнота алгебры интервалов (§7.3)."""
    assert len(AllenRelation) == 13


def test_allen_relation_string_values() -> None:
    """Значения членов — snake_case-строки §7.3 (нужны для сериализации, §8)."""
    assert AllenRelation.BEFORE.value == "before"
    assert AllenRelation.OVERLAPPED_BY.value == "overlapped_by"
    assert AllenRelation.EQUALS.value == "equals"


# ── Таблица обратных отношений §17.5 (обе стороны + инволютивность) ────────────


@pytest.mark.parametrize(("relation", "expected"), _INVERSE_TABLE)
def test_inverse_forward(relation: AllenRelation, expected: AllenRelation) -> None:
    """Прямое направление §17.5: ``relation.inverse`` — ожидаемое обратное."""
    assert relation.inverse is expected


@pytest.mark.parametrize(("relation", "expected"), _INVERSE_TABLE)
def test_inverse_backward(relation: AllenRelation, expected: AllenRelation) -> None:
    """Обратное направление §17.5: обратное к ``expected`` — снова ``relation``."""
    assert expected.inverse is relation


def test_equals_is_self_inverse() -> None:
    """``EQUALS`` — неподвижная точка: обратно самому себе (§17.5)."""
    assert AllenRelation.EQUALS.inverse is AllenRelation.EQUALS


@pytest.mark.parametrize("relation", list(AllenRelation))
def test_inverse_is_involutive(relation: AllenRelation) -> None:
    """Инволютивность для всех 13: ``r.inverse.inverse == r`` (§17.5)."""
    assert relation.inverse.inverse is relation


def test_inverse_is_a_bijection_over_all_members() -> None:
    """``.inverse`` — перестановка 13 членов: множество обратных = множество членов."""
    inverses = {relation.inverse for relation in AllenRelation}
    assert inverses == set(AllenRelation)
