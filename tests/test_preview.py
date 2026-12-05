from botz.preview import (
    apply_in_place_change,
    compose_preview,
    extract_html,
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


def test_extract_html_strips_openrouter_wrapper():
    fenced = "Here you go.\n```html\n<!DOCTYPE html><html><body>Hi</body></html>\n```\nEnjoy"
    assert extract_html(fenced).startswith("<!DOCTYPE html>")
    assert "Enjoy" not in extract_html(fenced)
    bare = "Sure!\n<!DOCTYPE html><html><body>Hi</body></html>\nThanks"
    assert extract_html(bare).startswith("<!DOCTYPE html>")
    assert "Thanks" not in extract_html(bare)


def test_openrouter_crew_html_lands_in_preview():
    inner = (
        "<!DOCTYPE html><html><body>"
        "<h1>Yard bookings</h1>"
        "<nav><button>Home</button><button>Bookings</button><button>People</button></nav>"
        "<form><input name='title'><button>Save</button></form>"
        "<script>localStorage.setItem('yard','1'); location.hash='home';</script>"
        "</body></html>"
    )
    wrapped = "Sure, here is the app:\n```html\n" + inner + "\n```\nLet me know if you want edits."
    html = compose_preview(
        title="Yard bookings",
        summary="Kiln slots",
        pages=[],
        prompt="A studio booking system for a pottery yard.",
        contributions=[{"role": "builder", "content": wrapped}],
    )
    assert "Yard bookings" in html
    assert "Sure, here is" not in html
    assert "Let me know" not in html


def test_unique_crew_html_without_planner_names_still_lands():
    body = (
        "<!DOCTYPE html><html><head><title>Clay yard</title></head><body>"
        "<h1>Clay yard</h1>"
        "<p>Kiln 3 is booked Friday for the cone 6 load.</p>"
        "<form><label>Firing<input name='title'></label><button type='submit'>Book kiln</button></form>"
        "<form><label>Notes<textarea name='notes'></textarea></label><button>Save</button></form>"
        "<button>People</button><button>Activity</button>"
        "<script>localStorage.setItem('clay-yard', JSON.stringify({slots:4}));</script>"
        + ("<p>Shelf bisque, glaze, and pickup notes for this week.</p>" * 8)
        + "</body></html>"
    )
    assert is_deep_app(body)
    html = compose_preview(
        title="Clay yard",
        summary="Kiln book",
        pages=[{"name": "Home"}, {"name": "Records"}],
        prompt="A studio booking system for a pottery yard.",
        contributions=[{"role": "builder", "content": body}],
    )
    assert "Kiln 3 is booked Friday" in html
    assert "Book kiln" in html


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


def test_rewritten_html_skips_banner():
    html = (
        "<!DOCTYPE html><html><body>"
        "<h1>Yard</h1><p>weekly recap on the board</p>"
        "<button>Go</button></body></html>"
    )
    out = apply_in_place_change(html, "Add a weekly recap on Home.")
    assert out == html
    assert "botz-change" not in out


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
    assert "botz-change" in html
    assert "weekly recap" in html.lower()
    assert "#FFE9C8" in html
    html2 = compose_preview(
        title=product["title"],
        summary=product["summary"],
        pages=product["pages"],
        prompt=prompt,
        contributions=[],
        edits=["Add a weekly recap on Home."],
    )
    assert "weekly recap" in html2.lower()
    assert "Schema and API routes published" not in html2
