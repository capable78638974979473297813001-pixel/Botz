"""Prompt-derived product identity. No canned habit/studio/inventory kits."""

from __future__ import annotations

import hashlib
import re
from typing import Any

# Light, warm palettes only. Never dark-brooding, never purple-to-blue SaaS.
PALETTES: tuple[dict[str, str], ...] = (
    {
        "paper": "#FBF6EE",
        "ink": "#2C241C",
        "muted": "#7A6F63",
        "line": "#E7D9C8",
        "accent": "#D4653A",
        "danger": "#B33A32",
        "card": "#FFFBF5",
    },
    {
        "paper": "#F6F3EA",
        "ink": "#243028",
        "muted": "#6D7870",
        "line": "#DDE3D6",
        "accent": "#3F7A5A",
        "danger": "#A33B32",
        "card": "#FFFEF8",
    },
    {
        "paper": "#FBF4E8",
        "ink": "#2B2218",
        "muted": "#7A6A54",
        "line": "#EAD9C0",
        "accent": "#C9892E",
        "danger": "#A1442C",
        "card": "#FFF8EE",
    },
    {
        "paper": "#F3F6F4",
        "ink": "#1F2A28",
        "muted": "#66736E",
        "line": "#D5E0DA",
        "accent": "#2F6F6A",
        "danger": "#A13D38",
        "card": "#FBFEFC",
    },
    {
        "paper": "#F8F1EE",
        "ink": "#2A221F",
        "muted": "#7A6A66",
        "line": "#E8D6CF",
        "accent": "#C45C48",
        "danger": "#9A3340",
        "card": "#FFF8F5",
    },
    {
        "paper": "#F7F4EC",
        "ink": "#26241C",
        "muted": "#6F6B5C",
        "line": "#DDD8C8",
        "accent": "#6B7A3E",
        "danger": "#A1442C",
        "card": "#FFFDF6",
    },
)

DISPLAY_FACES: tuple[str, ...] = (
    'Palatino, "Palatino Linotype", "Iowan Old Style", Georgia, serif',
    'Georgia, "Iowan Old Style", Palatino, serif',
    '"Iowan Old Style", Palatino, Georgia, serif',
    'Palatino, Georgia, "Times New Roman", serif',
)

LAYOUTS: tuple[str, ...] = ("rail", "top", "split", "stack", "board")

STOP = frozenset(
    """
    a an the for with and or of to in on at by from into over after before
    about as is are was were be been being this that these those it its it's
    my our your their two person people quiet real full stack fullstack app
    apps application system tool tools software platform product workspace
    make build create want need please something simple modern nice
    """.split()
)

EDIT_CUES = (
    "add ",
    "change ",
    "make it",
    "make the",
    "rename",
    "put a",
    "new page",
    "darker",
    "move ",
    "remove ",
    "edit ",
    "apply ",
)

GIVEN = (
    "Ira", "Nell", "Remy", "Suki", "Theo", "Willa", "Omar", "Pia",
    "Jules", "Kei", "Lena", "Moss",
)
FAMILY = (
    "Hart", "Vale", "Quill", "Bram", "Solis", "Pike", "Rowe", "Nash",
    "Bell", "Cho", "Dunn", "Fern",
)
ROLES = ("Owner", "Editor", "Partner", "Lead", "Keeper", "Reviewer")


