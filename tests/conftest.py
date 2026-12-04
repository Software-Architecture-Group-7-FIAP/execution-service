from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import count

import boto3
import jwt
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws
from pydantic import SecretStr

from execution_service.bootstrap import create_table
from execution_service.config import Settings
from execution_service.main import create_app

JWT_SECRET = "jwt-secret-for-tests-0123456789abcdef"
INTERNAL_TOKEN = "internal-token-for-tests-0123456789"
TABLE = "auto-shop-execution-test"


@pytest.fixture
def table(monkeypatch: pytest.MonkeyPatch) -> Iterator[object]:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="us-east-1")
        create_table(resource, TABLE)
        yield resource.Table(TABLE)


@pytest.fixture
def client(table: object) -> TestClient:
    settings = Settings(
        table_name=TABLE,
        jwt_secret=SecretStr(JWT_SECRET),
        internal_token=SecretStr(INTERNAL_TOKEN),
    )
    ticks = count()
    start = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)

    def clock() -> datetime:
        return start + timedelta(seconds=next(ticks))

    return TestClient(create_app(settings, table=table, clock=clock))


def _token(secret: str = JWT_SECRET, **overrides: object) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": "admin",
        "iss": "os-service",
        "aud": "gateway",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        **overrides,
    }
    return jwt.encode(claims, secret, algorithm="HS256")


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {_token()}"}


@pytest.fixture
def internal() -> dict[str, str]:
    return {"X-Internal-Token": INTERNAL_TOKEN}


@pytest.fixture
def make_token() -> object:
    return _token
