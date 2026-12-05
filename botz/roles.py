"""Role stickiness: a bot only edits files that belong to its role."""

from __future__ import annotations

from botz.domain import RoleViolationError

ROLE_ORDER: tuple[str, ...] = (
    "planner",
    "architect",
    "designer",
    "builder",
    "reviewer",
)

# Exclusive path ownership. Two roles never share a write path.
ROLE_FILES: dict[str, tuple[str, ...]] = {
    "planner": ("spec.json", "product.md"),
    "architect": ("schema.sql", "api.json", "architecture.md"),
    "designer": ("styles.css", "tokens.css", "design.md"),
    "builder": ("index.html", "app.js", "frontend.md"),
    "reviewer": ("review.md",),
}

# First-pass writes only. Extra ROLE_FILES stay owned, not generated on create.
ROLE_PRIMARY: dict[str, str] = {
    "planner": "spec.json",
    "architect": "schema.sql",
    "designer": "styles.css",
    "builder": "index.html",
    "reviewer": "review.md",
}

ROLE_WORK: dict[str, str] = {
    "planner": "product spec, entities, screens, and API needs — not code or CSS",
    "architect": "schema, backend routes, and data contracts — not the visual UI",
    "designer": "visual system, type, color, spacing, CSS — not backend or schema",
    "builder": "frontend that talks to the API — not schema.sql or styles.css",
    "reviewer": "critique only in review.md — never implement or restyle",
}


def normalize_path(path: str) -> str:
    cleaned = (path or "").strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or cleaned.startswith("."):
        raise ValueError(f"Invalid path {path!r}.")
    parts = [part for part in cleaned.split("/") if part]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"Invalid path {path!r}.")
    return "/".join(parts)


def owner_role_for(path: str) -> str | None:
    cleaned = normalize_path(path)
    name = cleaned.rsplit("/", 1)[-1]
    for role, files in ROLE_FILES.items():
        if cleaned in files or name in files:
            return role
        for owned in files:
            if cleaned.endswith("/" + owned):
                return role
    return None


def default_file_for(role: str) -> str:
    files = ROLE_FILES.get(role) or ()
    if not files:
        raise RoleViolationError(role, "(none)", None)
    return files[0]


def assert_role_may_write(role: str, path: str) -> str:
    cleaned = normalize_path(path)
    owner = owner_role_for(cleaned)
    if owner is None or owner != role:
        raise RoleViolationError(role, cleaned, owner)
    return cleaned


def mentioned_files(prompt: str) -> list[str]:
    """Return owned filenames that appear in a user prompt, ROLE_ORDER first."""
    text = (prompt or "").lower()
    found: list[str] = []
    seen: set[str] = set()
    for role in ROLE_ORDER:
        for path in ROLE_FILES.get(role) or ():
            if path.lower() in text and path not in seen:
                found.append(path)
                seen.add(path)
    return found


def path_for_prompt(role: str, prompt: str) -> str:
    """Pick a write path. Prefer this role's mentioned file, else any mention."""
    mentioned = mentioned_files(prompt)
    for path in mentioned:
        if owner_role_for(path) == role:
            return path
    if mentioned:
        return mentioned[0]
    return ROLE_PRIMARY.get(role) or default_file_for(role)


def roles_for_edit(prompt: str) -> tuple[str, ...]:
    """Roles that should run an in-place edit. Filename mentions win."""
    mentioned = mentioned_files(prompt)
    if mentioned:
        wanted = {owner_role_for(path) for path in mentioned}
        return tuple(role for role in ROLE_ORDER if role in wanted)
    return ("designer", "builder")


def role_contract(role: str) -> str:
    files = ", ".join(ROLE_FILES.get(role) or ())
    work = ROLE_WORK.get(role, "stay in role")
    others = []
    for other, owned in ROLE_FILES.items():
        if other == role:
            continue
        others.append(f"{other}: {', '.join(owned)}")
    return (
        f"You are ONLY the {role}. You may write these files: {files}. "
        f"Your work: {work}. "
        "You take an exclusive lock on your file; two bots cannot share a file. "
        "Reject out-of-role work; do not edit another role's files. "
        f"Other ownership: {'; '.join(others)}."
    )
