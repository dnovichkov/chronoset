"""Иерархия исключений chronoset.

Единый корень — :class:`ChronosetError`; всё доменное наследуется от него, поэтому
пользовательский код может ловить любую ошибку библиотеки одним ``except
ChronosetError`` и при этом сохранять возможность точечной обработки подтипов.
Специализированные подтипы соответствуют инвариантам, проверяемым при создании
объектов (§11):

* :class:`InvalidSpanError` — нарушен инвариант ``end > start`` у ``Span``.
* :class:`TimezoneMismatchError` — смешение naive/aware времени (§17.6).
* :class:`ConflictError` — при ``policy=FORBID`` слот пересекается с существующим.
* :class:`RecurrenceError` — бесконечное RRULE без границы либо отсутствует dateutil.

Модуль — «лист» графа зависимостей: он намеренно не импортирует ``chronoset.span``,
иначе возник бы цикл ``span → exceptions → span`` (``span.py`` поднимает эти ошибки).

Спецификация: ``docs/spec/chronoset-v1.md`` §11.
"""


class ChronosetError(Exception):
    """Базовое исключение библиотеки; корень всей доменной иерархии (§11)."""


class InvalidSpanError(ChronosetError):
    """Нарушен инвариант интервала: ``end <= start`` (§11).

    ``Span`` полуоткрыт (``[start, end)``) и обязан иметь строго положительную
    длительность; вырожденные (``end == start``) и «обратные» (``end < start``)
    интервалы отвергаются при создании.
    """


class TimezoneMismatchError(ChronosetError):
    """Смешение naive и aware datetime (§11, §17.6).

    Возникает при попытке объединить времена разной awareness в одном ``Span`` или
    ``Schedule``, а также когда awareness аргумента запроса/добавления не совпадает
    с режимом расписания.
    """


class ConflictError(ChronosetError):
    """Слот пересекается с существующим при ``policy=FORBID`` (§11).

    Несёт ссылки на обе стороны конфликта, чтобы вызывающий код мог отреагировать
    (например, предложить другой слот).

    Attributes:
        incoming: отклонённый span — тот, что пытались добавить/сконструировать.
        existing: уже присутствующий span, с которым обнаружено пересечение.

    Note:
        На уровне исключения стороны хранятся как ``object``: модуль исключений —
        лист графа зависимостей и не импортирует ``chronoset.span`` (иначе возник бы
        цикл). Фактически это всегда ``Span``.
    """

    def __init__(self, incoming: object, existing: object) -> None:
        """Сохранить конфликтующие span'ы и собрать понятное сообщение с подсказкой."""
        self.incoming = incoming
        self.existing = existing
        super().__init__(
            f"span {incoming!r} conflicts with existing {existing!r} under "
            f"policy=FORBID; use policy=ALLOW to keep overlaps as a multiset, "
            f"or adjust the span bounds so they do not overlap"
        )


class RecurrenceError(ChronosetError):
    """Ошибка разворачивания повторений (§11, §9).

    Поднимается, когда правило бесконечно и не ограничено ни ``within``, ни
    ``count`` (материализация не завершилась бы), либо когда extra ``[recurrence]``
    не установлен (нет ``python-dateutil``) — с подсказкой
    ``pip install chronoset[recurrence]``.
    """
