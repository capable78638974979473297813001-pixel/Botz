from botz.preview import (
    apply_in_place_change,
    compose_preview,
    fallback_app,
    is_deep_app,
    looks_generic,
)
from botz.product import derive_product


def test_fallback_is_eight_screen_product():
    prompt = "A two-person habit tracker with streaks."
    product = derive_product(prompt)
    html = fallback_app(
        title=product["title"],
        summary=product["summary"],
        pages=[],
        prompt=prompt,
    )
    assert f'<h1 id="brand-title">{product["title"]}</h1>' in html
    assert "location.hash" in html
    assert "hashchange" in html
    for name in ("Home", "Habits", "People", "Activity", "Reports", "Settings"):
        assert name in html
    assert "/api/habits" in html
    assert "CREATE TABLE habits" in html
    assert "Welcome to your app" not in html
    assert "Live workspace" not in html
    assert "on-track" not in html
    assert "data-layer" not in html
    assert "class='cards'" in html or 'class="cards"' in html
    assert "lorem ipsum" not in html.lower()
    assert "font-family: Inter" not in html
    assert "Roboto" not in html
    assert "Ada Morse" not in html
    assert is_deep_app(html, product["pages"])


def test_thin_builder_html_is_replaced_by_deep_fallback():
    html = compose_preview(
        title="Habit Tracker",
        summary="Quiet tracker.",
        pages=[],
        prompt="A two-person habit tracker with streaks.",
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
        pages=[],
        prompt="A studio booking system.",
        contributions=[{"role": "builder", "content": generic}],
    )
    assert "Welcome to your app" not in html
    assert "location.hash" in html


def test_two_prompts_do_not_share_seed_copy():
    habit = fallback_app(title="", summary="", pages=[], prompt="A two-person habit tracker with streaks.")
    studio = fallback_app(title="", summary="", pages=[], prompt="A studio booking system.")
    assert "Morning pottery" not in habit
    assert "Morning pottery" not in studio
    assert derive_product("A two-person habit tracker with streaks.")["records"][0]["title"] != (
        derive_product("A studio booking system.")["records"][0]["title"]
    )


def test_in_place_change_banner():
    prompt = "A two-person habit tracker with streaks."
    product = derive_product(prompt)
    base = fallback_app(
        title=product["title"],
        summary=product["summary"],
        pages=product["pages"],
        prompt=prompt,
    )
    html = apply_in_place_change(base, "Add a weekly recap on Home.")
    assert "Change applied" in html
    assert "weekly recap" in html.lower()
    html2 = compose_preview(
        title=product["title"],
        summary=product["summary"],
        pages=product["pages"],
        prompt=prompt,
        contributions=[],
        edits=["Add a weekly recap on Home."],
    )
    assert "Change applied" in html2
    assert "In-place edit: Add a weekly recap" in html2
