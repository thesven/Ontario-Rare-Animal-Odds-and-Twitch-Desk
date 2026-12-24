"""Unit tests for filling wrangler.jsonc resource IDs at build time."""

import runpy
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_CONFIG = (_ROOT / "wrangler.jsonc").read_text(encoding="utf-8")
fill_ids = runpy.run_path(str(_ROOT / "scripts" / "set_cloudflare_ids.py"))["fill_ids"]

_KV_ID = "0123456789abcdef0123456789abcdef"
_D1_ID = "01234567-89ab-cdef-0123-456789abcdef"
_ENV = {"BOARD_KV_ID": _KV_ID, "TWITCH_DESK_D1_ID": _D1_ID}


def test_fill_ids_changes_only_the_two_placeholder_lines() -> None:
    filled = fill_ids(_CONFIG, _ENV)
    changed = [
        new.strip()
        for old, new in zip(_CONFIG.splitlines(), filled.splitlines(), strict=True)
        if old != new
    ]
    assert changed == [f'"id": "{_KV_ID}"', f'"database_id": "{_D1_ID}",']


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"BOARD_KV_ID": _KV_ID},
        {**_ENV, "BOARD_KV_ID": "0" * 32},
        {**_ENV, "TWITCH_DESK_D1_ID": "not-an-id"},
        {**_ENV, "BOARD_KV_ID": _D1_ID},
    ],
)
def test_fill_ids_rejects_missing_or_malformed_ids(env: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="missing or is not a valid ID"):
        fill_ids(_CONFIG, env)


def test_fill_ids_rejects_config_without_placeholders() -> None:
    with pytest.raises(ValueError, match="exactly one placeholder"):
        fill_ids(fill_ids(_CONFIG, _ENV), _ENV)
