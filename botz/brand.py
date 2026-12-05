"""Named brand kits the user can apply to a live full-stack app."""

from __future__ import annotations

import json
import re

from botz.design import TOKENS

BRAND_KITS: tuple[dict, ...] = (
    {
        "id": "foundry",
        "name": "Foundry",
        "paper": TOKENS["paper"],
        "ink": TOKENS["ink"],
        "accent": TOKENS["accent"],
        "danger": TOKENS["danger"],
    },
    {
        "id": "harbor",
        "name": "Harbor",
        "paper": "#eef3f0",
        "ink": "#15201c",
        "accent": "#1f5c4d",
        "danger": "#8c2f2f",
    },
    {
        "id": "ember",
        "name": "Ember",
        "paper": "#f6efe6",
        "ink": "#241910",
        "accent": "#a34a2a",
        "danger": "#7a1f1f",
    },
    {
        "id": "slate",
        "name": "Slate",
        "paper": "#f3f1ea",
        "ink": "#1b1d21",
        "accent": "#3d4a5c",
        "danger": "#8a3a32",
    },
)


def kit_by_id(kit_id: str) -> dict:
    for kit in BRAND_KITS:
        if kit["id"] == kit_id:
            return kit
    raise ValueError(f"Unknown brand kit {kit_id!r}.")


def brand_css(kit: dict) -> str:
    return (
        ":root{--paper:"
        f"{kit['paper']};--ink:{kit['ink']};--accent:{kit['accent']};"
        f"--danger:{kit['danger']};--card:{kit['paper']};}}"
    )


def apply_brand_html(html: str, kit: dict) -> str:
    css = brand_css(kit)
    snippet = f"<style id='botz-brand'>{css}</style>"
    updated = re.sub(
        r"<style id=['\"]botz-brand['\"]>[\s\S]*?</style>",
        snippet,
        html,
        count=1,
    )
    if "id='botz-brand'" in updated or 'id="botz-brand"' in updated:
        if updated != html:
            return updated
        return html
    if "</head>" in html:
        return html.replace("</head>", snippet + "</head>", 1)
    return snippet + html


def kit_json(kit: dict) -> str:
    return json.dumps(kit)
