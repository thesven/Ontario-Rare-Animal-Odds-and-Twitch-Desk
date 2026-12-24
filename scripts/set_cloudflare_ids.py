"""Fill the placeholder KV and D1 IDs in wrangler.jsonc from environment variables.

wrangler.jsonc keeps placeholder IDs so account-specific ones stay out of the repo. Cloudflare
Workers Builds runs this before deploying. It exits non-zero, which stops the build, unless both
real IDs are present and each placeholder appears exactly once.
"""

import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

WRANGLER_CONFIG = Path(__file__).resolve().parent.parent / "wrangler.jsonc"

# Environment variable -> (key and placeholder in wrangler.jsonc, shape of a real ID)
_IDS: dict[str, tuple[str, str, str]] = {
    "BOARD_KV_ID": ("id", "0" * 32, r"[0-9a-f]{32}"),
    "TWITCH_DESK_D1_ID": (
        "database_id",
        "00000000-0000-0000-0000-000000000000",
        r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}",
    ),
}


def fill_ids(config_text: str, env: Mapping[str, str]) -> str:
    """Return config_text with both placeholder IDs replaced, or raise ValueError."""
    for variable, (key, placeholder, shape) in _IDS.items():
        value = env.get(variable, "").strip()
        if value == placeholder or not re.fullmatch(shape, value):
            raise ValueError(f"{variable} is missing or is not a valid ID")
        entry = f'"{key}": "{placeholder}"'
        if config_text.count(entry) != 1:
            raise ValueError(f'expected exactly one placeholder "{key}" in wrangler.jsonc')
        config_text = config_text.replace(entry, f'"{key}": "{value}"')
    return config_text


def main() -> int:
    """Rewrite wrangler.jsonc in place and return a process exit code."""
    try:
        filled = fill_ids(WRANGLER_CONFIG.read_text(encoding="utf-8"), os.environ)
    except ValueError as exc:
        print(f"Not deploying: {exc}", file=sys.stderr)
        return 1
    WRANGLER_CONFIG.write_text(filled, encoding="utf-8")
    print("Filled the KV and D1 IDs in wrangler.jsonc")
    return 0


if __name__ == "__main__":
    sys.exit(main())
