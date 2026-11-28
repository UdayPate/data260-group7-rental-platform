"""Fixtures: the Analytics Service against the test MySQL (Tanya's fixture, seed data), an in-memory
MongoDB (mongomock) and the in-memory Kafka. RUN_CONSUMERS=off (root conftest.py): tests feed the
consumer by hand with drain()."""
from __future__ import annotations

import mongomock
import pytest
from fastapi.testclient import TestClient

from xenia_shared.mongo import set_mongo_client


@pytest.fixture()
def client(fresh_db, kafka):
    set_mongo_client(mongomock.MongoClient())
    from analytics_service import store
    from analytics_service.main import app

    store.ensure_indexes()
    yield TestClient(app, raise_server_exceptions=False)
    set_mongo_client(None)
