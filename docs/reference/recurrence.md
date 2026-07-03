# Повторения — `expand`

Обёртка над `dateutil.rrule`: превращает **точки** RRULE в **интервалы** `Span` с
длительностью и метаданными (модуль `chronoset.recurrence`, §9, ADR-006).

!!! note "Опциональный extra `[recurrence]`"
    Модуль импортируется без `python-dateutil`, но сама `expand` тянет `dateutil`
    **лениво**. Без установленного extra вызов поднимает `RecurrenceError` с
    подсказкой `pip install chronoset[recurrence]`. Ядро от dateutil не зависит
    вообще (§5). Обзор семантики окна `within` и DST — [страница «Повторения»](../recurrence.md).

::: chronoset.recurrence
    options:
      members:
        - expand
