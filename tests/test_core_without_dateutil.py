"""Ядро без python-dateutil: core работает, recurrence даёт понятную ошибку (Э6 Task 21).

Спецификация: docs/spec/chronoset-v1.md §5, §9, §11, §6 (ADR-006).

Граница зависимостей (§5, ADR-006): ядро — ``span``/``schedule``/``algorithms``/
``relations``/``serialization``/``exceptions`` — это stdlib + ``typing_extensions``,
**без** ``python-dateutil``; dateutil — extra ``[recurrence]``, импортируется **лениво**
внутри :func:`~chronoset.recurrence.expand`. Отсутствие пакета симулируется подменой
``builtins.__import__`` (тест работает и там, где dateutil установлен — основной CI-job, —
и в job «core-only», где его нет).

Проверяется: (1) core полностью функционален без dateutil; (2) сам модуль
``chronoset.recurrence`` импортируется без dateutil (ленивый импорт — иначе
``--doctest-modules`` и core-only падали бы на сборе); (3) обращение к recurrence-слою
(вызов :func:`expand`) без dateutil даёт доменную :class:`RecurrenceError` с подсказкой
``pip install chronoset[recurrence]`` — не «голый» ``ImportError``.

Модуль **не** помечен ``recurrence`` и **не** использует ``importorskip``: он обязан
прогоняться в обоих job'ах — в основном (dateutil есть, блокируем монкипатчем) и в
core-only (dateutil нет).
"""

from __future__ import annotations

import builtins
import importlib
from datetime import datetime, timedelta

import pytest

from chronoset import (
    AllenRelation,
    ConflictPolicy,
    RecurrenceError,
    Schedule,
    Span,
)


def _block_dateutil(monkeypatch: pytest.MonkeyPatch) -> None:
    """Подменить ``builtins.__import__`` так, чтобы любой импорт ``dateutil`` падал.

    Симулирует отсутствие extra ``[recurrence]`` даже там, где пакет установлен: имена
    ``dateutil`` / ``dateutil.*`` → ``ImportError``, всё прочее — сквозь настоящий импорт.
    """
    real_import = builtins.__import__

    def _blocked(name: str, *args: object, **kwargs: object) -> object:
        if name == "dateutil" or name.startswith("dateutil."):
            raise ImportError("No module named 'dateutil'")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", _blocked)


def test_core_operations_work_without_dateutil(monkeypatch: pytest.MonkeyPatch) -> None:
    """Полный набор операций ядра работает при заблокированном dateutil (§5, ADR-006).

    Все семь операций (``relation``/``overlaps``/``conflicts``/``busy``/``free_slots``/
    ``at``/``overlapping``/``filter``) плюс JSON round-trip не касаются dateutil — под
    активной блокировкой они обязаны отработать без единого ``ImportError``.
    """
    _block_dateutil(monkeypatch)

    d9 = datetime(2026, 1, 1, 9)
    d10 = datetime(2026, 1, 1, 10)
    d11 = datetime(2026, 1, 1, 11)
    d12 = datetime(2026, 1, 1, 12)

    standup = Span(d9, d10, {"team": "backend"})
    review = Span(d9, d11, {"team": "frontend"})  # пересекается со standup
    lunch = Span(d11, d12, {"team": "backend"})

    # Span-геометрия и отношения Аллена (relations.py) — без dateutil.
    assert standup.overlaps(review) is True
    assert standup.relation(review) is AllenRelation.STARTS  # равный старт, standup короче
    assert review.relation(lunch) is AllenRelation.MEETS  # review кончается ровно в старте lunch

    sched = Schedule([standup, review, lunch])

    # conflicts / busy / free_slots (algorithms.py) — sweep-line, чистый stdlib.
    assert len(sched.conflicts()) == 1
    assert sched.busy().is_conflict_free() is True
    free = sched.free_slots((d9, d12))
    assert free == []  # [09,11) занято обоими, [11,12) — ланчем: свободного нет

    # Запросы at / overlapping / filter (schedule.py). Span с dict-data нехешируем
    # (§17.2), поэтому сравнение — упорядоченным списком по (start, end), не set'ом.
    assert sched.at(datetime(2026, 1, 1, 9, 30)) == [standup, review]
    assert len(sched.overlapping(d9, d10)) == 2
    assert list(sched.filter(lambda sp: sp.data["team"] == "backend")) == [standup, lunch]

    # JSON round-trip (serialization.py) — json из stdlib, dateutil не нужен.
    restored: Schedule[dict[str, str]] = Schedule.from_json(sched.to_json())
    assert restored == sched


def test_recurrence_module_imports_without_dateutil(monkeypatch: pytest.MonkeyPatch) -> None:
    """``chronoset.recurrence`` импортируется без dateutil — импорт ленивый (§5).

    ``importlib.reload`` пере-исполняет тело модуля при активной блокировке dateutil: у
    модуля **нет** dateutil на верхнем уровне (только в ``if TYPE_CHECKING`` и внутри
    ``expand``), поэтому импорт проходит. Это сознательное решение Task 20: иначе
    ``--doctest-modules`` и core-only-сбор CI падали бы при отсутствии extra.
    """
    _block_dateutil(monkeypatch)

    import chronoset.recurrence as rec

    reloaded = importlib.reload(rec)  # тело выполняется заново под блокировкой
    assert hasattr(reloaded, "expand")


def test_expand_without_dateutil_raises_recurrence_error_with_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Вызов ``expand`` без dateutil → ``RecurrenceError`` с подсказкой по установке (§5, §11).

    Ленивый импорт внутри ``expand`` под блокировкой падает ``ImportError``, который слой
    повторений превращает в доменную ошибку с подсказкой ``pip install
    chronoset[recurrence]`` — вызывающему видна причина, а не «голый» ``ImportError``.
    """
    _block_dateutil(monkeypatch)

    from chronoset.recurrence import expand

    with pytest.raises(RecurrenceError) as excinfo:
        expand(
            "FREQ=DAILY;COUNT=1",
            dtstart=datetime(2026, 1, 1, 9),
            duration=timedelta(hours=1),
            policy=ConflictPolicy.ALLOW,
        )
    assert "pip install chronoset[recurrence]" in str(excinfo.value)
