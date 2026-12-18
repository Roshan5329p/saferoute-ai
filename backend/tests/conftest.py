"""Shared pytest fixtures isolating global middleware rate-limiter & settings cache between tests."""

from __future__ import annotations

import pytest

from backend.app.config import get_settings
from backend.app.middleware import rate_limiter


@pytest.fixture(autouse=True)
def _reset_rate_limiter_and_settings():
    rate_limiter.reset()
    get_settings.cache_clear()
    yield
    rate_limiter.reset()
    get_settings.cache_clear()
