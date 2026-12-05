"""Hard-coded UI rules bound into every generation.

These are engine skills, not README wishes. Prompts, graph nodes, the
product chrome, and the unique composer all load this module.
"""

from __future__ import annotations

from pathlib import Path

SKILLS_DIR = Path(__file__).parent / "skills"
UI_SKILL_NAME = "ui"

# Short rules injected into graph prompts. Tests assert these strings are used.
DESIGN_RULES: tuple[str, ...] = (
    "Generated UIs must not look generic or AI-made.",
    "Full-stack app: backend + frontend + data, not a toy landing page.",
    "Display type must be a serif pairing (Palatino, Iowan, or Georgia), never Inter/Roboto/Arial as the headline face.",
    "No purple-to-blue SaaS gradients, glassmorphism, or emoji feature grids.",
    "No centered Welcome-to-your-app heroes or three equal icon cards.",
    "Use paper, ink, one accent, one danger. 8px spacing. Distinct layout: left rail, top pills, right split, stacked column, or dense board.",
    "Working records, forms, and routes in the product — schema lives in Settings, never App/API/Data demo tabs.",
    "At least eight named screens with hash routes, seed records, search, detail, people, activity, reports, and settings.",
    "Product chrome is light, warm, and airy — never dark-brooding.",
    "Each generated app is unique to the prompt. Never reuse a habit, studio, or inventory kit.",
    "Layout language: prompt-first home, chat beside a live preview canvas, prompt dock for edits.",
)

FORBIDDEN_UI: tuple[str, ...] = (
    "Inter",
    "Roboto",
    "purple-to-blue",
    "Welcome to your app",
    "emoji feature",
    "lorem ipsum",
    "rounded-2xl",
    "dark-brooding",
    "Ada Morse",
    "Morning pottery",
)

# Product chrome: light messaging shell (Follow system / Light / Dark).
# Generated apps still pick their own paper/ink from the prompt.
TOKENS = {
    "paper": "#F4F4F1",
    "ink": "#1C1C19",
    "muted": "#6F6F68",
    "line": "#DDDDD7",
    "accent": "#2C2C28",
    "danger": "#B42318",
    "card": "#FFFFFF",
    "display": 'ui-sans-serif, "Segoe UI", "Helvetica Neue", system-ui, sans-serif',
    "ui": 'ui-sans-serif, "Segoe UI", "Helvetica Neue", system-ui, sans-serif',
}


def load_skill(name: str) -> str:
    path = SKILLS_DIR / f"{name}.md"
    return path.read_text(encoding="utf-8")


def ui_skill_text() -> str:
    return load_skill(UI_SKILL_NAME)


def ui_contract() -> str:
    """Block bound into designer, builder, and assemble prompts."""
    rules = "\n".join(f"- {rule}" for rule in DESIGN_RULES)
    forbidden = ", ".join(FORBIDDEN_UI)
    return (
        "UI SKILL (mandatory, not optional):\n"
        f"{ui_skill_text().strip()}\n\n"
        f"Rules:\n{rules}\n"
        f"Forbidden cues: {forbidden}."
    )
