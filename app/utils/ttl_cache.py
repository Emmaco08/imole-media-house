"""Thread-safe, memory-bounded in-process LRU + TTL cache to minimize DB round-trips & RAM usage."""
from __future__ import annotations

from collections import OrderedDict
import threading
import time
from typing import Any, Callable

_LOCK = threading.Lock()
_STORE: OrderedDict[str, tuple[float, int, Any]] = OrderedDict()
_TOTAL_BYTES = 0
_MISSING = object()

MAX_ENTRIES = 256
MAX_TOTAL_BYTES = 6 * 1024 * 1024  # Hard 6 MiB ceiling across all cached payloads
MAX_SINGLE_VALUE_BYTES = 3 * 1024 * 1024


def _is_testing() -> bool:
    try:
        from flask import current_app
        return bool(current_app.config.get('TESTING'))
    except RuntimeError:
        return False


def _estimate_bytes(value: Any) -> int:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return len(value)
    if isinstance(value, str):
        return len(value.encode('utf-8', 'ignore'))
    if isinstance(value, (list, tuple)):
        return 64 + sum(_estimate_bytes(v) for v in value[:16])
    if isinstance(value, dict):
        return 64 + sum(32 + _estimate_bytes(v) for v in list(value.values())[:16])
    return 64


def _evict_locked(now: float) -> None:
    global _TOTAL_BYTES
    expired = [k for k, (exp, _, _) in _STORE.items() if now >= exp]
    for k in expired:
        _, sz, _ = _STORE.pop(k)
        _TOTAL_BYTES = max(0, _TOTAL_BYTES - sz)
    while _STORE and (len(_STORE) > MAX_ENTRIES or _TOTAL_BYTES > MAX_TOTAL_BYTES):
        _, (_, sz, _) = _STORE.popitem(last=False)
        _TOTAL_BYTES = max(0, _TOTAL_BYTES - sz)


def ttl_get(key: str, default: Any = None) -> Any:
    """Return cached value if fresh, else default."""
    global _TOTAL_BYTES
    now = time.monotonic()
    with _LOCK:
        entry = _STORE.get(key)
        if entry is None:
            return default
        expires_at, sz, val = entry
        if now >= expires_at:
            _STORE.pop(key, None)
            _TOTAL_BYTES = max(0, _TOTAL_BYTES - sz)
            return default
        _STORE.move_to_end(key)
        return val


def ttl_set(key: str, value: Any, ttl_seconds: float) -> Any:
    """Store value in bounded LRU+TTL cache."""
    global _TOTAL_BYTES
    sz = _estimate_bytes(value)
    if sz > MAX_SINGLE_VALUE_BYTES:
        return value
    now = time.monotonic()
    expires_at = now + max(0.5, float(ttl_seconds))
    with _LOCK:
        prev = _STORE.pop(key, None)
        if prev is not None:
            _TOTAL_BYTES = max(0, _TOTAL_BYTES - prev[1])
        _STORE[key] = (expires_at, sz, value)
        _TOTAL_BYTES += sz
        _evict_locked(now)
    return value


def ttl_get_or_set(key: str, ttl_seconds: float, loader: Callable[[], Any]) -> Any:
    """Return cached value if fresh, else compute, store, and return. Bypassed in TESTING mode."""
    if _is_testing() or ttl_seconds <= 0:
        return loader()

    cached = ttl_get(key, default=_MISSING)
    if cached is not _MISSING:
        return cached
    val = loader()
    return ttl_set(key, val, ttl_seconds)


def ttl_invalidate(*keys: str) -> None:
    """Invalidate specific keys (or all keys if none passed)."""
    global _TOTAL_BYTES
    with _LOCK:
        if not keys:
            _STORE.clear()
            _TOTAL_BYTES = 0
            return
        for k in keys:
            prev = _STORE.pop(k, None)
            if prev is not None:
                _TOTAL_BYTES = max(0, _TOTAL_BYTES - prev[1])


def ttl_invalidate_prefix(prefix: str) -> None:
    """Invalidate all keys starting with `prefix`."""
    global _TOTAL_BYTES
    if not prefix:
        return
    with _LOCK:
        matched = [k for k in _STORE if k.startswith(prefix)]
        for k in matched:
            prev = _STORE.pop(k, None)
            if prev is not None:
                _TOTAL_BYTES = max(0, _TOTAL_BYTES - prev[1])
