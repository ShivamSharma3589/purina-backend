"""In-process JSON cache keyed by route + query + user email."""
from __future__ import annotations

import functools
import hashlib
import json
import time
from typing import Any, Callable

from django.conf import settings
from rest_framework.response import Response

_cache: dict[str, tuple[float, bytes]] = {}
_MAX_ENTRIES = 500


def _ttl() -> int:
    return int(settings.CIM_SETTINGS.get("cache_ttl") or 0)


def _evict_expired(ttl: int) -> None:
    cutoff = time.monotonic() - ttl
    for k in [k for k, (ts, _) in _cache.items() if ts < cutoff]:
        del _cache[k]


def cached(route_name: str) -> Callable[..., Any]:
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(request, *args, **kwargs):
            ttl = _ttl()
            if not ttl:
                return fn(request, *args, **kwargs)

            user = getattr(request, "user", None)
            email = getattr(user, "email", None) if user else None
            key_payload = {
                "fn": route_name,
                "q": dict(request.query_params),
                "u": email,
            }
            key = hashlib.md5(
                json.dumps(key_payload, sort_keys=True, default=str).encode()
            ).hexdigest()

            hit = _cache.get(key)
            if hit and (time.monotonic() - hit[0]) < ttl:
                return Response(json.loads(hit[1]))

            result = fn(request, *args, **kwargs)
            if isinstance(result, Response):
                # Render so we can serialise the data deterministically.
                payload = json.dumps(result.data, default=str).encode()
                _cache[key] = (time.monotonic(), payload)
            else:
                payload = json.dumps(result, default=str).encode()
                _cache[key] = (time.monotonic(), payload)
                result = Response(json.loads(payload))

            if len(_cache) > _MAX_ENTRIES:
                _evict_expired(ttl)
            return result

        return wrapper

    return decorator


def cache_stats() -> dict[str, int]:
    ttl = _ttl()
    cutoff = time.monotonic() - ttl
    live = sum(1 for ts, _ in _cache.values() if ts >= cutoff)
    return {"entries": live, "ttl_seconds": ttl}
