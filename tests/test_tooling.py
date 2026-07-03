"""Тест-заглушка инфраструктуры Э0: раннер, Hypothesis и coverage видят пакет.

Спецификация: docs/spec/chronoset-v1.md §12 (pytest + Hypothesis), §12.5 (coverage).

Реального поведения ядра ещё нет (Task 2 [Э0]); задача теста — подтвердить, что
property-раннер запускается, а плагин покрытия действительно инструментирует
импортированный пакет ``chronoset``.
"""

from hypothesis import given
from hypothesis import strategies as st

import chronoset


@given(value=st.integers())
def test_package_visible_under_hypothesis(value: int) -> None:
    """Раннер Hypothesis исполняет тело на каждом входе, а плагин coverage видит пакет.

    Значимая проверка — доступность версии пакета при каждом из многих сгенерированных
    ``@given`` вызовов; сам вход (``value``) не важен — важно, что тело прогоняется.
    """
    assert chronoset.__version__ == "0.1.0"
