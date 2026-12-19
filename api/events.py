"""Live events: Redis Pub/Sub relayed to the client applications.

Every recorded change is published on the channel `flags:events` (PUBLISH, see
api/audit.py). `GET /events` subscribes to that channel (SUBSCRIBE) and relays
each message to the caller as Server-Sent Events, so ShopFlow learns about a
change at once instead of asking the API every few seconds.

While a client is connected, the stream also applies the expiries that are due,
so a temporary feature switches itself off even if nobody else calls the API.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator

import redis
from fastapi import Depends, FastAPI
from fastapi.responses import StreamingResponse

from api import audit
from api.expiry import expire_due_features

PING_EVERY = 15.0  # seconds between two keep-alive comments
SWEEP_EVERY = 1.0  # seconds between two checks of the expiring features
POLL = 1.0  # longest wait for a Pub/Sub message


def event_stream(
    client: redis.Redis,
    ping_every: float = PING_EVERY,
    sweep_every: float = SWEEP_EVERY,
    poll: float = POLL,
) -> Iterator[str]:
    """Yield Server-Sent Events: one `data:` line per change, `:` comments otherwise."""
    pubsub = client.pubsub(ignore_subscribe_messages=True)
    pubsub.subscribe(audit.EVENTS_CHANNEL)
    try:
        yield ": connected\n\n"
        last_ping = last_sweep = time.monotonic()
        while True:
            message = pubsub.get_message(timeout=poll)
            if message and message.get("type") == "message":
                data = message["data"]
                text = data.decode() if isinstance(data, bytes) else str(data)
                yield f"data: {text}\n\n"
                continue
            now = time.monotonic()
            if now - last_sweep >= sweep_every:
                last_sweep = now
                try:
                    expire_due_features(client)
                except redis.RedisError:
                    pass  # the next tick will try again
            if now - last_ping >= ping_every:
                last_ping = now
                yield ": ping\n\n"
    finally:
        pubsub.close()


def register_events(app: FastAPI, get_redis: Callable[[], redis.Redis]) -> None:
    """Add `GET /events` (Server-Sent Events)."""

    @app.get("/events")
    def events(
        client: redis.Redis = Depends(get_redis),  # noqa: B008
    ) -> StreamingResponse:
        """Live stream of the changes (Redis Pub/Sub)."""
        return StreamingResponse(
            event_stream(client),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )