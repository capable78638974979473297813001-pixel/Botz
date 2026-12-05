"""Studio chrome helpers. Faces and attention are UI-only; nothing is persisted."""

from __future__ import annotations

import hashlib
from typing import Any, Iterable

# Default geometric set used by Grok Bot-style rosters: identity, not role.
SHAPES: tuple[str, ...] = (
    "circle",
    "oval",
    "squircle",
    "pill",
    "triangle",
    "hexagon",
    "cloud",
    "teardrop",
)

# Quiet face colors. Not status, not department.
FACE_COLORS: tuple[str, ...] = (
    "#C45C3E",
    "#3E6B5A",
    "#3D5A7A",
    "#B5812C",
    "#7A3E52",
    "#2F6F6A",
    "#6B5344",
    "#4A4A6A",
)


def face_for(seed: str) -> dict[str, str]:
    digest = hashlib.sha256((seed or "bot").encode("utf-8")).hexdigest()
    return {
        "shape": SHAPES[int(digest[:2], 16) % len(SHAPES)],
        "color": FACE_COLORS[int(digest[2:4], 16) % len(FACE_COLORS)],
    }


def voice_for(seed: str) -> dict[str, float | int]:
    """Stable rate/pitch/slot so each bot sounds different in Chrome TTS."""
    digest = hashlib.sha256((seed or "bot").encode("utf-8")).hexdigest()
    n = int(digest[4:8], 16)
    return {
        "rate": round(0.92 + (n % 7) * 0.04, 2),
        "pitch": round(0.72 + ((n >> 3) % 10) * 0.12, 2),
        "slot": n % 8,
    }


def attention_for(tasks: Iterable[Any], *, busy: bool = False) -> str:
    if busy:
        return "working"
    statuses = [getattr(item, "status", None) or item.get("status") for item in tasks]
    if any(status == "running" for status in statuses):
        return "working"
    if any(status == "failed" for status in statuses):
        return "needs"
    if any(status == "pending" for status in statuses):
        return "needs"
    return ""
