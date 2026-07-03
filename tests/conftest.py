"""Общая pytest-конфигурация: профили Hypothesis для CI и локальной разработки.

Спецификация: docs/spec/chronoset-v1.md §12.1 (property-based, Hypothesis), §13 (CI).

Профиль выбирается переменной окружения ``HYPOTHESIS_PROFILE`` (CI выставляет
``ci``); по умолчанию — быстрый ``dev`` для локального цикла Red-Green-Refactor.
"""

import os

from hypothesis import HealthCheck, settings

# Быстрый профиль для локальной разработки — меньше примеров, живой отклик.
settings.register_profile("dev", max_examples=50)

# Тщательный, детерминированный профиль для CI — больше примеров, без дедлайна
# (матрица macos/windows бывает медленной, флаки по времени не нужны).
settings.register_profile(
    "ci",
    max_examples=200,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)

settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))
