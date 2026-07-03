"""Smoke-тест каркаса Э0: пакет импортируется и версия зафиксирована.

Спецификация: docs/spec/chronoset-v1.md §16.2 Э0 («import chronoset работает»).
"""

import chronoset


def test_import_chronoset() -> None:
    """Пакет импортируется и публичный фасад наполнен (не пустой namespace)."""
    assert "Span" in chronoset.__all__
    assert hasattr(chronoset, "Schedule")


def test_version_is_pinned() -> None:
    """Версия пакета зафиксирована на стартовом релизе 0.1.0 (SemVer, §13)."""
    assert chronoset.__version__ == "0.1.0"
