"""Prompt-aware product kits so generated apps are not one generic ledger."""

from __future__ import annotations

from botz.design import TOKENS

_DEFAULT_PAGES = (
    "Home",
    "Records",
    "Record",
    "New",
    "People",
    "Activity",
    "Reports",
    "Settings",
)


def _pages(noun: str, plural: str, list_purpose: str) -> list[dict[str, str]]:
    cap_n = noun[:1].upper() + noun[1:]
    cap_p = plural[:1].upper() + plural[1:]
    return [
        {"name": "Home", "purpose": f"Dashboard for {plural}."},
        {"name": cap_p, "purpose": list_purpose},
        {"name": cap_n, "purpose": f"Detail and edit one {noun}."},
        {"name": "New", "purpose": f"Create a {noun}."},
        {"name": "People", "purpose": "Members and roles."},
        {"name": "Activity", "purpose": "Audit trail of changes."},
        {"name": "Reports", "purpose": f"Summaries over {plural}."},
        {"name": "Settings", "purpose": "Workspace name, appearance, danger zone."},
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


def _kit(
    *,
    kit_id: str,
    match: tuple[str, ...],
    noun: str,
    plural: str,
    list_purpose: str,
    accent: str,
    columns: list[str],
    stems: tuple[tuple[str, str, str], ...],
    people: list[dict[str, str]],
    home_label: str,
) -> dict:
    return {
        "id": kit_id,
        "match": match,
        "noun": noun,
        "plural": plural,
        "list_slug": plural,
        "detail_slug": noun,
        "accent": accent,
        "columns": columns,
        "home_label": home_label,
        "pages": _pages(noun, plural, list_purpose),
        "entities": [
            {"name": noun[:1].upper() + noun[1:], "fields": ["title", "status", "owner", "notes"]},
            {"name": "Person", "fields": ["name", "role", "email"]},
        ],
        "routes": _routes(plural, noun),
        "schema": _schema(plural),
        "stems": stems,
        "people": people,
    }


KITS: tuple[dict, ...] = (
    _kit(
        kit_id="habits",
        match=("habit", "streak", "tracker"),
        noun="habit",
        plural="habits",
        list_purpose="Searchable list of habits and streaks.",
        accent="#2f4a3c",
        columns=["Habit", "Status", "Owner"],
        home_label="This week's streaks",
        stems=(
            ("Morning stretch", "on-track", "Ada"),
            ("No screens after nine", "at-risk", "Bo"),
            ("Walk the block", "on-track", "Ada"),
            ("Write one paragraph", "paused", "Bo"),
            ("Water first", "on-track", "Ada"),
            ("Inbox to zero Friday", "at-risk", "Bo"),
            ("Weekly recap", "on-track", "Nia"),
            ("Shared check-in", "on-track", "Ada"),
        ),
        people=[
            {"id": "p1", "name": "Ada Morse", "role": "Owner", "email": "ada@garden"},
            {"id": "p2", "name": "Bo Ellison", "role": "Partner", "email": "bo@garden"},
            {"id": "p3", "name": "Nia Park", "role": "Coach", "email": "nia@garden"},
        ],
    ),
    _kit(
        kit_id="studio",
        match=("studio", "book", "session", "appointment", "kiln", "room"),
        noun="booking",
        plural="bookings",
        list_purpose="Sessions on the board this week.",
        accent="#1f5c4d",
        columns=["Session", "Status", "Room"],
        home_label="On the board",
        stems=(
            ("Morning pottery", "on-track", "Kiln A"),
            ("Glaze clinic", "at-risk", "North loft"),
            ("Private throwing", "on-track", "Wheel 3"),
            ("Firing load", "paused", "Kiln B"),
            ("Open studio", "on-track", "Yard"),
            ("Photo day", "at-risk", "Window bay"),
            ("Member critique", "on-track", "North loft"),
            ("Clay delivery", "on-track", "Dock"),
        ),
        people=[
            {"id": "p1", "name": "Ivy Chen", "role": "Studio lead", "email": "ivy@yard"},
            {"id": "p2", "name": "Jules Orth", "role": "Technician", "email": "jules@yard"},
            {"id": "p3", "name": "Samir Cole", "role": "Front of house", "email": "samir@yard"},
        ],
    ),
    _kit(
        kit_id="inventory",
        match=("inventory", "stock", "ledger", "warehouse", "sku"),
        noun="item",
        plural="items",
        list_purpose="Stock on hand, by bin.",
        accent="#3d4a5c",
        columns=["Item", "Status", "Bin"],
        home_label="Bins that need eyes",
        stems=(
            ("Oak slats 2.4m", "on-track", "A-12"),
            ("Brass pulls", "at-risk", "B-03"),
            ("Linseed oil", "on-track", "C-01"),
            ("Canvas drop cloths", "paused", "D-08"),
            ("Spare blades", "on-track", "A-14"),
            ("Wax bricks", "at-risk", "C-04"),
            ("Crate labels", "on-track", "Dock"),
            ("Packing tape", "on-track", "Dock"),
        ),
        people=[
            {"id": "p1", "name": "Ren Alvarez", "role": "Floor lead", "email": "ren@yard"},
            {"id": "p2", "name": "Pat Okonkwo", "role": "Receiving", "email": "pat@yard"},
            {"id": "p3", "name": "Chris Bell", "role": "Counts", "email": "chris@yard"},
        ],
    ),
    _kit(
        kit_id="kitchen",
        match=("chef", "kitchen", "recipe", "menu", "service", "dish"),
        noun="dish",
        plural="dishes",
        list_purpose="Menu items in service.",
        accent="#a34a2a",
        columns=["Dish", "Status", "Station"],
        home_label="Tonight's board",
        stems=(
            ("Celery root velouté", "on-track", "Soup"),
            ("Dry-aged rib", "at-risk", "Grill"),
            ("Little gem salad", "on-track", "Garde"),
            ("Brown butter sole", "paused", "Fish"),
            ("Bitter chocolate tart", "on-track", "Pastry"),
            ("House bread", "on-track", "Pastry"),
            ("Pickled beets", "at-risk", "Garde"),
            ("Staff meal lentils", "on-track", "Hot"),
        ),
        people=[
            {"id": "p1", "name": "Maren Sol", "role": "Chef", "email": "maren@line"},
            {"id": "p2", "name": "Theo Nash", "role": "Sous", "email": "theo@line"},
            {"id": "p3", "name": "Priya Sen", "role": "Pastry", "email": "priya@line"},
        ],
    ),
)

DEFAULT_KIT = _kit(
    kit_id="records",
    match=(),
    noun="record",
    plural="records",
    list_purpose="Searchable list of primary records.",
    accent=str(TOKENS["accent"]),
    columns=["Title", "Status", "Owner"],
    home_label="This week",
    stems=(
        ("Opening item", "on-track", "Ada"),
        ("Needs a look", "at-risk", "Bo"),
        ("Quiet follow-up", "on-track", "Ada"),
        ("Paused thread", "paused", "Bo"),
        ("Weekly recap", "on-track", "Nia"),
        ("Shared check-in", "on-track", "Ada"),
        ("Archive candidate", "at-risk", "Bo"),
        ("New intake", "on-track", "Ada"),
    ),
    people=[
        {"id": "p1", "name": "Ada Morse", "role": "Owner", "email": "ada@studio"},
        {"id": "p2", "name": "Bo Ellison", "role": "Editor", "email": "bo@studio"},
        {"id": "p3", "name": "Nia Park", "role": "Reviewer", "email": "nia@studio"},
    ],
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


def pick_kit(prompt: str, title: str = "") -> dict:
    hay = f"{prompt} {title}".lower()
    for kit in KITS:
        if any(word in hay for word in kit["match"]):
            return kit
    return DEFAULT_KIT


def looks_like_spoken_edit(transcript: str) -> bool:
    lower = f" {transcript.strip().lower()} "
    return any(cue in lower for cue in EDIT_CUES)


def generic_pages(pages: list[dict] | None) -> bool:
    names = {str(item.get("name") or "") for item in (pages or []) if isinstance(item, dict)}
    if len(names) < 8:
        return True
    return names <= set(_DEFAULT_PAGES)


def generic_routes(routes: list[dict] | None) -> bool:
    if not routes or len(routes) < 6:
        return True
    paths = " ".join(str(item.get("path") or "") for item in routes if isinstance(item, dict))
    return "/api/records" in paths and "bookings" not in paths and "habits" not in paths


def seed_records(kit: dict, prompt: str, title: str) -> list[dict[str, str]]:
    hint = (prompt or title or "workspace").strip()[:72]
    records = []
    for index, (name, status, owner) in enumerate(kit["stems"], start=1):
        records.append(
            {
                "id": f"r{index}",
                "title": name,
                "status": status,
                "owner": owner,
                "notes": f"{hint} — {name.lower()}.",
            }
        )
    return records


def specialize(
    *,
    prompt: str,
    title: str,
    pages: list[dict] | None,
    entities: list[dict] | None,
    routes: list[dict] | None,
) -> tuple[list[dict], list[dict], list[dict], dict]:
    kit = pick_kit(prompt, title)
    next_pages = kit["pages"] if generic_pages(pages) else list(pages or [])
    next_entities = kit["entities"] if not entities or len(entities) < 2 else list(entities)
    next_routes = kit["routes"] if generic_routes(routes) else list(routes or [])
    return next_pages, next_entities, next_routes, kit