def _digest(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _pick(seq: tuple, digest: str, offset: int = 0) -> Any:
    index = int(digest[offset : offset + 8], 16) % len(seq)
    return seq[index]


def _words(text: str) -> list[str]:
    return [part for part in re.findall(r"[a-zA-Z][a-zA-Z'-]+", text or "") if part]


def _content_words(text: str) -> list[str]:
    return [word.lower() for word in _words(text) if word.lower() not in STOP]


def singularize(word: str) -> str:
    cleaned = (word or "record").lower()
    if cleaned.endswith("ies") and len(cleaned) > 4:
        return cleaned[:-3] + "y"
    if cleaned.endswith(("ses", "xes", "zes", "ches", "shes")):
        return cleaned[:-2]
    if cleaned.endswith("s") and not cleaned.endswith("ss") and len(cleaned) > 3:
        return cleaned[:-1]
    return cleaned


def pluralize(word: str) -> str:
    cleaned = (word or "record").lower()
    if cleaned.endswith("s") and not cleaned.endswith("ss"):
        return cleaned
    if cleaned.endswith("y") and cleaned[-2:-1] not in "aeiou":
        return cleaned[:-1] + "ies"
    if cleaned.endswith(("s", "x", "z", "ch", "sh")):
        return cleaned + "es"
    return cleaned + "s"


def infer_noun(prompt: str, title: str = "") -> tuple[str, str]:
    hay = f"{prompt} {title}".strip()
    lower = hay.lower()
    match = re.search(
        r"(booking|session|appointment|habit|streak|inventory|recipe|dish|"
        r"note|notes|task|ticket|order|shift|plot|scene|episode)",
        lower,
    )
    if match:
        noun = singularize(match.group(1))
        return noun, pluralize(noun)
    match = re.search(
        r"([a-z][a-z-]+)\s+(tracker|board|ledger|manager|planner|log|"
        r"catalog|catalogue|register|inbox)",
        lower,
    )
    if match:
        noun = singularize(match.group(1).replace("-", " ").split()[-1])
        return noun, pluralize(noun)
    words = _content_words(hay)
    if words:
        noun = singularize(words[0])
        return noun, pluralize(noun)
    return "record", "records"


def title_from_prompt(prompt: str, fallback: str = "") -> str:
    words = _words(prompt)
    keep = [word for word in words if word.lower() not in STOP][:4]
    if keep:
        return " ".join(word[:1].upper() + word[1:] for word in keep)[:60]
    cleaned = (fallback or prompt or "Untitled app").strip()
    return cleaned[:60] or "Untitled app"


def _people(digest: str, noun: str, prompt: str = "") -> list[dict[str, str]]:
    people = []
    domain = (noun[:1].upper() + noun[1:]) if noun else "Owner"
    words = _content_words(prompt) or [noun]
    for index in range(3):
        given = GIVEN[(int(digest[index * 2 : index * 2 + 2], 16) + index) % len(GIVEN)]
        family = FAMILY[(int(digest[index * 2 + 4 : index * 2 + 6], 16) + index) % len(FAMILY)]
        role = ROLES[(int(digest[8 + index], 16) + index) % len(ROLES)]
        if index == 0:
            role = domain
        elif index == 1 and words:
            bit = words[min(1, len(words) - 1)]
            role = bit[:1].upper() + bit[1:]
        handle = f"{given.lower()}.{family.lower()}"
        people.append(
            {
                "id": f"p{index + 1}",
                "name": f"{given} {family}",
                "role": role,
                "email": f"{handle}@{pluralize(noun)}.app",
            }
        )
    return people


STATUS_PACKS: tuple[tuple[str, str, str], ...] = (
    ("open", "busy", "done"),
    ("active", "waiting", "closed"),
    ("ready", "held", "sent"),
    ("booked", "waitlist", "done"),
    ("in", "low", "out"),
)


def _statuses(digest: str) -> tuple[str, str, str]:
    return _pick(STATUS_PACKS, digest, 32)


def _seeds(prompt: str, title: str, digest: str, people: list[dict[str, str]]) -> list[dict[str, str]]:
    hint = (prompt or title or "workspace").strip()
    phrases = [part.strip(" .") for part in re.split(r"[,.;]+", hint) if len(part.strip()) > 3]
    fragments = phrases[:4] or [hint[:48] or "Opening note"]
    words = _content_words(hint) or ["note"]
    statuses = _statuses(digest) + (_statuses(digest)[0],)
    records = []
    for index in range(8):
        base = fragments[index % len(fragments)]
        owner = people[index % len(people)]["name"]
        spin = ("now", "today", "this week", "held", "shared", "quiet", "open", "follow-up")[index]
        bit = words[index % len(words)]
        title_text = f"{base[:34]} · {bit} · {spin}"
        records.append(
            {
                "id": f"r{index + 1}",
                "title": title_text[:72],
                "status": statuses[index % len(statuses)],
                "owner": owner,
                "notes": f"{hint[:90]} — {spin}.",
            }
        )
    return records


def _columns(plural: str, prompt: str) -> list[str]:
    cap = plural[:1].upper() + plural[1:]
    mid = "Status"
    for word in _content_words(prompt):
        if word in {singularize(plural), plural}:
            continue
        mid = word[:1].upper() + word[1:]
        break
    return [cap, mid, "Owner"]


def _pages(noun: str, plural: str, prompt: str) -> list[dict[str, str]]:
    cap_n = noun[:1].upper() + noun[1:]
    cap_p = plural[:1].upper() + plural[1:]
    gist = (prompt or cap_p).strip()[:72]
    return [
        {"name": "Home", "purpose": f"Today on {gist}."},
        {"name": cap_p, "purpose": f"Search and sort every {noun}."},
        {"name": cap_n, "purpose": f"Open one {noun} and edit it."},
        {"name": "New", "purpose": f"Create a {noun}."},
        {"name": "People", "purpose": "Who can see and change this workspace."},
        {"name": "Activity", "purpose": "What changed, and when."},
        {"name": "Reports", "purpose": f"A plain reading of {plural}."},
        {"name": "Settings", "purpose": "Name, appearance, danger zone."},
    ]


def _routes(plural: str, noun: str) -> list[dict[str, str]]:
    base = f"/api/{plural}"
    return [
        {"method": "GET", "path": base, "purpose": f"List {plural}"},
        {"method": "POST", "path": base, "purpose": f"Create a {noun}"},
        {"method": "GET", "path": f"{base}/:id", "purpose": f"Fetch one {noun}"},
        {"method": "PATCH", "path": f"{base}/:id", "purpose": f"Update a {noun}"},
        {"method": "DELETE", "path": f"{base}/:id", "purpose": f"Remove a {noun}"},
        {"method": "GET", "path": "/api/people", "purpose": "List people"},
        {"method": "GET", "path": "/api/activity", "purpose": "Audit trail"},
        {"method": "GET", "path": "/api/reports", "purpose": "Aggregates"},
    ]


def _schema(plural: str) -> str:
    return (
        f"CREATE TABLE {plural} (\n"
        "  id TEXT PRIMARY KEY,\n"
        "  title TEXT NOT NULL,\n"
        "  status TEXT NOT NULL,\n"
        "  owner TEXT,\n"
        "  notes TEXT\n"
        ");\n"
        "CREATE TABLE people (\n"
        "  id TEXT PRIMARY KEY,\n"
        "  name TEXT NOT NULL,\n"
        "  role TEXT,\n"
        "  email TEXT\n"
        ");\n"
        "CREATE TABLE activity (\n"
        "  id TEXT PRIMARY KEY,\n"
        "  at TEXT,\n"
        "  text TEXT\n"
        ");"
    )


def derive_product(prompt: str, title: str = "") -> dict[str, Any]:
    """Unique identity for this prompt. Deterministic, never a canned kit."""
    digest = _digest(f"{prompt}\n{title}")
    noun, plural = infer_noun(prompt, title)
    palette = dict(_pick(PALETTES, digest, 0))
    people = _people(digest, noun, prompt)
    resolved_title = (title or "").strip() or title_from_prompt(prompt)
    summary = (prompt or resolved_title).strip()[:220]
    return {
        "id": "derived",
        "digest": digest[:12],
        "title": resolved_title,
        "summary": summary,
        "noun": noun,
        "plural": plural,
        "list_slug": plural,
        "detail_slug": noun,
        "layout": _pick(LAYOUTS, digest, 24),
        "display": _pick(DISPLAY_FACES, digest, 16),
        "home_label": f"Today in {plural}",
        "columns": _columns(plural, prompt),
        "pages": _pages(noun, plural, prompt),
        "entities": [
            {
                "name": noun[:1].upper() + noun[1:],
                "fields": ["title", "status", "owner", "notes"],
            },
            {"name": "Person", "fields": ["name", "role", "email"]},
        ],
        "routes": _routes(plural, noun),
        "schema": _schema(plural),
        "people": people,
        "records": _seeds(prompt, resolved_title, digest, people),
        "statuses": list(_statuses(digest)),
        **palette,
    }


def looks_like_spoken_edit(transcript: str) -> bool:
    lower = f" {transcript.strip().lower()} "
    return any(cue in lower for cue in EDIT_CUES)


def generic_pages(pages: list[dict] | None) -> bool:
    names = {str(item.get("name") or "") for item in (pages or []) if isinstance(item, dict)}
    if len(names) < 8:
        return True
    return names <= {"Home", "Records", "Record", "New", "People", "Activity", "Reports", "Settings"}


def generic_routes(routes: list[dict] | None) -> bool:
    if not routes or len(routes) < 6:
        return True
    paths = " ".join(str(item.get("path") or "") for item in routes if isinstance(item, dict))
    return "/api/records" in paths


def specialize(
    *,
    prompt: str,
    title: str,
    pages: list[dict] | None,
    entities: list[dict] | None,
    routes: list[dict] | None,
) -> tuple[list[dict], list[dict], list[dict], dict]:
    product = derive_product(prompt, title)
    next_pages = product["pages"] if generic_pages(pages) else list(pages or [])
    next_entities = (
        product["entities"] if not entities or len(entities) < 2 else list(entities)
    )
    next_routes = product["routes"] if generic_routes(routes) else list(routes or [])
    return next_pages, next_entities, next_routes, product
