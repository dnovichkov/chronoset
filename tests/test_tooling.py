"""Тест-заглушка инфраструктуры Э0: раннер, Hypothesis и coverage видят пакет.

Спецификация: docs/spec/chronoset-v1.md §12 (pytest + Hypothesis), §12.5 (coverage).

Реального поведения ядра ещё нет (Task 2 [Э0]); задача теста — подтвердить, что
property-раннер запускается, а плагин покрытия действительно инструментирует
импортированный пакет ``chronoset``.
"""

from hypothesis import given
from hypothesis import strategies as st

import chronoset


@given(st.integers())
def test_package_visible_under_hypothesis(value: int) -> None:
    """Пакет виден раннеру и Hypothesis при любом сгенерированном входе."""
    assert isinstance(value, int)
    assert chronoset.__version__ == "0.1.0"
