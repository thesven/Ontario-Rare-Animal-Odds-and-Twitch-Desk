"""Structural contract tests for static frontend assets in public/."""

from pathlib import Path

from twitch_desk.config import ONTARIO_REGIONS

PUBLIC_DIR = Path(__file__).resolve().parent.parent / "public"


def test_index_html_semantic_structure_and_native_dialog() -> None:
    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")

    assert '<meta name="color-scheme" content="dark"' in html
    assert '<search class="controls-search">' in html
    assert '<label for="alert-search"' in html
    assert '<label for="alert-sort"' in html
    assert 'closedby="any"' in html
    assert "<dialog" in html
    assert 'role="dialog"' not in html
    assert "aria-modal" not in html
    assert "onclick=" not in html
    assert 'src="/app.js"' in html


def test_styles_css_modern_dialog_scroll_containment_and_tokens() -> None:
    css = (PUBLIC_DIR / "styles.css").read_text(encoding="utf-8")

    assert "color-scheme: dark;" in css
    assert "dialog.briefing-drawer:modal" in css
    assert "overscroll-behavior: contain;" in css
    assert "dialog.briefing-drawer::backdrop" in css
    assert "overflow: hidden;" in css
    assert "tabular-nums" in css
    assert "100dvh" in css


def test_app_js_covers_all_9_regions_and_modern_apis() -> None:
    js = (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")

    for region in ONTARIO_REGIONS:
        assert region in js
    assert 'fetch("/api/board"' in js
    assert "AbortSignal.timeout" in js
    assert ".toSorted(" in js
    assert "replaceChildren(" in js
    assert "America/Toronto" in js
    assert "showModal()" in js
    assert "closedBy" in js
