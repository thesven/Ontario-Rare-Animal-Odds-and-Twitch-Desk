"""Run the Node tests for the browser modules, and check that the page uses them."""

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = ROOT / "public"


def test_browser_modules_javascript() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js is needed to test the browser modules"
    tests = sorted(str(path) for path in (ROOT / "tests" / "js").glob("*.test.mjs"))
    assert tests
    result = subprocess.run(
        [node, "--test", *tests], capture_output=True, text=True, check=False, timeout=60
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_good_light_reaches_the_board_the_briefing_and_the_map() -> None:
    app_js = (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")
    assert 'createLightLine(alert, "species-light")' in app_js
    assert 'createLightLine(alert, "hard-card-light")' in app_js
    assert "renderBriefingLight(alert)" in app_js
    assert "setInterval(refreshGoodLight" in app_js

    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="briefing-light-list"' in html

    map_js = (PUBLIC_DIR / "map.js").read_text(encoding="utf-8")
    assert '"icon-rotate": ["get", "bearing"]' in map_js
    assert '"icon-rotation-alignment": "map"' in map_js


def test_good_light_asks_no_other_site() -> None:
    light_js = (PUBLIC_DIR / "light.js").read_text(encoding="utf-8")
    assert "fetch(" not in light_js
    assert "http" not in light_js
    assert "\u2014" not in light_js
    assert "\u2013" not in light_js


def test_light_forecast_is_asked_for_only_by_an_open_briefing() -> None:
    app_js = (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")
    assert app_js.count("requestBriefingForecast(") == 2
    opening = app_js.index("function openBriefingDialog(")
    assert app_js.rindex("requestBriefingForecast(") > opening

    forecast_js = (PUBLIC_DIR / "forecast.js").read_text(encoding="utf-8")
    assert forecast_js.count("https://") == 1
    assert "\u2014" not in forecast_js
    assert "\u2013" not in forecast_js


def test_light_forecast_credits_its_source() -> None:
    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    section = html[html.index('id="briefing-light"') :]
    section = section[: section.index("</section>")]
    assert 'href="https://open-meteo.com/"' in section
    assert "creativecommons.org/licenses/by/4.0/" in section
    assert 'id="briefing-light-status"' in section
