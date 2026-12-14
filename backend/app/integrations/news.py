"""Read explicitly permitted official RSS feeds; untrusted article text is not fetched."""

import hashlib
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree

import httpx

from .base import ProviderError, RateLimiter, with_retry
from .schemas import utc_now

FEEDS = {"sec_press_releases": "https://www.sec.gov/news/pressreleases.rss"}


def parse_feed(content: bytes, source: str) -> list[dict[str, Any]]:
    if (
        len(content) > 2_000_000
        or b"\x00" in content
        or b"<!DOCTYPE" in content.upper()
        or b"<!ENTITY" in content.upper()
    ):
        raise ProviderError("RSS feed is oversized or contains prohibited XML declarations")
    try:
        tree = ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        raise ProviderError("Official RSS feed is invalid XML") from exc
    articles: list[dict[str, Any]] = []
    seen = set()
    for item in tree.findall(".//item")[:100]:
        title, link, published = (
            item.findtext("title"),
            item.findtext("link"),
            item.findtext("pubDate"),
        )
        parsed = urlparse(link or "")
        if (
            not title
            or parsed.scheme != "https"
            or parsed.hostname not in {"www.sec.gov", "sec.gov"}
        ):
            continue
        try:
            timestamp = parsedate_to_datetime(published or "")
            if timestamp.tzinfo is None or timestamp > datetime.now(UTC):
                continue
        except (ValueError, TypeError, IndexError):
            continue
        if link in seen:
            continue
        seen.add(link)
        articles.append(
            {
                "id": hashlib.sha256((link or "").encode()).hexdigest(),
                "title": title[:500],
                "url": link,
                "published_at": timestamp.isoformat(),
                "retrieved_at": utc_now().isoformat(),
                "source": source,
                "classification": "official_regulatory_announcement",
                "asset_ids": [],
                "untrusted_content": True,
            }
        )
    return articles


class OfficialNewsProvider:
    def __init__(self, user_agent: str | None, *, client: httpx.AsyncClient | None = None) -> None:
        self.user_agent = user_agent
        self._owns_client = client is None
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(10, connect=5))
        self.limiter = RateLimiter(1)

    async def collect(self, feed: str = "sec_press_releases") -> list[dict[str, Any]]:
        if feed not in FEEDS:
            raise ProviderError("Official news feed is not allowlisted")
        if not self.user_agent or "@" not in self.user_agent:
            raise ProviderError(
                "Configure SEC_USER_AGENT with an application name and contact email"
            )

        async def fetch() -> list[dict[str, Any]]:
            await self.limiter.wait()
            try:
                async with self.client.stream(
                    "GET", FEEDS[feed], headers={"User-Agent": self.user_agent or ""}
                ) as response:
                    if response.is_error:
                        raise ProviderError(
                            f"RSS provider returned HTTP {response.status_code}",
                            retryable=response.status_code in {429, 500, 502, 503, 504},
                        )
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > 2_000_000:
                            raise ProviderError("RSS feed exceeds the response size limit")
            except httpx.RequestError as exc:
                raise ProviderError("Official RSS request failed", retryable=True) from exc
            return parse_feed(bytes(data), FEEDS[feed])

        return await with_retry(fetch)

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()
