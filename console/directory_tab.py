"""Users and groups page: create, delete and manage members through the API."""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from typing import Any

import api_client
import streamlit as st

STATE_PREFIXES = ("rollout_", "users_", "groups_", "blocked_", "confirm_", "members_")
SHOWN_MEMBERS = 5
USER_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,50}")
GROUP_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,49}")
COUNTRY_PATTERN = re.compile(r"[A-Z]{2}")
USER_ID_RULE = (
    "The user id can only contain letters, digits, hyphens and underscores "
    "(50 characters at most), for example user_51."
)
GROUP_RULE = (
    "The group name must start with a lowercase letter and contain only lowercase "
    "letters, digits and underscores (50 characters at most), for example vip."
)


def _flash(level: str, message: str) -> None:
    st.session_state.setdefault("flashes", []).append((level, message))


def _try(action: Callable[[], Any]) -> str | None:
    """Run an API action. Return the error message, or None on success."""
    try:
        action()
    except api_client.ApiError as exc:
        return str(exc)
    return None


def _forget_widget_state() -> None:
    """Targeting lists may have changed: reload them from the API."""
    for key in list(st.session_state):
        if key.startswith(STATE_PREFIXES):
            st.session_state.pop(key, None)


def _done(message: str) -> None:
    _flash("success", message)
    _forget_widget_state()
    st.rerun()


def check_user(user_id: str, name: str, country: str) -> str | None:
    """Explain in plain words why the form cannot be sent (None if it is fine)."""
    if not USER_ID_PATTERN.fullmatch(user_id):
        return USER_ID_RULE
    if not name:
        return "Please enter the name of the user."
    if not COUNTRY_PATTERN.fullmatch(country):
        return "The country must be two letters, for example MA."
    return None


def check_group(name: str) -> str | None:
    if not GROUP_PATTERN.fullmatch(name):
        return GROUP_RULE
    return None


# ---------------------------------------------------------------- dialogs


@st.dialog("Add a user")
def add_user_dialog() -> None:
    raw_id = st.text_input("User id", placeholder="user_51")
    raw_name = st.text_input("Name", placeholder="User 51")
    col_plan, col_country = st.columns(2)
    plan = col_plan.selectbox("Plan", ["standard", "premium"])
    raw_country = col_country.text_input(
        "Country (2 letters)", value="MA", max_chars=2
    )
    if st.button("Create user", type="primary", icon=":material/person_add:"):
        user_id, name, country = raw_id.strip(), raw_name.strip(), raw_country.upper()
        error = check_user(user_id, name, country.strip())
        if not error:
            error = _try(lambda: api_client.create_user(user_id, name, plan, country))
        if error:
            st.error(error)
        else:
            _done(f"User '{user_id}' created.")


@st.dialog("Delete a user")
def delete_user_dialog(user_ids: list[str]) -> None:
    user_id = st.selectbox("User", user_ids)
    st.caption("The user is also removed from every group and targeting list.")
    confirmed = st.checkbox("I confirm I want to delete this user")
    if st.button(
        "Delete user", type="primary", icon=":material/delete:", disabled=not confirmed
    ):
        error = _try(lambda: api_client.delete_user(user_id))
        if error:
            st.error(error)
        else:
            _done(f"User '{user_id}' deleted.")


@st.dialog("New group")
def add_group_dialog() -> None:
    raw_name = st.text_input("Group name", placeholder="vip")
    if st.button("Create group", type="primary", icon=":material/group_add:"):
        name = raw_name.strip().lower()
        error = check_group(name) or _try(lambda: api_client.create_group(name))
        if error:
            st.error(error)
        else:
            _done(f"Group '{name}' created.")


# ---------------------------------------------------------------- callbacks


def on_members(group: str) -> None:
    selected = set(st.session_state[f"members_{group}"])

    def apply() -> None:
        current = set(api_client.get_group(group)["members"])
        for user_id in sorted(selected - current):
            api_client.add_member(group, user_id)
        for user_id in sorted(current - selected):
            api_client.remove_member(group, user_id)

    error = _try(apply)
    if error:
        _flash("error", error)
    else:
        _flash("success", f"Members of '{group}' updated.")


