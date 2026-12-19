"""Live updates for ShopFlow: listen to the API's event stream.

The API relays Redis Pub/Sub as Server-Sent Events on `GET /events`. A small
background thread keeps that connection open and counts the events it receives;
the page compares this counter with the one it last drew and redraws when it
has moved. If the connection is down, `connected` is False and the page falls
back to asking the API every few seconds.
"""

from __future__ import annotations

import os
import threading
import time

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")
READ_KEY = os.getenv("READ_API_KEY", "")
RETRY_AFTER = 3  # seconds before reconnecting
READ_TIMEOUT = 60  # the API sends a keep-alive every 15 seconds


class Listener:
    """State shared by every browser session of ShopFlow."""

    def __init__(self) -> None:
        self.version = 0  # grows by one for each change announced by the API
        self.connected = False


def listen(listener: Listener) -> None:
    """Keep the stream open for ever, reconnecting when it drops."""
    while True:
        try:
            with requests.get(
                f"{API_URL}/events",
                headers={"X-API-Key": READ_KEY},
                stream=True,
                timeout=(5, READ_TIMEOUT),
            ) as response:
                response.raise_for_status()
                listener.connected = True
                # Changes made while we were disconnected were lost: moving the
                # counter makes the page check the API again once reconnected.
                listener.version += 1
                for line in response.iter_lines(decode_unicode=True):
                    if line and line.startswith("data:"):
                        listener.version += 1
        except requests.RequestException:
            pass
        listener.connected = False
        time.sleep(RETRY_AFTER)


@st.cache_resource
def get_listener() -> Listener:
    """Start the listener once for the whole server and return it."""
    listener = Listener()
    threading.Thread(target=listen, args=(listener,), daemon=True).start()
    return listener