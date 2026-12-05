"""Hard-coded UI rules bound into every generation.

These are engine skills, not README wishes. Prompts, graph nodes, and the
fallback preview all load this module.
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
    "Use paper, ink, one accent, one danger. 8px spacing. Rail plus main workspace.",
    "Preview must expose App, API, and Data — not a no-code widget.",
    "At least eight named screens with hash routes, seed records, search, detail, people, activity, reports, and settings.",
)

FORBIDDEN_UI: tuple[str, ...] = (
    "Inter",
    "Roboto",
    "purple-to-blue",
    "Welcome to your app",
    "emoji feature",
    "lorem ipsum",
    "rounded-2xl",
)

TOKENS = {
    "paper": "#f4efe4",
    "ink": "#1c1712",
    "muted": "#6d6458",
    "line": "#d7cec0",
    "accent": "#2f4a3c",
    "danger": "#9a3b28",
    "card": "#fffaf1",
    "display": 'Palatino, "Palatino Linotype", "Iowan Old Style", Georgia, serif',
    "ui": 'ui-sans-serif, system-ui, sans-serif',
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
