from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from gateway_helpers import gateway_settings

from services.gateway.main import create_gateway_app


@pytest.fixture
def api() -> Iterator[TestClient]:
    """A gateway with a fresh in-memory SQLite database (schema created at startup)
    and an in-memory cache. No PostgreSQL or Redis involved."""
    app = create_gateway_app(gateway_settings())
    with TestClient(app) as client:
        yield client
