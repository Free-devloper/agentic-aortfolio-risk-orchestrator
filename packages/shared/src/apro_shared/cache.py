from __future__ import annotations

import json
from collections.abc import MutableMapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from redis import Redis


class CacheBackend(Protocol):
    def get(self, key: str) -> Any | None:
        ...

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        ...


@dataclass
class InMemoryCache(CacheBackend):
    store: MutableMapping[str, Any] = field(default_factory=dict)

    def get(self, key: str) -> Any | None:
        return self.store.get(key)

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        self.store[key] = value


class RedisCache(CacheBackend):
    def __init__(self, url: str):
        self.client = Redis.from_url(url)

    def get(self, key: str) -> Any | None:
        try:
            payload = self.client.get(key)
        except Exception:
            return None
        if payload is None:
            return None
        return json.loads(payload)

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        try:
            self.client.set(name=key, value=json.dumps(value, default=str), ex=ttl_seconds)
        except Exception:
            return None


def build_cache_backend(redis_url: str | None) -> CacheBackend:
    if not redis_url:
        return InMemoryCache()
    try:
        return RedisCache(redis_url)
    except Exception:
        return InMemoryCache()
