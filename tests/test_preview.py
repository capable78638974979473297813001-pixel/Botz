from botz.preview import (
    DEFAULT_PAGES,
    apply_in_place_change,
    compose_preview,
    fallback_app,
    is_deep_app,
    looks_generic,
)


def test_fallback_is_eight_screen_product():
    html = fallback_app(
        title="Habit Garden",
        summary="A quiet tracker for two people.",
        pages=[],
        prompt="A two-person habit tracker with streaks.",
    )
    assert "<h1 id=\"brand-title\">Habit Garden</h1>" in html
    assert "location.hash" in html
    assert "hashchange" in html
    for name in ("Home", "Records", "People", "Activity", "Reports", "Settings"):
        assert name in html
    assert "/api/records" in html
    assert "CREATE TABLE records" in html
    assert "Welcome to your app" not in html
    assert "lorem ipsum" not in html.lower()
    assert "font-family: Inter" not in html
    assert "Roboto" not in html
    assert is_deep_app(html, DEFAULT_PAGES)


def test_thin_builder_html_is_replaced_by_deep_fallback():
    html = compose_preview(
        title="Habit Garden",
        summary="Quiet tracker.",
        pages=DEFAULT_PAGES,
        prompt="Habits",
        contributions=[
            {
                "role": "builder",
                "content": "<!DOCTYPE html><html><body><h1>Thin</h1><button>Go</button></body></html>",
            }
        ],
    )
    assert "location.hash" in html
    assert "People" in html
    assert ">Thin<" not in html


def test_generic_welcome_is_rejected():
    generic = (
        "<!DOCTYPE html><html><body><h1>Welcome to your app</h1>"
        "<button>Get started in seconds</button></body></html>"
    )
    assert looks_generic(generic)
    html = compose_preview(
        title="Studio",
        summary="Bookings",
        pages=DEFAULT_PAGES,
        prompt="Studio booking",
        contributions=[{"role": "builder", "content": generic}],
    )
    assert "Welcome to your app" not in html
    assert "location.hash" in html


def test_in_place_change_banner():
    base = fallback_app(
        title="Habit Garden",
        summary="Tracker",
        pages=DEFAULT_PAGES,
        prompt="Habits",
    )
    html = apply_in_place_change(base, "Add a weekly recap on Home.")
    assert "Change applied" in html
    assert "weekly recap" in html.lower()
    html2 = compose_preview(
        title="Habit Garden",
        summary="Tracker",
        pages=DEFAULT_PAGES,
        prompt="Habits",
        contributions=[],
        edits=["Add a weekly recap on Home."],
    )
    assert "Change applied" in html2
    assert "In-place edit: Add a weekly recap" in html2
