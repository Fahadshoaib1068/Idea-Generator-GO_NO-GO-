"""M4 source connectors. Each one turns a public source into shared ``IdeaCard``s.

Connectors receive a ``ToolClient`` (M5) and never open network connections
themselves: this package imports no HTTP library (a test enforces it).

Sources (Guide Section 5: official APIs first):

- ``HackerNewsConnector``: HN Search API (Algolia) for on-demand keyword search;
  the official HN Firebase API (Show HN stories) for scheduled collection.
- ``GitHubConnector``: official GitHub REST API repository search.
- ``RedditConnector``: official Reddit Data API (application-only OAuth via M5).
- ``ProductHuntConnector``: official Product Hunt API v2 (GraphQL; developer token in M5).
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import quote_plus

from pydantic import AnyHttpUrl, ValidationError

from schemas.api import FetchMethod, FetchRequest
from schemas.cards import EvidenceItem, IdeaCard, Stage
from schemas.common import Source
from services.tools.client import ToolClient


class SourceUnavailableError(Exception):
    """The source cannot be used right now (blocked, missing credentials, rate limited)."""


class SourceTemporaryError(Exception):
    """A failure worth retrying later (timeout, 5xx)."""


class SourceConnector(Protocol):
    name: str
    source: Source

    async def search(self, query: str, limit: int) -> list[IdeaCard]: ...

    async def latest(self, limit: int) -> list[IdeaCard]: ...


# --- normalisation -----------------------------------------------------------------


def card_id(source: Source, native_id: str) -> str:
    """Stable id: the same source item always maps to the same card (no duplicates)."""
    digest = hashlib.sha256(f"{source.value}:{native_id}".encode()).hexdigest()[:16]
    return f"card_{digest}"


def _clip(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _first_sentence(text: str) -> str:
    match = re.match(r"(.+?[.!?])(\s|$)", text.strip())
    return match.group(1) if match else text


def make_card(
    *,
    source: Source,
    native_id: str,
    name: str,
    summary: str,
    url: str,
    text: str,
    published: datetime | None,
    stage: Stage = Stage.UNKNOWN,
    niche_tags: list[str] | None = None,
    problem: str = "",
    customer: str = "",
    now: datetime | None = None,
) -> IdeaCard | None:
    """Build a validated card, or None when the item lacks what a card needs."""
    fetched = (now or datetime.now(UTC)).date()
    name = _clip(name, 200)
    summary = _clip(summary or name, 500)
    if not name or not summary:
        return None
    published_day: date | None = published.date() if published else None
    if published_day and published_day > fetched:
        published_day = fetched
    try:
        return IdeaCard(
            id=card_id(source, native_id),
            name=name,
            summary=summary,
            problem=_clip(problem, 1000),
            customer=_clip(customer, 300),
            niche_tags=niche_tags or [],
            stage=stage,
            source=source,
            url=AnyHttpUrl(url),
            published_at=published_day,
            fetched_at=fetched,
            text=_clip(text, 4000),
        )
    except ValidationError:
        return None


def card_evidence(card: IdeaCard, retrieved_at: datetime | None = None) -> EvidenceItem:
    """The citable evidence item for a card (chunk 0 = its summary)."""
    return EvidenceItem(
        evidence_id=f"{card.id}#c0",
        card_id=card.id,
        quote=card.summary,
        source=card.source,
        url=card.url,
        retrieved_at=retrieved_at or datetime.now(UTC),
    )


# --- shared fetching through M5 -------------------------------------------------------


class _Connector:
    name = "base"
    source = Source.HACKERNEWS

    def __init__(self, tools: ToolClient, now: datetime | None = None) -> None:
        self._tools = tools
        self._now = now

    async def _json(self, url: str, body: dict[str, Any] | None = None) -> Any:
        request = (
            FetchRequest(url=AnyHttpUrl(url), source=self.source)
            if body is None
            else FetchRequest(
                url=AnyHttpUrl(url), source=self.source, method=FetchMethod.POST, json_body=body
            )
        )
        response = await self._tools.fetch(request)
        if response.blocked_reason:
            raise SourceUnavailableError(f"{self.name}: {response.blocked_reason}")
        if response.error:
            if response.error in ("timeout",) or response.error.startswith(
                ("network_error", "http_5")
            ):
                raise SourceTemporaryError(f"{self.name}: {response.error}")
            raise SourceUnavailableError(f"{self.name}: {response.error}")
        try:
            return json.loads(response.text)
        except ValueError as exc:
            raise SourceUnavailableError(f"{self.name}: malformed JSON") from exc


def _ts(value: Any) -> datetime | None:
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, UTC)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


class HackerNewsConnector(_Connector):
    name = "hackernews"
    source = Source.HACKERNEWS
    SEARCH = "https://hn.algolia.com/api/v1/search"
    FIREBASE = "https://hacker-news.firebaseio.com/v0"

    def _card(
        self, native_id: str, title: str, body: str, url: str | None, published: datetime | None
    ) -> IdeaCard | None:
        link = url or f"https://news.ycombinator.com/item?id={native_id}"
        stage = (
            Stage.LAUNCHED if title.lower().startswith(("show hn", "launch hn")) else Stage.UNKNOWN
        )
        text = f"{title}\n{body}".strip()
        return make_card(
            source=self.source,
            native_id=native_id,
            name=title,
            summary=_first_sentence(body) if body else title,
            url=link,
            text=text,
            published=published,
            stage=stage,
            now=self._now,
        )

    async def search(self, query: str, limit: int) -> list[IdeaCard]:
        data = await self._json(
            f"{self.SEARCH}?query={quote_plus(query)}&tags=story&hitsPerPage={min(limit, 50)}"
        )
        cards = []
        for hit in data.get("hits", []) if isinstance(data, dict) else []:
            card = self._card(
                str(hit.get("objectID", "")),
                str(hit.get("title") or ""),
                str(hit.get("story_text") or ""),
                hit.get("url"),
                _ts(hit.get("created_at")),
            )
            if card:
                cards.append(card)
        return cards[:limit]

    async def latest(self, limit: int) -> list[IdeaCard]:
        ids = await self._json(f"{self.FIREBASE}/showstories.json")
        cards = []
        for item_id in (ids if isinstance(ids, list) else [])[:limit]:
            try:
                item = await self._json(f"{self.FIREBASE}/item/{int(item_id)}.json")
            except SourceTemporaryError:
                continue  # one missing item does not lose the rest
            if not isinstance(item, dict) or item.get("deleted") or item.get("dead"):
                continue
            card = self._card(
                str(item.get("id", item_id)),
                str(item.get("title") or ""),
                str(item.get("text") or ""),
                item.get("url"),
                _ts(item.get("time")),
            )
            if card:
                cards.append(card)
        return cards


class GitHubConnector(_Connector):
    name = "github"
    source = Source.GITHUB
    SEARCH = "https://api.github.com/search/repositories"

    def _cards(self, data: Any, limit: int) -> list[IdeaCard]:
        cards = []
        for repo in data.get("items", []) if isinstance(data, dict) else []:
            description = str(repo.get("description") or "")
            card = make_card(
                source=self.source,
                native_id=str(repo.get("id", "")),
                name=str(repo.get("full_name") or repo.get("name") or ""),
                summary=description or str(repo.get("full_name") or ""),
                url=str(repo.get("html_url") or ""),
                text=f"{repo.get('full_name', '')}\n{description}\n"
                f"stars: {repo.get('stargazers_count', 0)}",
                published=_ts(repo.get("created_at")),
                stage=Stage.LAUNCHED,
                niche_tags=[str(t) for t in repo.get("topics", [])][:10],
                now=self._now,
            )
            if card:
                cards.append(card)
        return cards[:limit]

    async def search(self, query: str, limit: int) -> list[IdeaCard]:
        data = await self._json(
            f"{self.SEARCH}?q={quote_plus(query)}&sort=stars&order=desc&per_page={min(limit, 50)}"
        )
        return self._cards(data, limit)

    async def latest(self, limit: int) -> list[IdeaCard]:
        since = ((self._now or datetime.now(UTC)) - timedelta(days=30)).date().isoformat()
        data = await self._json(
            f"{self.SEARCH}?q={quote_plus(f'created:>{since} stars:>50')}"
            f"&sort=stars&order=desc&per_page={min(limit, 50)}"
        )
        return self._cards(data, limit)


class RedditConnector(_Connector):
    """Pain points and requests. Needs REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET in M5."""

    name = "reddit"
    source = Source.REDDIT
    API = "https://oauth.reddit.com"
    SUBREDDITS = "SideProject+startups+Entrepreneur+SaaS"

    def _cards(self, data: Any, limit: int) -> list[IdeaCard]:
        cards = []
        children = data.get("data", {}).get("children", []) if isinstance(data, dict) else []
        for child in children:
            post = child.get("data", {}) if isinstance(child, dict) else {}
            if post.get("over_18"):
                continue
            title = str(post.get("title") or "")
            body = str(post.get("selftext") or "")
            card = make_card(
                source=self.source,
                native_id=str(post.get("id", "")),
                name=title,
                summary=_first_sentence(body) if body else title,
                url=f"https://www.reddit.com{post.get('permalink', '')}",
                text=f"{title}\n{body}",
                published=_ts(post.get("created_utc")),
                niche_tags=[str(post.get("subreddit", "")).lower()]
                if post.get("subreddit")
                else [],
                problem=_first_sentence(body) if body else "",
                now=self._now,
            )
            if card:
                cards.append(card)
        return cards[:limit]

    async def search(self, query: str, limit: int) -> list[IdeaCard]:
        params = f"q={quote_plus(query)}&type=link&sort=relevance&limit={min(limit, 50)}"
        data = await self._json(f"{self.API}/search?{params}")
        return self._cards(data, limit)

    async def latest(self, limit: int) -> list[IdeaCard]:
        data = await self._json(f"{self.API}/r/{self.SUBREDDITS}/new?limit={min(limit, 50)}")
        return self._cards(data, limit)


class ProductHuntConnector(_Connector):
    """Launched products. Needs PRODUCTHUNT_TOKEN (a developer token) in M5.

    The public API has no full-text search, so ``search`` maps the query to a
    Product Hunt topic slug ("note taking" -> "note-taking"); an unknown topic
    simply returns no posts.
    """

    name = "producthunt"
    source = Source.PRODUCTHUNT
    API = "https://api.producthunt.com/v2/api/graphql"
    QUERY = (
        "query Posts($first: Int!, $order: PostsOrder, $topic: String) {"
        " posts(first: $first, order: $order, topic: $topic) {"
        " edges { node { id name tagline description url createdAt votesCount"
        " topics(first: 5) { edges { node { slug } } } } } } }"
    )

    def _cards(self, data: Any, limit: int) -> list[IdeaCard]:
        if not isinstance(data, dict):
            return []
        if data.get("errors") and not data.get("data"):
            raise SourceUnavailableError(f"{self.name}: API returned errors")
        posts = (data.get("data") or {}).get("posts") or {}
        cards = []
        for edge in posts.get("edges", []) if isinstance(posts, dict) else []:
            node = edge.get("node", {}) if isinstance(edge, dict) else {}
            name = str(node.get("name") or "")
            tagline = str(node.get("tagline") or "")
            description = str(node.get("description") or "")
            topics = [
                str(t.get("node", {}).get("slug", ""))
                for t in (node.get("topics") or {}).get("edges", [])
                if isinstance(t, dict)
            ]
            card = make_card(
                source=self.source,
                native_id=str(node.get("id", "")),
                name=name,
                summary=tagline or name,
                # The API appends tracking parameters naming our app: keep the clean URL.
                url=str(node.get("url") or "").split("?", 1)[0],
                text=f"{name}\n{tagline}\n{description}\nvotes: {node.get('votesCount', 0)}",
                published=_ts(node.get("createdAt")),
                stage=Stage.LAUNCHED,
                niche_tags=[t for t in topics if t][:10],
                now=self._now,
            )
            if card:
                cards.append(card)
        return cards[:limit]

    async def _posts(self, limit: int, order: str, topic: str | None) -> list[IdeaCard]:
        variables: dict[str, Any] = {"first": min(limit, 50), "order": order}
        if topic:
            variables["topic"] = topic
        data = await self._json(self.API, {"query": self.QUERY, "variables": variables})
        return self._cards(data, limit)

    async def search(self, query: str, limit: int) -> list[IdeaCard]:
        topic = re.sub(r"[^a-z0-9]+", "-", query.lower()).strip("-")
        return await self._posts(limit, "VOTES", topic) if topic else []

    async def latest(self, limit: int) -> list[IdeaCard]:
        return await self._posts(limit, "NEWEST", None)


def default_connectors(tools: ToolClient) -> list[SourceConnector]:
    return [
        HackerNewsConnector(tools),
        GitHubConnector(tools),
        RedditConnector(tools),
        ProductHuntConnector(tools),
    ]
