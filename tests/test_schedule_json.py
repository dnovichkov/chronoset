"""Тесты сериализации ``Schedule.to_json``/``Schedule.from_json`` (Э5 Task 19).

Спецификация: docs/spec/chronoset-v1.md §7.2, §8, §17.3, §17.4, §12.1, §12.2.

Формат конверта (§8): ``{"version": 1, "policy": "allow"|"forbid", "spans": [...]}``.
``version`` фиксирует формат — при несовпадении (или отсутствии) ``from_json`` бросает
``ChronosetError`` (читать незнакомый формат вслепую небезопасно), в отличие от
«умолчательного» ``policy`` (при отсутствии — ``allow``). ``spans`` идут в порядке
хранения ``Schedule`` по ключу ``(start, end)`` (§17.4); каждый span — ISO 8601 (со
смещением для aware, без — для naive) плюс ``data`` (JSON-совместимая либо через
``data_encoder``/``data_decoder``, §8).

Инвариант round-trip (§12.1): ``from_json(to_json(s)) == s`` для JSON-точных ``data``
(``str``/числа/``bool``/``None``/``dict``/``list`` из них — **без** кортежей, ``datetime``,
``set``) либо при парных encoder/decoder; равенство включает совпадение ``policy`` (§17.3),
aware и naive, нехешируемые ``dict``-``data`` (§17.2).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from chronoset import (
    ChronosetError,
    ConflictError,
    ConflictPolicy,
    Schedule,
    Span,
    TimezoneMismatchError,
)

UTC = timezone.utc
# Фиксированное смещение +02:00 — как в примере §8: round-trip восстанавливает тот же
# инстант, поэтому равенство aware-span'ов точное, без DST-неоднозначности.
PLUS_TWO = timezone(timedelta(hours=2))


def _dt(hour: int, minute: int = 0) -> datetime:
    """Naive-``datetime`` фиксированного дня — краткая запись границ ``[H, H)``."""
    return datetime(2026, 6, 8, hour, minute)


def _aware(hour: int, minute: int = 0) -> datetime:
    """Aware-``datetime`` того же дня со смещением ``+02:00`` (пример §8)."""
    return datetime(2026, 6, 8, hour, minute, tzinfo=PLUS_TWO)


def _encode_tags(tags: set[str]) -> list[str]:
    """Кодировщик не-JSON-точных ``data``: ``set`` → отсортированный ``list``."""
    return sorted(tags)


def _decode_tags(raw: Any) -> set[str]:
    """Парный декодер: ``list`` → ``set`` (обратно к :func:`_encode_tags`)."""
    return set(raw)


# ── golden-формат конверта: version / policy / spans по (start, end) (§8, §17.4) ─


def test_to_json_golden_format() -> None:
    """Конверт §8 дословно: ``version=1``, ``policy``, ``spans[]`` с ISO 8601 и ``data``."""
    s = Schedule([Span(_aware(9), _aware(10), {"label": "Standup", "team": "backend"})])
    parsed = json.loads(s.to_json())
    assert parsed["version"] == 1
    assert parsed["policy"] == "allow"
    assert parsed["spans"] == [
        {
            "start": "2026-06-08T09:00:00+02:00",
            "end": "2026-06-08T10:00:00+02:00",
            "data": {"label": "Standup", "team": "backend"},
        }
    ]


def test_to_json_orders_spans_by_start_end() -> None:
    """``spans`` сериализуются в порядке хранения ``(start, end)``, а не добавления (§17.4)."""
    later = Span(_dt(14), _dt(15), "1:1")
    earlier = Span(_dt(9), _dt(10), "standup")
    parsed = json.loads(Schedule([later, earlier]).to_json())
    assert [sp["data"] for sp in parsed["spans"]] == ["standup", "1:1"]


def test_to_json_serializes_forbid_policy() -> None:
    """Режим ``FORBID`` сериализуется в поле ``policy`` (§8, §17.3)."""
    s = Schedule([Span(_dt(9), _dt(10))], policy=ConflictPolicy.FORBID)
    assert json.loads(s.to_json())["policy"] == "forbid"


def test_to_json_empty_schedule_has_empty_spans() -> None:
    """Пустое расписание → конверт с пустым ``spans`` (устойчивость краёв)."""
    parsed = json.loads(Schedule().to_json())
    assert parsed == {"version": 1, "policy": "allow", "spans": []}


def test_to_json_indent_pretty_prints() -> None:
    """``indent`` пробрасывается в ``json.dumps``: pretty-вывод той же семантики (§7.2)."""
    s = Schedule([Span(_dt(9), _dt(10), "x")])
    compact = s.to_json()
    pretty = s.to_json(indent=2)
    assert "\n" not in compact
    assert "\n" in pretty
    assert json.loads(pretty) == json.loads(compact)


# ── round-trip: policy, aware/naive, нехешируемые data, encoder/decoder (§8) ─────


def test_round_trip_preserves_forbid_policy() -> None:
    """round-trip сохраняет ``policy=FORBID`` (§17.3): восстановленный ``==`` исходному."""
    s = Schedule(
        [Span(_dt(9), _dt(10), "a"), Span(_dt(10), _dt(11), "b")],
        policy=ConflictPolicy.FORBID,
    )
    restored: Schedule[Any] = Schedule.from_json(s.to_json())
    assert restored == s
    assert restored.policy is ConflictPolicy.FORBID


def test_round_trip_non_hashable_dict_data() -> None:
    """round-trip нехешируемых ``dict``-``data`` (§17.2): равенство без хеширования span'ов."""
    s = Schedule(
        [
            Span(_dt(9), _dt(10), {"label": "Standup", "team": "backend"}),
            Span(_dt(14), _dt(15), {"label": "1:1", "team": "backend"}),
        ]
    )
    restored: Schedule[Any] = Schedule.from_json(s.to_json())
    assert restored == s


