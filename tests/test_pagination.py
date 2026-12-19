"""Tests of the pagination of the list routes."""

import fakeredis
import pytest
import redis
from fastapi import Depends, FastAPI, Response
from fastapi.testclient import TestClient

from api.pagination import (
    MAX_LIMIT,
    TOTAL_HEADER,
    PageParams,
    page_params,
    select_page,
)


@pytest.fixture
def client() -> TestClient:
    fake = fakeredis.FakeRedis(decode_responses=True)
    for number in range(1, 26):
        fake.sadd("users:all", f"user_{number:02d}")

    def get_redis() -> redis.Redis:
        return fake

    app = FastAPI()

    @app.get("/users")
    def list_users(
        response: Response,
        page: PageParams = Depends(page_params),  # noqa: B008
        client: redis.Redis = Depends(get_redis),  # noqa: B008
    ) -> list[str]:
        return select_page(sorted(client.smembers("users:all")), page, response)

    return TestClient(app)


def test_without_parameters_everything_is_returned(client: TestClient) -> None:
    response = client.get("/users")
    assert len(response.json()) == 25
    assert response.headers[TOTAL_HEADER] == "25"


def test_limit_keeps_the_first_items(client: TestClient) -> None:
    response = client.get("/users?limit=10")
    assert response.json() == [f"user_{n:02d}" for n in range(1, 11)]
    assert response.headers[TOTAL_HEADER] == "25"


def test_offset_moves_to_the_next_page(client: TestClient) -> None:
    response = client.get("/users?limit=10&offset=10")
    assert response.json() == [f"user_{n:02d}" for n in range(11, 21)]


def test_last_page_is_shorter(client: TestClient) -> None:
    response = client.get("/users?limit=10&offset=20")
    assert response.json() == [f"user_{n:02d}" for n in range(21, 26)]


def test_offset_after_the_end_gives_an_empty_page(client: TestClient) -> None:
    response = client.get("/users?limit=10&offset=100")
    assert response.json() == []
    assert response.headers[TOTAL_HEADER] == "25"


def test_pages_do_not_overlap_and_cover_everything(client: TestClient) -> None:
    seen: list[str] = []
    for offset in range(0, 25, 7):
        seen += client.get(f"/users?limit=7&offset={offset}").json()
    assert seen == [f"user_{n:02d}" for n in range(1, 26)]


@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=-1", f"limit={MAX_LIMIT + 1}", "offset=-1", "limit=abc"],
)
def test_invalid_parameters_return_422(client: TestClient, query: str) -> None:
    assert client.get(f"/users?{query}").status_code == 422