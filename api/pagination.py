"""Pagination of the list routes: `?limit=...&offset=...` and `X-Total-Count`.

Without `limit` a route still returns everything, so existing clients keep
working. The total number of items is always sent in the `X-Total-Count` header.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Query, Response

MAX_LIMIT = 200
TOTAL_HEADER = "X-Total-Count"


@dataclass(frozen=True)
class PageParams:
    """Which slice of a list the caller asked for."""

    limit: int | None = None
    offset: int = 0


def page_params(
    limit: Annotated[
        int | None,
        Query(ge=1, le=MAX_LIMIT, description="Items per page (all if omitted)"),
    ] = None,
    offset: Annotated[int, Query(ge=0, description="Items to skip")] = 0,
) -> PageParams:
    """FastAPI dependency reading `limit` and `offset` from the query string."""
    return PageParams(limit=limit, offset=offset)


def select_page(names: list[str], page: PageParams, response: Response) -> list[str]:
    """Keep the requested slice of a sorted list and report the total."""
    response.headers[TOTAL_HEADER] = str(len(names))
    end = None if page.limit is None else page.offset + page.limit
    return names[page.offset : end]