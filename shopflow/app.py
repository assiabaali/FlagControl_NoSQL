"""ShopFlow: a fictitious online shop whose features are driven by FlagControl.

ShopFlow never decides which feature to show. For the signed-in user it asks the
API (one call), then shows or hides each feature according to the answer.
"""

from __future__ import annotations

import html
import time
from pathlib import Path
from typing import Any

import api_client
import events
import shop_data as data
import streamlit as st
import views

st.set_page_config(
    page_title="ShopFlow", page_icon=":material/storefront:", layout="wide"
)

# Flags whose effect is written in the shop code. Any other flag created in
# the console is shown generically by render_new_flags.
KNOWN_FLAGS = {
    "promo_banner",
    "advanced_filters",
    "customer_reviews",
    "wishlist",
    "product_comparison",
    "express_delivery",
}


def load_style() -> None:
    css = Path(__file__).with_name("style.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


POLL_FALLBACK = 3  # seconds between two checks when the live stream is down


@st.fragment(run_every=1)
def watch_flags(user_id: str, shown: dict[str, bool], seen_version: int) -> None:
    """Redraw the page when the API announces a change (Redis Pub/Sub).

    If the live stream is down, fall back to asking the API every few seconds.
    """
    listener = events.get_listener()
    if listener.version != seen_version:
        st.rerun()
    if listener.connected:
        return
    now = time.monotonic()
    if now - st.session_state.get("last_poll", 0.0) < POLL_FALLBACK:
        return
    st.session_state["last_poll"] = now
    try:
        latest = api_client.evaluate_user(user_id)["features"]
    except api_client.ApiError:
        return
    if {name: answer["active"] for name, answer in latest.items()} != shown:
        st.rerun()


# ---------------------------------------------------------------- sidebar


def render_sidebar_account(user: dict[str, Any]) -> None:
    initial = html.escape(user["name"][:1].upper())
    st.sidebar.markdown(
        '<div class="acct">'
        f'<div class="avatar">{initial}</div>'
        f'<div><div class="acct-name">{html.escape(user["name"])}</div>'
        f'<div class="acct-plan">{html.escape(user["plan"])} plan</div></div></div>',
        unsafe_allow_html=True,
    )


def flag_row(name: str, answer: dict[str, Any]) -> str:
    state = "on" if answer["active"] else "off"
    reason = html.escape(data.reason_text(answer["reason"]))
    return (
        f'<div class="flag"><span class="dot {state}"></span><div>'
        f'<span class="flag-name">{html.escape(name)}</span>'
        f'<span class="flag-reason">{reason}</span></div></div>'
    )


def render_sidebar_extras(flags: dict[str, Any]) -> None:
    if data.is_on(flags, "wishlist"):
        names = [
            data.PRODUCT_BY_ID[pid]["name"]
            for pid in sorted(st.session_state.wishlist)
        ]
        st.sidebar.markdown(
            '<div class="side-title">Wishlist</div>'
            f'<div class="wish"><span>Saved products</span><b>{len(names)}</b></div>',
            unsafe_allow_html=True,
        )
        if names:
            st.sidebar.caption(", ".join(names))
    st.sidebar.checkbox("Live updates", value=True, key="live")
    if events.get_listener().connected:
        st.sidebar.caption("Live: pushed by Redis Pub/Sub")
    else:
        st.sidebar.caption("Live: checking every 3 seconds")
    if st.sidebar.checkbox("Show feature flags (demo)", value=True, key="show_flags"):
        rows = "".join(flag_row(name, answer) for name, answer in flags.items())
        st.sidebar.markdown(
            f'<div class="side-title">Answers from the API</div>{rows}',
            unsafe_allow_html=True,
        )
    st.sidebar.button("Refresh", icon=":material/refresh:")


def render_new_flags(flags: dict[str, Any]) -> None:
    """Show a generic banner for active flags the shop code does not know yet."""
    names = [
        name
        for name, answer in flags.items()
        if answer["active"] and name not in KNOWN_FLAGS
    ]
    for name in names:
        label = html.escape(name.replace("_", " ").capitalize())
        st.markdown(
            '<div class="promo"><span class="promo-tag">NEW</span>'
            f"<b>{label}</b> available now</div>",
            unsafe_allow_html=True,
        )


# ---------------------------------------------------------------- main


def main() -> None:
    data.init_state()
    load_style()
    st.sidebar.markdown('<div class="brand">ShopFlow</div>', unsafe_allow_html=True)
    # Read the counter before asking the API, so a change that arrives while
    # the page is being built still triggers a new redraw.
    version = events.get_listener().version
    try:
        users = api_client.list_users()
        ids = [user["id"] for user in users]
        by_id = {user["id"]: user for user in users}
        default = ids.index("user_05") if "user_05" in ids else 0
        user_id = st.sidebar.selectbox(
            "Signed in as",
            ids,
            index=default,
            key="user",
            format_func=lambda uid: f"{uid} ({by_id[uid]['plan']})",
        )
        flags = api_client.evaluate_user(user_id)["features"]
    except api_client.ApiError as exc:
        st.error(f"{exc}. Start the API with: uv run uvicorn api.main:app --reload")
        st.stop()
    user = by_id[user_id]
    render_sidebar_account(user)
    render_sidebar_extras(flags)

    promo = data.is_on(flags, "promo_banner")
    views.render_topbar(user)
    if promo and st.session_state.view in ("catalog", "product"):
        st.markdown(
            '<div class="promo"><span class="promo-tag">PROMO</span>'
            "<b>-20% this week</b> on every product</div>",
            unsafe_allow_html=True,
        )
    if st.session_state.view in ("catalog", "product"):
        render_new_flags(flags)
    view = st.session_state.view
    if view == "product":
        views.render_product_page(flags, promo)
    elif view == "cart":
        views.render_cart_page(flags, promo)
    elif view == "checkout":
        views.render_checkout_page(user, flags, promo)
    elif view == "confirmation":
        views.render_confirmation_page()
    else:
        views.render_catalog(flags, promo)
    if st.session_state.get("live", True):
        shown = {name: answer["active"] for name, answer in flags.items()}
        watch_flags(user_id, shown, version)


main()