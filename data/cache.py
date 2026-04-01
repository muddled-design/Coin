"""data/cache.py — Shared in-memory TTL cache for market and macro data."""
from datetime import datetime, timedelta

_store: dict = {}


def cache_get(key: str):
    entry = _store.get(key)
    if entry and datetime.now() < entry[1]:
        return entry[0]
    return None


def cache_set(key: str, value, ttl_seconds: int):
    _store[key] = (value, datetime.now() + timedelta(seconds=ttl_seconds))
