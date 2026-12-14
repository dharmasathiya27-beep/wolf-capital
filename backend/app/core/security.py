import hashlib
import hmac
import time
from collections import defaultdict

from redis.asyncio import Redis
from redis.exceptions import RedisError


def verify_password(password: str, encoded: str) -> bool:
    if not password or len(password) > 1024:
        return False
    try:
        algorithm, iterations, salt, expected = encoded.split("$")
        count = int(iterations)
        if algorithm != "pbkdf2_sha256" or not 100000 <= count <= 2000000:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), count)
        return hmac.compare_digest(digest, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


class RateLimitExceeded(Exception):
    pass


class RateLimitUnavailable(Exception):
    pass


class RateGuard:
    def __init__(self, url: str, *, strict: bool, testing: bool = False) -> None:
        self.redis: Redis | None = (
            None
            if testing
            else Redis.from_url(
                url,
                socket_connect_timeout=0.3,
                socket_timeout=0.3,
            )
        )
        self.strict = strict
        self.local: dict[str, tuple[float, int]] = defaultdict(lambda: (0, 0))

    async def check(self, name: str, limit: int, seconds: int = 60) -> None:
        bucket = int(time.time() // seconds)
        key = f"wolf:rate:{name}:{bucket}"
        if self.redis is not None:
            try:
                count = await self.redis.incr(key)
                if count == 1:
                    await self.redis.expire(key, seconds * 2)
                if count > limit:
                    raise RateLimitExceeded
                return
            except RedisError as exc:
                if self.strict:
                    raise RateLimitUnavailable from exc
        now = time.monotonic()
        expires, count = self.local[name]
        if now > expires:
            expires, count = now + seconds, 0
        count += 1
        self.local[name] = (expires, count)
        if count > limit:
            raise RateLimitExceeded

    async def close(self) -> None:
        if self.redis:
            await self.redis.aclose()
