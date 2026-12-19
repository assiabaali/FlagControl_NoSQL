"""Flat colored illustrations of the products, drawn as inline SVG."""

from __future__ import annotations

_OPEN = '<svg viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg">'

ICONS = {
    "bag": (
        _OPEN
        + '<ellipse cx="32" cy="58" rx="20" ry="3" fill="#000" opacity="0.08"/>'
        + '<path d="M22 24v-4a10 10 0 0 1 20 0v4" fill="none" stroke="#8A5A2B" '
        + 'stroke-width="3.5" stroke-linecap="round"/>'
        + '<rect x="8" y="24" width="48" height="31" rx="6" fill="#C98A4B"/>'
        + '<path d="M8 30a6 6 0 0 1 6-6h36a6 6 0 0 1 6 6v6H8z" fill="#B3763A"/>'
        + '<rect x="28" y="33" width="8" height="8" rx="2" fill="#F2D49B"/>'
        + "</svg>"
    ),
    "backpack": (
        _OPEN
        + '<ellipse cx="32" cy="59" rx="18" ry="3" fill="#000" opacity="0.08"/>'
        + '<path d="M26 12v-2a6 6 0 0 1 12 0v2" fill="none" stroke="#1F6F7D" '
        + 'stroke-width="3.5" stroke-linecap="round"/>'
        + '<rect x="13" y="12" width="38" height="45" rx="15" fill="#2F8F9D"/>'
        + '<rect x="20" y="34" width="24" height="15" rx="5" fill="#237684"/>'
        + '<path d="M24 34v-2M40 34v-2" stroke="#9ED8E0" stroke-width="2.5" '
        + 'stroke-linecap="round"/>'
        + '<rect x="22" y="20" width="20" height="5" rx="2.5" fill="#9ED8E0"/>'
        + "</svg>"
    ),
    "headphones": (
        _OPEN
        + '<ellipse cx="32" cy="59" rx="20" ry="3" fill="#000" opacity="0.08"/>'
        + '<path d="M13 40V32a19 19 0 0 1 38 0v8" fill="none" stroke="#2B2F3A" '
        + 'stroke-width="5" stroke-linecap="round"/>'
        + '<rect x="8" y="36" width="13" height="20" rx="6" fill="#E8603C"/>'
        + '<rect x="43" y="36" width="13" height="20" rx="6" fill="#E8603C"/>'
        + '<rect x="11" y="40" width="7" height="12" rx="3.5" fill="#B9411F"/>'
        + '<rect x="46" y="40" width="7" height="12" rx="3.5" fill="#B9411F"/>'
        + "</svg>"
    ),
    "speaker": (
        _OPEN
        + '<ellipse cx="32" cy="59" rx="17" ry="3" fill="#000" opacity="0.08"/>'
        + '<rect x="15" y="7" width="34" height="50" rx="12" fill="#2B2F3A"/>'
        + '<circle cx="32" cy="38" r="12" fill="#3C4252"/>'
        + '<circle cx="32" cy="38" r="7" fill="#1B1E26"/>'
        + '<circle cx="32" cy="38" r="2.5" fill="#E8603C"/>'
        + '<circle cx="32" cy="19" r="4" fill="#3C4252"/>'
        + '<circle cx="32" cy="19" r="1.8" fill="#E8603C"/>'
        + "</svg>"
    ),
    "watch": (
        _OPEN
        + '<rect x="23" y="3" width="18" height="16" rx="4" fill="#8A5A2B"/>'
        + '<rect x="23" y="45" width="18" height="16" rx="4" fill="#8A5A2B"/>'
        + '<circle cx="32" cy="32" r="16" fill="#D8A93E"/>'
        + '<circle cx="32" cy="32" r="12.5" fill="#FBF3DC"/>'
        + '<path d="M32 24v8l5 3" fill="none" stroke="#2B2F3A" stroke-width="2.6" '
        + 'stroke-linecap="round" stroke-linejoin="round"/>'
        + '<circle cx="32" cy="32" r="1.8" fill="#2B2F3A"/>'
        + "</svg>"
    ),
    "sportwatch": (
        _OPEN
        + '<rect x="22" y="3" width="20" height="16" rx="5" fill="#2B2F3A"/>'
        + '<rect x="22" y="45" width="20" height="16" rx="5" fill="#2B2F3A"/>'
        + '<rect x="16" y="16" width="32" height="32" rx="10" fill="#3C4252"/>'
        + '<rect x="19.5" y="19.5" width="25" height="25" rx="7.5" fill="#12151C"/>'
        + '<path d="M24 36l5-6 4 4 7-9" fill="none" stroke="#3DDC97" '
        + 'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>'
        + '<circle cx="46" cy="22" r="2" fill="#E8603C"/>'
        + "</svg>"
    ),
}