"""Vulture whitelist for Cloudflare Python Worker runtime entrypoints."""

from entry import Default

_ = (Default, Default.fetch, Default.scheduled)