def test_round_trip_aware_schedule_preserves_offset() -> None:
    """round-trip aware-расписания: awareness и смещение сохраняются (§8)."""
    s = Schedule([Span(_aware(9), _aware(10), "x")])
    restored: Schedule[Any] = Schedule.from_json(s.to_json())
    assert restored == s
    assert restored[0].start.utcoffset() == timedelta(hours=2)


def test_round_trip_naive_schedule_stays_naive() -> None:
    """round-trip naive-расписания: «наивность» сохраняется (§8)."""
    s = Schedule([Span(_dt(9), _dt(10), "x")])
    restored: Schedule[Any] = Schedule.from_json(s.to_json())
    assert restored == s
    assert restored[0].start.tzinfo is None


def test_round_trip_named_zone_degrades_to_fixed_offset_but_stays_equal() -> None:
    """round-trip именованной IANA-зоны: инстант сохраняется, но зона → фиксированное смещение.

    Формат §8 — «ISO 8601 **со смещением**», а не IANA-ключ, поэтому `ZoneInfo` при
    round-trip сворачивается до `datetime.timezone` того же смещения. Инвариант §8
    `from_json(to_json(s)) == s` держится (равенство `datetime` — по абсолютному
    моменту), но идентичность зоны теряется. Наглядное следствие на span'е через
    весенний переход (Amsterdam 2026-03-29, CET→CEST): у исходного span'а оба конца
    несут **один** `tzinfo`, поэтому вычитание идёт по настенным компонентам и
    `duration == 2ч`; после round-trip концы получают **разные** фиксированные смещения
    (+01:00/+02:00), вычитание становится абсолютным и `duration == 1ч`. Тест фиксирует
    это осознанное поведение, чтобы «round-trip без потерь» из §8 читалось строго как
    «без потерь равенства по моменту», а не «сохранение зоны».
    """
    ams = ZoneInfo("Europe/Amsterdam")
    original = Span(
        datetime(2026, 3, 29, 1, 30, tzinfo=ams),
        datetime(2026, 3, 29, 3, 30, tzinfo=ams),
    )
    # Предусловие: span действительно пересекает переход (смещения концов различаются).
    assert original.start.utcoffset() != original.end.utcoffset()
    assert original.duration == timedelta(hours=2)  # настенная арифметика (один tzinfo)

    s = Schedule([original])
    restored: Schedule[Any] = Schedule.from_json(s.to_json())

    assert restored == s  # инвариант §8: равенство по моменту сохранено
    assert not isinstance(restored[0].start.tzinfo, ZoneInfo)  # зона свёрнута до смещения
    assert restored[0].start.utcoffset() == timedelta(hours=1)
    assert restored[0].end.utcoffset() == timedelta(hours=2)
    assert restored[0].duration == timedelta(hours=1)  # разные смещения → абсолютная


def test_round_trip_empty_schedule() -> None:
    """round-trip пустого расписания → пустое равное расписание."""
    s: Schedule[Any] = Schedule()
    restored: Schedule[Any] = Schedule.from_json(s.to_json())
    assert restored == s
    assert len(restored) == 0


def test_round_trip_multiset_with_overlaps() -> None:
    """round-trip мультимножества с пересечениями (ALLOW): состав и кратности сохраняются."""
    duplicate = Span(_dt(9), _dt(11), "review")
    s = Schedule([duplicate, Span(_dt(10), _dt(12), "sync"), duplicate])
    restored: Schedule[Any] = Schedule.from_json(s.to_json())
    assert restored == s
    assert len(restored) == 3


