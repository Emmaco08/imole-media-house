"""
Process Memory Guard & Linux glibc Heap Trimmer for Serverless / Low-RAM Containers.

Prevents memory bloat by:
  1. Reading exact process RSS from `/proc/self/status` (microsecond cost).
  2. Running Python GC + `libc.malloc_trim(0)` after heavy audio/AI/image operations
     so freed buffers return immediately to the OS instead of sticking in glibc arenas.
  3. Providing a soft/hard RSS pressure valve checked periodically between requests
     and before launching expensive synthesis jobs.
"""
from __future__ import annotations

import ctypes
import gc
import threading
import time

_LOCK = threading.Lock()
_LAST_TRIM_AT = 0.0
_LAST_CHECK_AT = 0.0
_REQ_COUNTER = 0

try:
    _LIBC = ctypes.CDLL('libc.so.6')
    _MALLOC_TRIM = getattr(_LIBC, 'malloc_trim', None)
    if _MALLOC_TRIM is not None:
        _MALLOC_TRIM.argtypes = [ctypes.c_size_t]
        _MALLOC_TRIM.restype = ctypes.c_int
except Exception:
    _MALLOC_TRIM = None


def get_rss_mb() -> float:
    """Return current process Resident Set Size (VmRSS) in MiB on Linux, else 0.0."""
    try:
        with open('/proc/self/status', 'r', encoding='ascii') as fh:
            for line in fh:
                if line.startswith('VmRSS:'):
                    parts = line.split()
                    if len(parts) >= 2:
                        return round(int(parts[1]) / 1024.0, 1)
    except Exception:
        pass
    return 0.0


def trim_c_heap() -> None:
    """Ask glibc to return free heap pages back to the Linux kernel."""
    if _MALLOC_TRIM is not None:
        try:
            _MALLOC_TRIM(0)
        except Exception:
            pass


def reclaim_memory(aggressive: bool = False, min_interval: float = 1.0) -> float:
    """Run garbage collection + glibc malloc_trim(0). Returns RSS in MiB afterward."""
    global _LAST_TRIM_AT
    now = time.monotonic()
    with _LOCK:
        if not aggressive and (now - _LAST_TRIM_AT) < min_interval:
            return get_rss_mb()
        _LAST_TRIM_AT = now

    if aggressive:
        try:
            from app.utils.ttl_cache import ttl_invalidate_prefix, ttl_invalidate
            ttl_invalidate_prefix('jingle_pcm_')
            ttl_invalidate_prefix('cld_audio:')
            ttl_invalidate('home_html_v1')
        except Exception:
            pass

    try:
        gc.collect()
    except Exception:
        pass
    trim_c_heap()
    return get_rss_mb()


def _detect_container_ram_mb() -> float:
    """Detect container RAM ceiling in MiB (Vercel Fluid = 2048 MiB, Render Free = 512 MiB)."""
    import os
    for path in ('/sys/fs/cgroup/memory.max', '/sys/fs/cgroup/memory/memory.limit_in_bytes'):
        try:
            with open(path, 'r', encoding='ascii') as fh:
                raw = fh.read().strip()
            if raw and raw != 'max':
                val = int(raw)
                # Ignore huge host/unlimited values (> 64 GiB)
                if 128 * 1024 * 1024 <= val <= 64 * 1024 * 1024 * 1024:
                    return val / (1024.0 * 1024.0)
        except Exception:
            pass
    if os.environ.get('VERCEL') or os.environ.get('AWS_LAMBDA_FUNCTION_MEMORY_SIZE'):
        try:
            return float(os.environ.get('AWS_LAMBDA_FUNCTION_MEMORY_SIZE') or 2048)
        except Exception:
            return 2048.0
    return 512.0


def _default_thresholds() -> tuple[float, float, float]:
    """Return (soft_mb, hard_mb, headroom_mb) scaled safely to the container's actual RAM limit."""
    limit_mb = _detect_container_ram_mb()
    if limit_mb >= 1024.0:
        return (
            round(min(1100.0, limit_mb * 0.50), 1),
            round(min(1500.0, limit_mb * 0.70), 1),
            round(min(1450.0, limit_mb * 0.68), 1),
        )
    return (230.0, 310.0, 340.0)


def maybe_guard_memory(soft_mb: float | None = None, hard_mb: float | None = None) -> None:
    """Lightweight per-request RSS watchdog: trims heap automatically before memory builds up."""
    global _REQ_COUNTER, _LAST_CHECK_AT
    _REQ_COUNTER += 1
    now = time.monotonic()
    if (_REQ_COUNTER % 20) != 0 and (now - _LAST_CHECK_AT) < 15.0:
        return
    _LAST_CHECK_AT = now

    def_soft, def_hard, _ = _default_thresholds()
    soft = def_soft if soft_mb is None else soft_mb
    hard = def_hard if hard_mb is None else hard_mb

    rss = get_rss_mb()
    if rss <= 0.0:
        return
    if rss >= hard:
        reclaim_memory(aggressive=True, min_interval=0.0)
    elif rss >= soft:
        reclaim_memory(aggressive=False, min_interval=5.0)


def check_memory_headroom(max_rss_mb: float | None = None) -> bool:
    """Ensure the process has safe RAM headroom before starting an expensive synthesis/AI task."""
    _, _, def_headroom = _default_thresholds()
    ceiling = def_headroom if max_rss_mb is None else max_rss_mb
    rss = get_rss_mb()
    if rss <= 0.0 or rss < ceiling:
        return True
    rss_after = reclaim_memory(aggressive=True, min_interval=0.0)
    return rss_after < ceiling
