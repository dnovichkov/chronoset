# Исключения

Единая доменная иерархия с корнем `ChronosetError`: любую ошибку библиотеки можно
поймать одним `except ChronosetError`, сохраняя точечную обработку подтипов (модуль
`chronoset.exceptions`, §11).

::: chronoset.exceptions
    options:
      members:
        - ChronosetError
        - InvalidSpanError
        - TimezoneMismatchError
        - ConflictError
        - RecurrenceError