def on_delete_group(group: str) -> None:
    error = _try(lambda: api_client.delete_group(group))
    if error:
        _flash("error", error)
        return
    _flash("success", f"Group '{group}' deleted.")
    st.session_state.pop(f"dirconfirm_group_{group}", None)
    _forget_widget_state()


# ---------------------------------------------------------------- rendering


def _render_toolbar(user_ids: list[str]) -> None:
    col_add, col_delete, col_group, _ = st.columns([1, 1, 1, 3])
    if col_add.button("Add user", icon=":material/person_add:", type="primary"):
        add_user_dialog()
    if col_delete.button("Delete user", icon=":material/person_remove:"):
        delete_user_dialog(user_ids)
    if col_group.button("New group", icon=":material/group_add:"):
        add_group_dialog()


def _render_users(users: list[dict[str, Any]], members: dict[str, list[str]]) -> None:
    memberships: dict[str, list[str]] = {}
    for group, ids in members.items():
        for user_id in ids:
            memberships.setdefault(user_id, []).append(group)
    st.markdown(f"#### Users ({len(users)})")
    col_search, col_plan = st.columns([3, 1])
    search = col_search.text_input(
        "Search", placeholder="Search by id or name", label_visibility="collapsed"
    )
    plan = col_plan.selectbox(
        "Plan", ["All plans", "premium", "standard"], label_visibility="collapsed"
    )
    rows = []
    for user in users:
        text = f"{user['id']} {user.get('name', '')}".lower()
        if search.lower() not in text:
            continue
        if plan != "All plans" and user.get("plan") != plan:
            continue
        groups = ", ".join(memberships.get(user["id"], [])) or "-"
        rows.append({**user, "groups": groups})
    st.dataframe(rows, hide_index=True, width="stretch", height=420)
    st.caption(f"{len(rows)} shown")


def _avatars(ids: list[str]) -> str:
    chips = "".join(
        f'<span class="avatar">{html.escape(i.split("_")[-1][:3])}</span>'
        for i in ids[:SHOWN_MEMBERS]
    )
    if len(ids) > SHOWN_MEMBERS:
        chips += f'<span class="avatar more">+{len(ids) - SHOWN_MEMBERS}</span>'
    return f'<div class="avatars">{chips or "<span class=muted>No member</span>"}</div>'


def _render_group(group: str, ids: list[str], user_ids: list[str]) -> None:
    with st.container(border=True, key=f"card_group_{group}"):
        st.markdown(
            f'<div class="fc-head"><span class="fc-name">{html.escape(group)}</span>'
            f'<span class="pill pill-on">{len(ids)} members</span></div>'
            f"{_avatars(ids)}",
            unsafe_allow_html=True,
        )
        with st.expander("Manage"):
            st.multiselect(
                "Members",
                user_ids,
                default=ids,
                key=f"members_{group}",
                on_change=on_members,
                args=(group,),
            )
            st.checkbox(
                "I confirm I want to delete this group",
                key=f"dirconfirm_group_{group}",
            )
            st.button(
                "Delete group",
                key=f"dir_delete_group_{group}",
                icon=":material/delete:",
                disabled=not st.session_state.get(f"dirconfirm_group_{group}", False),
                on_click=on_delete_group,
                args=(group,),
            )


def _render_groups(users: list[dict[str, Any]], members: dict[str, list[str]]) -> None:
    st.markdown(f"#### Groups ({len(members)})")
    user_ids = [user["id"] for user in users]
    for group, ids in members.items():
        _render_group(group, ids, user_ids)


def render(users: list[dict[str, Any]], groups: list[dict[str, Any]]) -> None:
    """Draw the whole page."""
    members = {
        group["name"]: api_client.get_group(group["name"])["members"]
        for group in groups
    }
    _render_toolbar([user["id"] for user in users])
    left, right = st.columns([3, 2], gap="large")
    with left:
        _render_users(users, members)
    with right:
        _render_groups(users, members)