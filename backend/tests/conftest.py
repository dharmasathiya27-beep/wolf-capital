import hashlib
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.tests.memory_store import MemoryStore

TEST_TOKEN = "wolf-test-token-for-isolated-tests-only"
TEST_PASSWORD = "test-owner-password"
SALT = bytes.fromhex("00112233445566778899aabbccddeeff")
TEST_PASSWORD_HASH = (
    "pbkdf2_sha256$100000$"
    + SALT.hex()
    + "$"
    + hashlib.pbkdf2_hmac("sha256", TEST_PASSWORD.encode(), SALT, 100000).hex()
)


@pytest.fixture
def client() -> Iterator[TestClient]:
    config = Settings(
        _env_file=None,
        environment="test",
        api_token=SecretStr(TEST_TOKEN),
        owner_password_hash=SecretStr(TEST_PASSWORD_HASH),
        market_data_mode="fixture",
        api_requests_per_minute=10000,
        job_backend="inline",
    )
    with TestClient(create_app(config=config, store=MemoryStore())) as instance:
        instance.headers["Authorization"] = f"Bearer {TEST_TOKEN}"
        yield instance
