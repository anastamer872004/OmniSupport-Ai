"""Shared in-memory fakes for async Redis testing without requiring a live Redis server."""


class FakeAsyncRedis:
    """Minimal async Redis stub supporting ping, get/set/delete, locks, and Lua counters."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.kv: dict[str, str] = {}
        self.counters: dict[str, int] = {}

    async def ping(self) -> bool:
        """Simulate Redis PING."""
        if self.fail:
            raise ConnectionError("redis offline")
        return True

    async def get(self, key: str) -> str | None:
        """Simulate Redis GET."""
        if self.fail:
            raise ConnectionError("redis offline")
        return self.kv.get(key)

    async def set(
        self,
        key: str,
        value: str,
        *,
        ex: int | None = None,
        nx: bool = False,
        px: int | None = None,
    ) -> bool:
        """Simulate Redis SET with optional NX exclusivity."""
        _ = (ex, px)
        if self.fail:
            raise ConnectionError("redis offline")
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    async def delete(self, *keys: str) -> int:
        """Simulate Redis DEL."""
        if self.fail:
            raise ConnectionError("redis offline")
        removed = 0
        for key in keys:
            if key in self.kv:
                del self.kv[key]
                removed += 1
        return removed

    async def eval(self, script: str, numkeys: int, *args: str) -> object:
        """Simulate atomic Lua rate-limit counter and lock-release scripts."""
        _ = numkeys
        if self.fail:
            raise ConnectionError("redis offline")
        key = args[0]
        if "INCR" in script:
            self.counters[key] = self.counters.get(key, 0) + 1
            return [self.counters[key], int(args[1])]
        if self.kv.get(key) == args[1]:
            del self.kv[key]
            return 1
        return 0

    async def aclose(self) -> None:
        """No-op async close."""
        return None