def test_round_trip_with_encoder_decoder_non_json_data() -> None:
    """Парные encoder/decoder дают round-trip не-JSON-точной ``data`` (``set``, §8)."""
    s = Schedule([Span(_dt(9), _dt(10), {"a", "b"})])
    text = s.to_json(data_encoder=_encode_tags)
    json.loads(text)  # промежуточный конверт уже JSON-совместим
    restored = Schedule.from_json(text, data_decoder=_decode_tags)
    assert restored == s


# ── границы: version / policy / инварианты при десериализации (§8, §11, §12.2) ───


def test_to_json_non_serializable_data_raises_chronoset_error() -> None:
    """Не-JSON-совместимая ``data`` без энкодера → доменный ``ChronosetError`` (§8, §11).

    Спека §8 относит JSON-точность ``data`` к ответственности вызывающего кода, но реакция
    должна быть доменной (§11): ``json.dumps`` бросает ``TypeError`` на ``set`` — заворачиваем.
    """
    schedule = Schedule([Span(_dt(9), _dt(10), {"a", "b"})])  # set — не JSON-совместима
    with pytest.raises(ChronosetError, match="not JSON-serializable"):
        schedule.to_json()


def test_to_json_non_serializable_data_ok_with_encoder() -> None:
    """С парным ``data_encoder`` та же ``set``-``data`` сериализуется без ошибки (§8)."""
    schedule = Schedule([Span(_dt(9), _dt(10), {"a", "b"})])
    result = schedule.to_json(data_encoder=_encode_tags)
    assert json.loads(result)["spans"][0]["data"] == ["a", "b"]


def test_from_json_unknown_version_raises() -> None:
    """Неизвестная ``version`` → понятная реакция ``ChronosetError`` (§8)."""
    with pytest.raises(ChronosetError):
        Schedule.from_json('{"version": 99, "policy": "allow", "spans": []}')


def test_from_json_missing_version_raises() -> None:
    """Отсутствие ``version`` трактуется как незнакомый формат → ``ChronosetError`` (§8)."""
    with pytest.raises(ChronosetError):
        Schedule.from_json('{"policy": "allow", "spans": []}')


def test_from_json_missing_policy_defaults_to_allow() -> None:
    """Отсутствие поля ``policy`` → режим ``allow`` (§8)."""
    restored: Schedule[Any] = Schedule.from_json('{"version": 1, "spans": []}')
    assert restored.policy is ConflictPolicy.ALLOW


def test_from_json_reconstructs_policy_forbid() -> None:
    """Поле ``policy="forbid"`` восстанавливает режим ``FORBID`` (§8, §17.3)."""
    restored: Schedule[Any] = Schedule.from_json('{"version": 1, "policy": "forbid", "spans": []}')
    assert restored.policy is ConflictPolicy.FORBID


def test_from_json_forbid_rejects_overlap_in_payload() -> None:
    """``FORBID`` из пересекающихся span'ов в конверте → ``ConflictError`` (конструктор, §11)."""
    payload = json.dumps(
        {
            "version": 1,
            "policy": "forbid",
            "spans": [
                {"start": "2026-06-08T09:00:00", "end": "2026-06-08T11:00:00", "data": None},
                {"start": "2026-06-08T10:00:00", "end": "2026-06-08T12:00:00", "data": None},
            ],
        }
    )
    with pytest.raises(ConflictError):
        Schedule.from_json(payload)


def test_from_json_enforces_tz_uniformity() -> None:
    """Смешение naive/aware span'ов в конверте → ``TimezoneMismatchError`` (§17.6)."""
    payload = json.dumps(
        {
            "version": 1,
            "policy": "allow",
            "spans": [
                {
                    "start": "2026-06-08T09:00:00+02:00",
                    "end": "2026-06-08T10:00:00+02:00",
                    "data": None,
                },
                {"start": "2026-06-08T11:00:00", "end": "2026-06-08T12:00:00", "data": None},
            ],
        }
    )
    with pytest.raises(TimezoneMismatchError):
        Schedule.from_json(payload)


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        ("not json at all", "строка не JSON"),
        ("[]", "конверт — массив, не объект"),
        ("5", "конверт — число, не объект"),
        ("null", "конверт — null, не объект"),
        ('"just a string"', "конверт — строка, не объект"),
        ('{"version": 1, "policy": "banana", "spans": []}', "неизвестная policy"),
        ('{"version": 1, "spans": 42}', "spans — не массив"),
        ('{"version": 1, "spans": ["notadict"]}', "элемент spans — не объект"),
        ('{"version": 1, "spans": [{"start": "2026-06-08T09:00:00"}]}', "нет ключа end"),
        (
            '{"version": 1, "spans": [{"start": "not-a-date", "end": "2026-06-08T10:00:00"}]}',
            "start — не ISO 8601",
        ),
    ],
)
def test_from_json_malformed_payload_raises_chronoset_error(payload: str, reason: str) -> None:
    """Любой изъян конверта → ``ChronosetError``, а не «голый» stdlib-эксепшн (§8, §11).

    Контракт §11 — ловить всё одним ``except ChronosetError``. Без валидации структуры
    ``json.loads(...).get(...)`` на не-объекте дал бы ``AttributeError``, битая ``policy`` —
    ``ValueError``, отсутствующий ключ span'а — ``KeyError``: все они минуют доменный
    контракт. Проверяем, что каждый случай (``reason``) заворачивается в ``ChronosetError``.
    """
    with pytest.raises(ChronosetError):
        Schedule.from_json(payload)


