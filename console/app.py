"""Streamlit admin console for FlagControl.

The console never talks to Redis: it only calls the API.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import api_client
import directory_tab
import history_tab
import stats_tab
import streamlit as st

st.set_page_config(page_title="FlagControl", page_icon=":material/flag:", layout="wide")

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,49}")
NAME_RULE = (
    "The name must start with a lowercase letter and contain only lowercase "
    "letters, digits and underscores (50 characters at most), for example dark_mode."
)
DEFAULT_EXPIRY_MINUTES = 60
WIDGET_PREFIXES = (
    "rollout_",
    "users_",
    "groups_",
    "blocked_",
    "confirm_",
    "members_",
)
REASONS = {
    "feature_disabled": "The feature is switched off",
    "user_blocked": "The user is blocked for this feature",
    "user_targeted": "The user is targeted directly",
    "rollout": "The user is inside the rollout percentage",
    "outside_rollout": "The user is outside the rollout percentage",
}
PAGES = {
    "Dashboard": ("dashboard", "Overview of your feature flags"),
    "Features": ("toggle_on", "Turn features on and off, set the rollout"),
    "Create a feature": ("add_circle", "Add a new feature flag"),
    "Evaluation tester": ("science", "Check what a user would see"),
    "Statistics": ("bar_chart", "How far each feature reaches"),
    "Users and groups": ("group", "Manage users and groups"),
    "History": ("history", "Who changed what, and when"),
}


def load_style() -> None:
    css = Path(__file__).with_name("style.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def reason_text(reason: str) -> str:
    if reason.startswith("group_targeted:"):
        return f"The user belongs to the targeted group '{reason.split(':', 1)[1]}'"
    return REASONS.get(reason, reason)


# ---------------------------------------------------------------- messages


def flash(level: str, message: str) -> None:
    """Keep a message to show at the top of the next page render."""
    st.session_state.setdefault("flashes", []).append((level, message))


def show_flashes() -> None:
    """Show then forget the pending messages as small toasts."""
    for level, message in st.session_state.pop("flashes", []):
        if level == "error":
            st.toast(message, icon=":material/error:", duration="long")
        else:
            st.toast(message, icon=":material/check_circle:")


def run(action: Callable[[], Any], success: str) -> bool:
    """Run an API action and turn its result into a message."""
    try:
        action()
    except api_client.ApiError as exc:
        flash("error", str(exc))
        return False
    flash("success", success)
    return True


def clear_widget_state(name: str | None = None) -> None:
    """Forget the saved widget values so the page reloads them from the API."""
    for key in list(st.session_state):
        if not key.startswith(WIDGET_PREFIXES):
            continue
        if name is None or key.split("_", 1)[1] == name:
            st.session_state.pop(key, None)


# ---------------------------------------------------------------- callbacks


def on_toggle(name: str) -> None:
    run(lambda: api_client.toggle_feature(name), f"'{name}' switched.")


def on_rollout(name: str) -> None:
    value = st.session_state[f"rollout_{name}"]
    run(
        lambda: api_client.set_rollout(name, value),
        f"Rollout of '{name}' set to {value} %.",
    )


def on_targets(name: str, kind: str) -> None:
    selected = set(st.session_state[f"{kind}_{name}"])

    def apply() -> None:
        current = set(api_client.get_feature(name)[kind])
        for item in sorted(selected - current):
            api_client.add_target(name, kind, item)
        for item in sorted(current - selected):
            api_client.remove_target(name, kind, item)

    run(apply, f"Targeting of '{name}' updated.")


def on_delete(name: str) -> None:
    if run(lambda: api_client.delete_feature(name), f"'{name}' deleted."):
        clear_widget_state(name)


def on_set_expiry(name: str) -> None:
    minutes = st.session_state[f"expiry_minutes_{name}"]
    run(
        lambda: api_client.set_expiry(name, minutes),
        f"'{name}' will switch itself off in {format_remaining(minutes * 60)}.",
    )


def on_clear_expiry(name: str) -> None:
    run(lambda: api_client.clear_expiry(name), f"Expiry of '{name}' removed.")


def on_create() -> None:
    state = st.session_state
    name = state.new_name.strip().lower()
    if not NAME_PATTERN.fullmatch(name):
        flash("error", NAME_RULE)
        return

    def create() -> None:
        api_client.create_feature(
            name, state.new_description.strip(), state.new_enabled, state.new_rollout
        )
        if state.new_expiry_on:
            api_client.set_expiry(name, state.new_expiry_minutes)

    if run(create, f"Feature '{name}' created."):
        state.new_name = ""
        state.new_description = ""
        state.new_enabled = False
        state.new_rollout = 0
        state.new_expiry_on = False
        state.new_expiry_minutes = DEFAULT_EXPIRY_MINUTES


# ---------------------------------------------------------------- rendering


def render_header(page: str) -> None:
    subtitle = PAGES[page][1]
    st.markdown(
        f'<div class="page-header"><div class="page-title">{html.escape(page)}</div>'
        f'<div class="page-sub">{html.escape(subtitle)}</div></div>',
        unsafe_allow_html=True,
    )


KPI_ORDER = [
    ("features", "Features", ":material/flag:"),
    ("enabled", "Enabled", ":material/check_circle:"),
    ("users", "Users", ":material/person:"),
    ("groups", "Groups", ":material/groups:"),
]
# Where each tile leads: (page, filter of the features page)
KPI_TARGETS = {
    "features": ("Features", "All"),
    "enabled": ("Features", "Enabled"),
    "users": ("Users and groups", None),
    "groups": ("Users and groups", None),
}
FEATURE_FILTERS = ["All", "Enabled", "Disabled"]


def open_kpi(kind: str) -> None:
    """Open the page behind a tile."""
    page, feature_filter = KPI_TARGETS[kind]
    st.session_state.page = page
    if feature_filter:
        st.session_state.feature_filter = feature_filter


def render_kpis(
    features: list[dict[str, Any]],
    users: list[dict[str, Any]],
    groups: list[dict[str, Any]],
) -> None:
    values = {
        "features": len(features),
        "enabled": sum(1 for feature in features if feature["enabled"]),
        "users": len(users),
        "groups": len(groups),
    }
    columns = st.columns(4, gap="medium")
    for column, (kind, label, icon) in zip(columns, KPI_ORDER, strict=True):
        column.button(
            f"{values[kind]}\n\n{label}",
            key=f"kpi_{kind}",
            icon=icon,
            on_click=open_kpi,
            args=(kind,),
        )


def format_remaining(seconds: int) -> str:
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


def chips_html(detail: dict[str, Any], expiry: dict[str, Any]) -> str:
    chips = [
        f'<span class="chip">group: {html.escape(group)}</span>'
        for group in detail["groups"]
    ]
    if expiry["seconds_left"] is not None:
        left = format_remaining(expiry["seconds_left"])
        chips.append(f'<span class="chip chip-red">expires in {left}</span>')
    if detail["users"]:
        chips.append(f'<span class="chip">{len(detail["users"])} targeted users</span>')
    if detail["blocked"]:
        chips.append(
            f'<span class="chip chip-red">{len(detail["blocked"])} blocked</span>'
        )
    if not chips:
        chips.append('<span class="chip chip-muted">rollout only</span>')
    return '<div class="chips">' + "".join(chips) + "</div>"


def render_expiry(name: str, expiry: dict[str, Any]) -> None:
    """Temporary feature: it switches itself off after a delay (Redis TTL)."""
    st.markdown("**Expiry**")
    if expiry["seconds_left"] is not None:
        st.caption(
            f"Switches off in {format_remaining(expiry['seconds_left'])} "
            f"({expiry['expires_at']})."
        )
        st.button(
            "Remove expiry",
            key=f"clear_expiry_{name}",
            icon=":material/timer_off:",
            on_click=on_clear_expiry,
            args=(name,),
        )
        return
    st.caption("No expiry: the feature stays as it is until you change it.")
    st.number_input(
        "Switch off after (minutes)",
        min_value=1,
        max_value=43200,
        value=DEFAULT_EXPIRY_MINUTES,
        key=f"expiry_minutes_{name}",
    )
    st.button(
        "Set expiry",
        key=f"set_expiry_{name}",
        icon=":material/timer:",
        on_click=on_set_expiry,
        args=(name,),
    )


def render_targeting(
    name: str,
    detail: dict[str, Any],
    expiry: dict[str, Any],
    users: list[dict[str, Any]],
    groups: list[dict[str, Any]],
) -> None:
    user_ids = [user["id"] for user in users]
    group_names = [group["name"] for group in groups]
    st.multiselect(
        "Targeted users",
        user_ids,
        default=detail["users"],
        key=f"users_{name}",
        on_change=on_targets,
        args=(name, "users"),
    )
    st.multiselect(
        "Targeted groups",
        group_names,
        default=detail["groups"],
        key=f"groups_{name}",
        on_change=on_targets,
        args=(name, "groups"),
    )
    st.multiselect(
        "Blocked users (never see the feature)",
        user_ids,
        default=detail["blocked"],
        key=f"blocked_{name}",
        on_change=on_targets,
        args=(name, "blocked"),
    )
    st.divider()
    render_expiry(name, expiry)
    st.divider()
    st.checkbox("I confirm I want to delete this feature", key=f"confirm_{name}")
    st.button(
        "Delete feature",
        key=f"delete_{name}",
        icon=":material/delete:",
        disabled=not st.session_state.get(f"confirm_{name}", False),
        on_click=on_delete,
        args=(name,),
    )


def render_feature_card(
    feature: dict[str, Any],
    users: list[dict[str, Any]],
    groups: list[dict[str, Any]],
) -> None:
    name = feature["name"]
    detail = api_client.get_feature(name)
    expiry = api_client.get_expiry(name)
    impact = api_client.get_impact(name)
    total = impact["total_users"]
    active = impact["active_users"]
    percent = round(100 * active / total) if total else 0
    enabled = feature["enabled"]
    pill = (
        '<span class="pill pill-on">ON</span>'
        if enabled
        else '<span class="pill pill-off">OFF</span>'
    )
    description = html.escape(feature["description"] or "No description")
    with st.container(border=True, key=f"card_{name}"):
        st.markdown(
            f'<div class="fc-head"><span class="fc-name">{html.escape(name)}</span>'
            f"{pill}</div>"
            f'<div class="fc-desc">{description}</div>'
            f"{chips_html(detail, expiry)}"
            f'<div class="bar-label"><span>{active} / {total} users see it</span>'
            f"<span>{percent}%</span></div>"
            f'<div class="bar"><div style="width:{percent}%"></div></div>',
            unsafe_allow_html=True,
        )
        st.slider(
            "Rollout (%)",
            0,
            100,
            value=feature["rollout_percentage"],
            key=f"rollout_{name}",
            on_change=on_rollout,
            args=(name,),
        )
        st.button(
            "Turn off" if enabled else "Turn on",
            key=f"toggle_{name}",
            icon=":material/power_settings_new:",
            type="secondary" if enabled else "primary",
            on_click=on_toggle,
            args=(name,),
        )
        with st.expander("Targeting and options"):
            render_targeting(name, detail, expiry, users, groups)


def render_overview(features: list[dict[str, Any]]) -> None:
    st.markdown("#### Features overview")
    rows = []
    for feature in features:
        impact = api_client.get_impact(feature["name"])
        rows.append(
            {
                "feature": feature["name"],
                "status": "ON" if feature["enabled"] else "OFF",
                "rollout %": feature["rollout_percentage"],
                "users who see it": (
                    f"{impact['active_users']} / {impact['total_users']}"
                ),
            }
        )
    st.dataframe(rows, hide_index=True, width="stretch")


def render_features_tab(
    features: list[dict[str, Any]],
    users: list[dict[str, Any]],
    groups: list[dict[str, Any]],
) -> None:
    if not features:
        st.info("No feature yet. Create one from the menu.")
    choice = st.segmented_control(
        "Show",
        FEATURE_FILTERS,
        default="All",
        key="feature_filter",
        label_visibility="collapsed",
    )
    if choice == "Enabled":
        features = [feature for feature in features if feature["enabled"]]
    elif choice == "Disabled":
        features = [feature for feature in features if not feature["enabled"]]
    columns = st.columns(2, gap="medium")
    for index, feature in enumerate(features):
        with columns[index % 2]:
            render_feature_card(feature, users, groups)


def render_create_tab() -> None:
    st.markdown("#### New feature")
    st.caption("Lowercase letters, digits and underscores, for example dark_mode.")
    # The starting value lives in the session state, not in the widget,
    # so on_create can reset it without a Streamlit warning.
    st.session_state.setdefault("new_expiry_minutes", DEFAULT_EXPIRY_MINUTES)
    with st.form("create_feature"):
        col_name, col_description = st.columns(2)
        col_name.text_input("Name", key="new_name")
        col_description.text_input("Description", key="new_description")
        col_enabled, col_rollout = st.columns(2)
        col_enabled.checkbox("Enabled at creation", key="new_enabled")
        col_rollout.slider("Initial rollout (%)", 0, 100, key="new_rollout")
        col_expiry, col_minutes = st.columns(2)
        col_expiry.checkbox(
            "Temporary feature (switches itself off)", key="new_expiry_on"
        )
        col_minutes.number_input(
            "Switch off after (minutes)",
            min_value=1,
            max_value=43200,
            key="new_expiry_minutes",
            help="Used only if the box on the left is ticked (Redis TTL).",
        )
        st.form_submit_button(
            "Create feature",
            icon=":material/add:",
            type="primary",
            on_click=on_create,
        )


def render_tester_tab(
    features: list[dict[str, Any]], users: list[dict[str, Any]]
) -> None:
    names = [feature["name"] for feature in features]
    user_ids = [user["id"] for user in users]
    if not names or not user_ids:
        st.info("Nothing to test yet.")
        return
    st.markdown("#### Evaluation tester")
    st.caption("Ask the API what it would answer to the shop for one user.")
    col_feature, col_user = st.columns(2)
    name = col_feature.selectbox("Feature", names)
    user_id = col_user.selectbox("User", user_ids)
    result = api_client.evaluate(name, user_id)
    css = "result-ok" if result["active"] else "result-no"
    label = "ACTIVE" if result["active"] else "INACTIVE"
    reason = html.escape(reason_text(result["reason"]))
    st.markdown(
        f'<div class="result {css}">{label}</div>'
        f'<div class="result-reason">{reason}</div>',
        unsafe_allow_html=True,
    )
    st.markdown("##### All features for this user")
    evaluated = api_client.evaluate_user(user_id)["features"]
    st.dataframe(
        [
            {
                "feature": key,
                "active": value["active"],
                "reason": reason_text(value["reason"]),
            }
            for key, value in evaluated.items()
        ],
        hide_index=True,
    )


def page_label(page: str) -> str:
    return f":material/{PAGES[page][0]}: {page}"


def render_sidebar() -> str:
    """Draw the sidebar and return the selected page."""
    st.sidebar.markdown('<div class="side-title">MENU</div>', unsafe_allow_html=True)
    page = st.sidebar.radio(
        "Navigation",
        list(PAGES),
        format_func=page_label,
        label_visibility="collapsed",
        key="page",
    )
    st.sidebar.divider()
    st.sidebar.button(
        "Reload data",
        icon=":material/refresh:",
        on_click=clear_widget_state,
    )
    return page


def main() -> None:
    """Build the page."""
    load_style()
    page = render_sidebar()
    show_flashes()
    try:
        api_client.health()
        features = api_client.list_features()
        users = api_client.list_users()
        groups = api_client.list_groups()
    except api_client.ApiError as exc:
        render_header(page)
        st.error(f"{exc}. Start the API with: uv run uvicorn api.main:app --reload")
        st.stop()
    render_header(page)
    if page == "Dashboard":
        render_kpis(features, users, groups)
        render_overview(features)
    elif page == "Features":
        render_features_tab(features, users, groups)
    elif page == "Create a feature":
        render_create_tab()
    elif page == "Evaluation tester":
        render_tester_tab(features, users)
    elif page == "Statistics":
        stats_tab.render(features, users, groups)
    elif page == "History":
        history_tab.render()
    else:
        directory_tab.render(users, groups)


main()