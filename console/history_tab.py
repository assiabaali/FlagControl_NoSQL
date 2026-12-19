"""History page: who changed what and when, read from the audit Redis Stream."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import api_client
import streamlit as st

ACTION_LABELS = {
    "feature_created": "Feature created",
    "feature_updated": "Feature updated",
    "feature_deleted": "Feature deleted",
    "feature_toggled": "Feature switched on/off",
    "rollout_changed": "Rollout changed",
    "user_targeted": "User targeted",
    "user_untargeted": "User no longer targeted",
    "group_targeted": "Group targeted",
    "group_untargeted": "Group no longer targeted",
    "user_blocked": "User blocked",
    "user_unblocked": "User unblocked",
    "user_created": "User created",
    "user_updated": "User updated",
    "user_deleted": "User deleted",
    "group_created": "Group created",
    "group_deleted": "Group deleted",
    "member_added": "Member added",
    "member_removed": "Member removed",
    "expiry_set": "Expiry set",
    "expiry_cleared": "Expiry removed",
    "feature_expired": "Feature expired",
}
PAGE_SIZES = [10, 25, 50, 100]
ALL = "All"


def _left(seconds: int) -> str:
    """Turn a number of seconds into a short text such as '3 h 05 min'."""
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {minutes:02d} min"
    days, hours = divmod(hours, 24)
    return f"{days} d {hours} h"


def _ttl(action: str, detail: str) -> str:
    """The TTL column: filled only for the events that concern an expiry."""
    if action == "expiry_set":
        return f"{detail} min"
    if action == "expiry_cleared":
        return "removed"
    if action == "feature_expired":
        return "expired"
    return ""


def _time(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%d/%m/%Y %H:%M:%S")
    except ValueError:
        return value


def _short_time(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%d/%m %H:%M")
    except ValueError:
        return value


def _label(action: str) -> str:
    return ACTION_LABELS.get(action, action)


def _rows(entries: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [
        {
            "Time (UTC)": _time(entry.get("ts", "")),
            "Who": entry.get("actor", ""),
            "Action": _label(entry.get("action", "")),
            "Target": entry.get("target", ""),
            "Detail": (
                "" if entry.get("action") == "expiry_set" else entry.get("detail", "")
            ),
            "TTL": _ttl(entry.get("action", ""), entry.get("detail", "")),
        }
        for entry in entries
    ]


def _active_expirations() -> list[dict[str, str]]:
    """Features that will switch themselves off, with the time left (Redis TTL)."""
    rows = []
    for feature in api_client.list_features():
        expiry = api_client.get_expiry(feature["name"])
        if expiry["seconds_left"] is None:
            continue
        rows.append(
            {
                "Feature": feature["name"],
                "Switches off at": _time(expiry["expires_at"] or ""),
                "Time left": _left(expiry["seconds_left"]),
            }
        )
    return rows


def _go(step: int) -> None:
    st.session_state.history_page += step


def _clear_filters() -> None:
    st.session_state.history_q = ""
    st.session_state.history_actor = ALL
    st.session_state.history_action = ALL
    st.session_state.history_target = ALL
    st.session_state.history_since = None
    st.session_state.history_until = None


def _day(value: Any) -> str:
    return value.isoformat() if value else ""


def _render_summary(total: int, last: str, expirations: list[dict[str, str]]) -> None:
    col_total, col_expiring, col_last = st.columns(3)
    col_total.metric("Changes recorded", total)
    col_expiring.metric("Active expirations", len(expirations))
    col_last.metric("Last change (UTC)", _short_time(last) if last else "None")
    if expirations:
        with st.expander("Temporary features", expanded=True, icon=":material/timer:"):
            st.dataframe(expirations, hide_index=True, width="stretch")


def _render_filters(facets: dict[str, list[str]]) -> None:
    """The search box, the filter lists and the page size."""
    for key, value in (
        ("history_actor", ALL),
        ("history_action", ALL),
        ("history_target", ALL),
        ("history_size", 25),
        ("history_page", 1),
    ):
        st.session_state.setdefault(key, value)
    with st.container(border=True):
        st.text_input(
            "Search",
            placeholder="Any word: feature, user, action...",
            key="history_q",
        )
        col_actor, col_action, col_target = st.columns(3)
        col_actor.selectbox("Who", [ALL, *facets["actors"]], key="history_actor")
        col_action.selectbox(
            "Action",
            [ALL, *facets["actions"]],
            format_func=lambda value: value if value == ALL else _label(value),
            key="history_action",
        )
        col_target.selectbox("Target", [ALL, *facets["targets"]], key="history_target")
        col_from, col_to, col_size, col_clear = st.columns(
            [2, 2, 2, 1], vertical_alignment="bottom"
        )
        col_from.date_input(
            "From", value=None, format="DD/MM/YYYY", key="history_since"
        )
        col_to.date_input("To", value=None, format="DD/MM/YYYY", key="history_until")
        col_size.selectbox("Rows per page", PAGE_SIZES, key="history_size")
        col_clear.button(
            "Clear", icon=":material/filter_alt_off:", on_click=_clear_filters
        )


def _filters() -> dict[str, Any]:
    state = st.session_state
    return {
        "q": state.history_q.strip(),
        "actor": "" if state.history_actor == ALL else state.history_actor,
        "action": "" if state.history_action == ALL else state.history_action,
        "target": "" if state.history_target == ALL else state.history_target,
        "since": _day(state.history_since),
        "until": _day(state.history_until),
    }


def _render_pager(page: int, pages: int, total: int) -> None:
    col_previous, col_text, col_next = st.columns(
        [1, 3, 1], vertical_alignment="center"
    )
    col_previous.button(
        "Previous",
        icon=":material/chevron_left:",
        disabled=page <= 1,
        on_click=_go,
        args=(-1,),
    )
    col_text.markdown(
        f'<div style="text-align:center">Page <b>{page}</b> of <b>{pages}</b>'
        f" &middot; {total} change(s)</div>",
        unsafe_allow_html=True,
    )
    col_next.button(
        "Next",
        icon=":material/chevron_right:",
        icon_position="right",
        disabled=page >= pages,
        on_click=_go,
        args=(1,),
    )


def render() -> None:
    """Show the summary, the filters, then one page of the change log."""
    try:
        facets = api_client.get_audit_facets()
        newest, total_all = api_client.get_audit_page(limit=1)
        expirations = _active_expirations()
    except api_client.ApiError as exc:
        st.error(str(exc))
        return
    _render_summary(total_all, newest[0]["ts"] if newest else "", expirations)
    if total_all == 0:
        st.info("No change recorded yet. Switch a feature on or off to see it here.")
        return
    _render_filters(facets)
    filters = _filters()
    signature = (tuple(filters.values()), st.session_state.history_size)
    if st.session_state.get("history_signature") != signature:
        st.session_state.history_signature = signature
        st.session_state.history_page = 1
    size = st.session_state.history_size
    page = max(1, st.session_state.history_page)
    try:
        rows, total = api_client.get_audit_page(
            limit=size, offset=(page - 1) * size, **filters
        )
    except api_client.ApiError as exc:
        st.error(str(exc))
        return
    pages = max(1, math.ceil(total / size))
    if page > pages:  # the log shrank since the last visit
        st.session_state.history_page = pages
        st.rerun()
    if not rows:
        st.info("No change matches these filters.")
        return
    _render_pager(page, pages, total)
    st.dataframe(
        _rows(rows),
        hide_index=True,
        width="stretch",
        height=min(560, 38 + 35 * len(rows)),
    )
    st.caption("Stored in the Redis Stream audit:log (the latest 1000 changes).")