# ── property round-trip: JSON-точные data, обе политики, aware/naive (§12.1) ─────

# JSON-точные значения (§8): скаляры и вложенные ``dict``/``list`` из них — **без**
# кортежей, ``datetime``, ``set``. Часть значений (``dict``/``list``) нехешируема — это и
# проверяет round-trip нехешируемых ``data`` (§17.2). ``float`` — только конечные:
# ``NaN``/``Infinity`` не входят в строгий JSON.
_JSON_SCALARS = (
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text()
)
_JSON_EXACT_DATA = st.recursive(
    _JSON_SCALARS,
    lambda children: (
        st.lists(children, max_size=4) | st.dictionaries(st.text(), children, max_size=4)
    ),
    max_leaves=6,
)


@st.composite
def _conflict_free_schedules(draw: st.DrawFn) -> Schedule[Any]:
    """Стратегия бесконфликтных расписаний — валидна для обеих политик (§12.1).

    Span'ы строятся встык-с-зазором (каждый следующий начинается не раньше конца
    предыдущего), поэтому пересечений нет — расписание годится и для ``ALLOW``, и для
    ``FORBID``, что даёт property покрытие round-trip ``policy`` (§17.3). Awareness
    единообразна по всему расписанию (§17.6): все span'ы naive либо все в одной фиксированной
    зоне. ``data`` — JSON-точная, включая нехешируемые ``dict``/``list`` (§17.2).
    """
    tz = draw(st.sampled_from([None, UTC, PLUS_TWO]))
    policy = draw(st.sampled_from([ConflictPolicy.ALLOW, ConflictPolicy.FORBID]))
    count = draw(st.integers(min_value=0, max_value=5))
    cursor = draw(st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1)))
    spans: list[Span[Any]] = []
    for _ in range(count):
        gap = draw(st.timedeltas(min_value=timedelta(0), max_value=timedelta(days=2)))
        duration = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=1)))
        start = cursor + gap
        end = start + duration
        data = draw(_JSON_EXACT_DATA)
        aware_start = start if tz is None else start.replace(tzinfo=tz)
        aware_end = end if tz is None else end.replace(tzinfo=tz)
        spans.append(Span(aware_start, aware_end, data))
        cursor = end
    return Schedule(spans, policy=policy)


@st.composite
def _allow_schedules_with_overlaps(draw: st.DrawFn) -> Schedule[Any]:
    """Стратегия ``ALLOW``-расписаний с возможными пересечениями (мультимножество, §12.1).

    В отличие от :func:`_conflict_free_schedules`, span'ы независимы и могут перекрываться —
    проверяет round-trip состава-мультимножества (кратности, «ничьи» по ``(start, end)``).
    """
    tz = draw(st.sampled_from([None, UTC, PLUS_TWO]))
    count = draw(st.integers(min_value=0, max_value=5))
    spans: list[Span[Any]] = []
    for _ in range(count):
        base = draw(st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1)))
        duration = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=1)))
        data = draw(_JSON_EXACT_DATA)
        end = base + duration
        start = base if tz is None else base.replace(tzinfo=tz)
        aware_end = end if tz is None else end.replace(tzinfo=tz)
        spans.append(Span(start, aware_end, data))
    return Schedule(spans, policy=ConflictPolicy.ALLOW)


@given(schedule=_conflict_free_schedules())
def test_round_trip_property_conflict_free_both_policies(schedule: Schedule[Any]) -> None:
    """round-trip для JSON-точных ``data``, обеих политик, aware и naive (§12.1)."""
    restored: Schedule[Any] = Schedule.from_json(schedule.to_json())
    assert restored == schedule


@given(schedule=_allow_schedules_with_overlaps())
def test_round_trip_property_allow_with_overlaps(schedule: Schedule[Any]) -> None:
    """round-trip ``ALLOW``-мультимножества с пересечениями: состав и кратности точны (§12.1)."""
    restored: Schedule[Any] = Schedule.from_json(schedule.to_json())
    assert restored == schedule
