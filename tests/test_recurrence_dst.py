"""DST и семантика окна ``within`` в ``expand`` — настенное время через переходы (Э6 Task 21).

Спецификация: docs/spec/chronoset-v1.md §9, §10, §10.3, §18 №13, §12.2.

``expand`` разворачивает в зоне ``dtstart`` по **настенному** времени: «09:00 ежедневно»
сохраняет настенные 09:00 через **весенний** и **осенний** переход Europe/Amsterdam
(2026-03-29 и 2026-10-25), а смещение меняется само (CET↔CEST). Конец вхождения —
``end = start + duration`` настенной арифметикой в зоне события: настенная длительность
всегда ровно ``duration``, но у вхождения, **пересекающего** переход, абсолютная
длительность отличается (§10.3).

Здесь же — семантика окна ``within`` **по пересечению** (§9, §18 №13): вхождение,
начавшееся до окна и заканчивающееся внутри него, **включается**; у rrule берутся старты
в ``[within_start − duration, within_end)``; вхождения по границам **не** обрезаются.

Весь модуль помечен ``recurrence`` (требует extra); ``importorskip`` делает сбор
безопасным без dateutil (для core-only-прогона CI).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from chronoset.recurrence import expand

# Без python-dateutil — пропуск всего модуля при сборе (не ошибка): защищает core-only.
pytest.importorskip("dateutil.rrule")

pytestmark = pytest.mark.recurrence

AMS = ZoneInfo("Europe/Amsterdam")
UTC = timezone.utc

# Настенные смещения Амстердама: зима — CET (+01:00), лето — CEST (+02:00).
CET = timedelta(hours=1)
CEST = timedelta(hours=2)

# Переходы 2026 (последнее воскресенье марта/октября): весной 02:00→03:00, осенью 03:00→02:00.
SPRING_FORWARD = datetime(2026, 3, 29, tzinfo=AMS)
AUTUMN_BACK = datetime(2026, 10, 25, tzinfo=AMS)


# ── настенное время сохраняется через переход, смещение меняется само (§10 п.3) ──


def test_expand_daily_preserves_wall_clock_across_spring_forward() -> None:
    """«09:00 ежедневно» держит настенные 09:00 через весенний переход; CET→CEST (§10).

    Окно ``[27 марта, 31 марта)`` охватывает переход 2026-03-29. Все четыре вхождения —
    настенные 09:00, но смещение до перехода ``+01:00`` (CET), после — ``+02:00`` (CEST):
    настенное время неизменно, DST учтён самим ``zoneinfo``.
    """
    s = expand(
        "FREQ=DAILY",
        dtstart=datetime(2026, 3, 27, 9, tzinfo=AMS),
        duration=timedelta(hours=1),
        within=(datetime(2026, 3, 27, tzinfo=AMS), datetime(2026, 3, 31, tzinfo=AMS)),
    )
    assert [sp.start.day for sp in s] == [27, 28, 29, 30]
    # Настенные 09:00–10:00 у всех — переход их не сдвигает.
    assert all(sp.start.hour == 9 and sp.end.hour == 10 for sp in s)
    # Смещение переключается ровно на дне перехода.
    assert [sp.start.utcoffset() for sp in s] == [CET, CET, CEST, CEST]


def test_expand_daily_preserves_wall_clock_across_autumn_back() -> None:
    """«09:00 ежедневно» держит настенные 09:00 через осенний переход; CEST→CET (§10).

    Окно ``[23 окт, 27 окт)`` охватывает переход 2026-10-25. Настенное 09:00 неизменно, а
    смещение падает ``+02:00`` (CEST) → ``+01:00`` (CET) на дне перехода.
    """
    s = expand(
        "FREQ=DAILY",
        dtstart=datetime(2026, 10, 23, 9, tzinfo=AMS),
        duration=timedelta(hours=1),
        within=(datetime(2026, 10, 23, tzinfo=AMS), datetime(2026, 10, 27, tzinfo=AMS)),
    )
    assert [sp.start.day for sp in s] == [23, 24, 25, 26]
    assert all(sp.start.hour == 9 and sp.end.hour == 10 for sp in s)
    assert [sp.start.utcoffset() for sp in s] == [CEST, CEST, CET, CET]


# ── вхождение, пересекающее переход: настенная длительность = duration, абсолютная ≠ (§10.3) ──


def test_occurrence_straddling_spring_keeps_wall_duration_not_absolute() -> None:
    """Старт 01:30, ``duration=2h`` на весеннем переходе: настенно 2ч, абсолютно 1ч (§10.3).

    Весной 02:00→03:00 «съедает» час: настенно 01:30→03:30 = 2ч (``span.duration``), но
    абсолютно (в UTC) — лишь 1ч. Смещение старта ``+01:00`` (CET), конца ``+02:00`` (CEST).
    Зафиксированное поведение — настенная арифметика ``start + duration`` в зоне события.
    """
    s = expand(
        "FREQ=DAILY;COUNT=1",
        dtstart=datetime(2026, 3, 29, 1, 30, tzinfo=AMS),
        duration=timedelta(hours=2),
    )
    sp = s[0]
    assert sp.start.strftime("%H:%M") == "01:30"
    assert sp.end.strftime("%H:%M") == "03:30"
    assert sp.start.utcoffset() == CET
    assert sp.end.utcoffset() == CEST
    # Настенная длительность — ровно duration (одинаковый tzinfo → вычитание настенных полей).
    assert sp.duration == timedelta(hours=2)
    # Абсолютная — на час короче: переход поглотил настенный час.
    absolute = sp.end.astimezone(UTC) - sp.start.astimezone(UTC)
    assert absolute == timedelta(hours=1)


def test_occurrence_straddling_autumn_keeps_wall_duration_not_absolute() -> None:
    """Старт 01:30, ``duration=2h`` на осеннем переходе: настенно 2ч, абсолютно 3ч (§10.3).

    Осенью 03:00→02:00 «повторяет» час: настенно 01:30→03:30 = 2ч, но абсолютно — 3ч
    (зеркально весне). Смещение старта ``+02:00`` (CEST), конца ``+01:00`` (CET).
    """
    s = expand(
        "FREQ=DAILY;COUNT=1",
        dtstart=datetime(2026, 10, 25, 1, 30, tzinfo=AMS),
        duration=timedelta(hours=2),
    )
    sp = s[0]
    assert sp.start.utcoffset() == CEST
    assert sp.end.utcoffset() == CET
    assert sp.duration == timedelta(hours=2)  # настенная длительность неизменна
    absolute = sp.end.astimezone(UTC) - sp.start.astimezone(UTC)
    assert absolute == timedelta(hours=3)  # абсолютная — на час длиннее


def test_expand_within_across_dst_yields_schedule_with_mixed_offsets() -> None:
    """Окно через переход даёт валидный ``Schedule`` со смешанными смещениями (§10, §17.6).

    Внутри ``Schedule`` единообразие требуется по awareness (все aware), а **не** по
    смещению: у всех вхождений один ``tzinfo`` (``AMS``), но настенно вычисленные смещения
    различаются CET/CEST — это допустимо (разные смещения одной зоны, §17.6).
    """
    s = expand(
        "FREQ=DAILY",
        dtstart=datetime(2026, 3, 27, 9, tzinfo=AMS),
        duration=timedelta(hours=1),
        within=(datetime(2026, 3, 27, tzinfo=AMS), datetime(2026, 3, 31, tzinfo=AMS)),
    )
    offsets = {sp.start.utcoffset() for sp in s}
    assert offsets == {CET, CEST}  # оба смещения сосуществуют в одном Schedule
    assert s.bounds() is not None  # расписание валидно, границы вычисляются


# ── семантика окна within — по пересечению интервала вхождения (§9, §18 №13) ─────


def test_within_includes_occurrence_started_before_window() -> None:
    """Вхождение, начатое **до** окна и кончающееся внутри, — включается (пересечение, §9).

    Дневное 09:00–11:00 (2ч); окно стартует в день 2 в 10:00. Вхождение дня 2 стартует в
    09:00 (до окна), но кончается в 11:00 (внутри) — попадает по семантике пересечения, а не
    «по старту». Реализация берёт старты в ``[within_start − duration, within_end)`` (§18 №13).
    """
    s = expand(
        "FREQ=DAILY",
        dtstart=datetime(2026, 1, 1, 9),
        duration=timedelta(hours=2),
        within=(datetime(2026, 1, 2, 10), datetime(2026, 1, 4, 0)),
    )
    # День 2 попал, хотя стартовал (09:00) до окна (10:00); дни 2 и 3 внутри.
    assert [sp.start.day for sp in s] == [2, 3]
    assert s[0].start == datetime(2026, 1, 2, 9)  # старт до окна сохранён, не сдвинут


def test_within_excludes_occurrence_ending_exactly_at_window_start() -> None:
    """Стык на нижней границе не считается пересечением (полуоткрытость, §9, ADR-001).

    Вхождение дня 1 (09:00–10:00) кончается ровно в ``within_start`` (10:00) — пересечения
    нет, отбрасывается; дни 2–3 внутри окна остаются.
    """
    s = expand(
        "FREQ=DAILY;COUNT=3",
        dtstart=datetime(2026, 1, 1, 9),
        duration=timedelta(hours=1),
        within=(datetime(2026, 1, 1, 10), datetime(2026, 1, 4, 0)),
    )
    assert [sp.start.day for sp in s] == [2, 3]


def test_within_does_not_clip_occurrences_at_boundaries() -> None:
    """Вхождения по границам окна **не** обрезаются — полная ``duration`` сохраняется (§9).

    Опция ``clip`` отложена в V1.x: вхождение, начавшееся до окна, остаётся полным
    интервалом ``[start, start + duration)`` — граница окна его не укорачивает.
    """
    within_start = datetime(2026, 1, 2, 10)
    s = expand(
        "FREQ=DAILY",
        dtstart=datetime(2026, 1, 1, 9),
        duration=timedelta(hours=2),
        within=(within_start, datetime(2026, 1, 4, 0)),
    )
    first = s[0]
    assert first.start == datetime(2026, 1, 2, 9)  # не подрезан до within_start
    assert first.start < within_start < first.end  # интервал реально перекрывает границу
    assert first.duration == timedelta(hours=2)  # полная длительность сохранена
