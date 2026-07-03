# Сериализация (JSON)

Round-trip `Span`/`Schedule` в JSON без потерь: ISO 8601 со смещением и без
(aware/naive сохраняются), конверт `{version, policy, spans}` (модуль
`chronoset.serialization`, §8).

Публичный доступ — через методы [`Span.to_dict`/`from_dict`](span.md) и
[`Schedule.to_json`/`from_json`](schedule.md); функции ниже — переиспользуемое ядро,
к которому они делегируют.

::: chronoset.serialization
    options:
      members:
        - span_to_dict
        - span_from_dict
        - schedule_to_json
        - schedule_from_json
        - SCHEDULE_VERSION
