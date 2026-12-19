"""Statistics tab of the FlagControl console.

Only uses the existing API routes through api_client.
"""

from __future__ import annotations

import html
from collections import Counter
from typing import Any

import api_client
import pandas as pd
import streamlit as st

ACCENT = "#7B5CF0"
MUTED = "#A3ABC2"


def _stat_card(label: str, value: str, sub: str = "", small: bool = False) -> str:
    size = " stat-small" if small else ""
    return (
        '<div class="stat">'
        f'<div class="stat-label">{html.escape(label)}</div>'
        f'<div class="stat-value{size}">{html.escape(value)}</div>'
        f'<div class="stat-sub">{html.escape(sub)}</div>'
        "</div>"
    )


@st.cache_data(ttl=10, show_spinner=False)
def _reach(names: tuple[str, ...]) -> dict[str, dict[str, int]]:
    result = {}
    for name in names:
        impact = api_client.get_impact(name)
        result[name] = {
            "active": impact["active_users"],
            "total": impact["total_users"],
        }
    return result


def _percent(active: int, total: int) -> int:
    return round(100 * active / total) if total else 0


def _render_summary(features: list[dict[str, Any]], reach: dict[str, Any]) -> None:
    rows = [
        (f["name"], _percent(reach[f["name"]]["active"], reach[f["name"]]["total"]))
        for f in features
    ]
    enabled = sum(1 for f in features if f["enabled"])
    average = round(sum(p for _, p in rows) / len(rows)) if rows else 0
    widest = max(rows, key=lambda r: r[1], default=("-", 0))
    narrowest = min(rows, key=lambda r: r[1], default=("-", 0))
    cards = "".join(
        [
            _stat_card("Average reach", f"{average}%", "of users per feature"),
            _stat_card("Enabled", f"{enabled} / {len(features)}", "features on"),
            _stat_card("Widest", widest[0], f"{widest[1]}% of users", small=True),
            _stat_card(
                "Narrowest", narrowest[0], f"{narrowest[1]}% of users", small=True
            ),
        ]
    )
    st.markdown(f'<div class="stats-grid">{cards}</div>', unsafe_allow_html=True)


def _bar(data: pd.Series, title: str, color: str = ACCENT) -> None:
    st.markdown(f"##### {title}")
    st.bar_chart(data, color=color, height=260)


def _render_charts(
    features: list[dict[str, Any]],
    users: list[dict[str, Any]],
    groups: list[dict[str, Any]],
    reach: dict[str, Any],
) -> None:
    names = [f["name"] for f in features]
    left, right = st.columns(2, gap="medium")
    with left:
        _bar(pd.Series({n: reach[n]["active"] for n in names}), "Users reached")
    with right:
        frame = pd.DataFrame(
            {
                "Rollout %": [f["rollout_percentage"] for f in features],
                "Real reach %": [
                    _percent(reach[n]["active"], reach[n]["total"]) for n in names
                ],
            },
            index=names,
        )
        st.markdown("##### Rollout setting vs real reach")
        st.bar_chart(frame, color=[MUTED, ACCENT], height=260)
    col_plan, col_country, col_group = st.columns(3, gap="medium")
    with col_plan:
        _bar(pd.Series(Counter(u.get("plan", "?") for u in users)), "Users by plan")
    with col_country:
        counts = Counter(u.get("country", "?") for u in users)
        _bar(pd.Series(counts), "Users by country")
    with col_group:
        sizes = {g["name"]: g["members_count"] for g in groups}
        _bar(pd.Series(sizes), "Group sizes")


def _render_overview(features: list[dict[str, Any]], reach: dict[str, Any]) -> None:
    st.markdown("##### Targeting overview")
    rows = []
    for feature in features:
        name = feature["name"]
        detail = api_client.get_feature(name)
        rows.append(
            {
                "feature": name,
                "enabled": feature["enabled"],
                "rollout %": feature["rollout_percentage"],
                "groups": ", ".join(detail["groups"]) or "-",
                "targeted users": len(detail["users"]),
                "blocked": len(detail["blocked"]),
                "reach": f"{reach[name]['active']} / {reach[name]['total']}",
            }
        )
    st.dataframe(rows, hide_index=True, width="stretch")


@st.cache_data(ttl=10, show_spinner=False)
def _matrix(user_ids: tuple[str, ...]) -> pd.DataFrame:
    table = {}
    for user_id in user_ids:
        evaluated = api_client.evaluate_user(user_id)["features"]
        table[user_id] = {k: v["active"] for k, v in evaluated.items()}
    return pd.DataFrame(table).T


def _render_matrix(users: list[dict[str, Any]]) -> None:
    st.markdown("##### Who sees what")
    if not st.toggle("Show the full matrix (one API call per user)"):
        return
    frame = _matrix(tuple(u["id"] for u in users))
    st.dataframe(frame, width="stretch")
    st.download_button(
        "Download CSV",
        frame.to_csv().encode("utf-8"),
        file_name="who_sees_what.csv",
        mime="text/csv",
        icon=":material/download:",
    )


def render(
    features: list[dict[str, Any]],
    users: list[dict[str, Any]],
    groups: list[dict[str, Any]],
) -> None:
    if not features or not users:
        st.info("Not enough data to show statistics yet.")
        return
    reach = _reach(tuple(f["name"] for f in features))
    _render_summary(features, reach)
    _render_charts(features, users, groups, reach)
    _render_overview(features, reach)
    _render_matrix(users)