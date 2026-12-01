"""M7 analysis: cluster cards into niches, name them, build monthly time series,
classify the trend and find gaps. Pure functions over cards and vectors, so the
whole analysis is deterministic (seeded) and unit-testable.

- **Niches**: spherical k-means over each card's headline embedding (``#c0``),
  k = round(sqrt(n / 2)), k-means++ seeding with a fixed seed.
- **Names**: class-based TF-IDF. A term scores high when it is frequent in this
  niche and rare in the others. Niche tags count twice.
- **Time series**: per month, ``launches`` (products: GitHub repos, Product Hunt
  launches, Show HN) and ``mentions`` (discussions: other HN posts, Reddit).
- **Trend**: the niche's *share* of all activity in the last 12 months against
  its share in the 24 months before. Shares cancel out how much was collected
  per period. Only sources with at least two years of history count (Product
  Hunt's API returns recent launches only, which would make every niche look
  rising). *Rising* at +25 % or more. *Saturated* when the niche already has many
  products (top quartile) and is not rising. Otherwise *flat*.
- **Gaps**: demand signals (complaints, "is there a tool...", "looking for",
  "alternative to") whose nearest products in the niche are few. Similar
  demand cards are grouped into one gap, and every gap cites its cards.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from numpy.typing import NDArray

from schemas.cards import IdeaCard, Stage
from schemas.common import Source
from services.kb.keyword import tokenize

Matrix = NDArray[np.float64]

RECENT_MONTHS = 12
PRIOR_MONTHS = 24
RISING_GROWTH = 0.25
MIN_TREND_CARDS = 5
GAPS_PER_NICHE = 3

_DEMAND = re.compile(
    r"\b(is there (a|an|any)|looking for (a|an)|recommend (a|an)|i wish|wish (there|i)"
    r"|frustrat\w*|annoy\w*|painful|struggl\w*|i hate|can'?t find|cannot find"
    r"|no good (way|tool|app)|how do you (manage|handle|track|keep|organi[sz]e)"
    r"|why (is|are) there no|need (a|an) (tool|app|way)|would you (use|pay)"
    r"|what (tool|app|software)s? do you use)\b",
    re.IGNORECASE,
)
_NOT_DEMAND = re.compile(r"who is hiring|who wants to be hired|seeking freelancer", re.IGNORECASE)
_NAME_STOP = frozenset(
    [
        "show",
        "hn",
        "ask",
        "launch",
        "tell",
        "yc",
        "app",
        "apps",
        "tool",
        "tools",
        "open",
        "source",
        "github",
        "free",
        "new",
        "using",
        "use",
        "based",
        "simple",
        "best",
        "way",
        "get",
        "make",
        "made",
        "built",
        "build",
        "easy",
        "fast",
        "like",
        "one",
        "api",
        "web",
        "via",
    ]
)


def is_product(card: IdeaCard) -> bool:
    """Supply: something that exists and competes (repos, launches, Show HN)."""
    if card.source in (Source.GITHUB, Source.PRODUCTHUNT):
        return True
    return card.stage is Stage.LAUNCHED


def is_demand(card: IdeaCard) -> bool:
    """Demand: someone describing a problem or asking for a tool."""
    if is_product(card):
        return False  # a launch ("an alternative to X") is supply, not demand
    return is_demand_text(f"{card.name} {card.summary} {card.problem}")


def is_demand_text(text: str) -> bool:
    """A complaint, a request for a tool, or a question about how people cope."""
    return not _NOT_DEMAND.search(text) and bool(_DEMAND.search(text))


# --- clustering ---------------------------------------------------------------------


def _normalise(vectors: Matrix) -> Matrix:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vectors / norms


def choose_k(n: int) -> int:
    return max(2, min(80, round(math.sqrt(n / 2)))) if n >= 4 else 1


def spherical_kmeans(
    vectors: Matrix, k: int, seed: int = 7, iterations: int = 30
) -> tuple[NDArray[np.int64], Matrix]:
    """Cosine k-means with k-means++ seeding. Returns (labels, unit centroids)."""
    x = _normalise(vectors.astype(np.float64))
    n = x.shape[0]
    k = max(1, min(k, n))
    rng = np.random.default_rng(seed)
    centres = [x[rng.integers(n)]]
    for _ in range(1, k):
        sims = np.max(np.stack([x @ c for c in centres]), axis=0)
        dist = np.clip(1.0 - sims, 0.0, None) ** 2
        total = float(dist.sum())
        pick = int(rng.integers(n)) if total == 0 else int(rng.choice(n, p=dist / total))
        centres.append(x[pick])
    c = np.stack(centres)
    labels = np.zeros(n, dtype=np.int64)
    for _ in range(iterations):
        new = np.argmax(x @ c.T, axis=1)
        if np.array_equal(new, labels) and _ > 0:
            break
        labels = new
        for j in range(k):
            members = x[labels == j]
            if len(members):
                c[j] = members.sum(axis=0)
        c = _normalise(c)
    return labels, c


def _terms(card: IdeaCard) -> list[str]:
    words = [t for t in tokenize(f"{card.name} {card.summary}") if t not in _NAME_STOP]
    words = [w for w in words if not w.isdigit() and "/" not in w]
    tags = [t.replace("-", " ") for t in card.niche_tags if t not in _NAME_STOP]
    return words + tags + tags  # tags count twice


def name_clusters(
    cards: Sequence[IdeaCard], labels: Sequence[int], top: int = 3
) -> dict[int, list[str]]:
    """Class-based TF-IDF keywords per cluster."""
    per: dict[int, Counter[str]] = {}
    for card, label in zip(cards, labels, strict=True):
        per.setdefault(int(label), Counter()).update(_terms(card))
    clusters = len(per)
    df = Counter(term for counts in per.values() for term in counts)
    names: dict[int, list[str]] = {}
    for label, counts in per.items():
        total = sum(counts.values()) or 1
        scored = sorted(
            (
                (count / total) * math.log(1 + clusters / df[term]),
                term,
            )
            for term, count in counts.items()
            if count >= 2 or len(counts) < 5
        )
        names[label] = [term for _, term in reversed(scored)][:top] or ["misc"]
    return names


def niche_id(keywords: Sequence[str]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", "-".join(keywords[:2]).lower()).strip("-")[:50]
    digest = hashlib.sha256("|".join(keywords).encode()).hexdigest()[:6]
    return f"niche_{slug or 'misc'}_{digest}"


# --- time series and trend -------------------------------------------------------


def month(value: date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def _months_back(end: date, n: int) -> list[str]:
    y, m = end.year, end.month
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


@dataclass
class MonthStat:
    launches: int = 0
    mentions: int = 0


def monthly_series(cards: Sequence[IdeaCard]) -> dict[str, MonthStat]:
    series: dict[str, MonthStat] = {}
    for card in cards:
        if card.published_at is None:
            continue
        stat = series.setdefault(month(card.published_at), MonthStat())
        if is_product(card):
            stat.launches += 1
        else:
            stat.mentions += 1
    return dict(sorted(series.items()))


def trend_sources(cards: Sequence[IdeaCard], today: date) -> set[Source]:
    """Sources with at least PRIOR + RECENT months of history."""
    oldest: dict[Source, date] = {}
    for card in cards:
        if card.published_at and (
            card.source not in oldest or card.published_at < oldest[card.source]
        ):
            oldest[card.source] = card.published_at
    cutoff = _months_back(today, RECENT_MONTHS + PRIOR_MONTHS)[0]
    return {source for source, first in oldest.items() if month(first) <= cutoff}


def period_counts(cards: Sequence[IdeaCard], today: date, sources: set[Source]) -> tuple[int, int]:
    """(cards in the last RECENT months, cards in the PRIOR months before that)."""
    window = _months_back(today, RECENT_MONTHS + PRIOR_MONTHS)
    prior, recent = set(window[:PRIOR_MONTHS]), set(window[PRIOR_MONTHS:])
    r = p = 0
    for card in cards:
        if card.published_at is None or card.source not in sources:
            continue
        m = month(card.published_at)
        r += m in recent
        p += m in prior
    return r, p


def share_growth(niche: tuple[int, int], total: tuple[int, int]) -> float:
    """Relative change of the niche's share of activity, recent vs prior (+0.5 = +50 %)."""
    (nr, np_), (tr, tp) = niche, total
    if nr + np_ < MIN_TREND_CARDS or tr == 0 or tp == 0:
        return 0.0
    recent, prior = nr / tr, (np_ + 0.5) / tp  # +0.5: a niche new in this window
    return round(recent / prior - 1.0, 4)


def classify_trend(growth: float, products: int, saturated_products: float) -> str:
    if growth >= RISING_GROWTH:
        return "rising"
    if products >= saturated_products and products > 0:
        return "saturated"
    return "flat"


# --- gaps --------------------------------------------------------------------------


@dataclass
class Gap:
    title: str
    description: str
    evidence_ids: list[str]
    demand: int
    supply: int
    score: float

    @property
    def id(self) -> str:
        return "gap_" + hashlib.sha256("|".join(self.evidence_ids).encode()).hexdigest()[:16]


def _clean_title(text: str) -> str:
    text = re.sub(r"^(ask hn|tell hn|show hn)\s*:\s*", "", text.strip(), flags=re.IGNORECASE)
    return text[:1].upper() + text[1:] if text else text


def find_gaps(
    cards: Sequence[IdeaCard],
    vectors: Matrix,
    *,
    today: date,
    near: float = 0.5,
    group: float = 0.7,
    limit: int = GAPS_PER_NICHE,
) -> list[Gap]:
    """Demand cards, grouped by similarity, scored by demand / (1 + nearby products),
    with a mild preference for recent posts."""
    if not len(cards):
        return []
    x = _normalise(vectors.astype(np.float64))
    demand = [i for i, c in enumerate(cards) if is_demand(c)]
    products = [i for i, c in enumerate(cards) if is_product(c)]
    if not demand:
        return []
    used: set[int] = set()
    gaps: list[Gap] = []
    for i in demand:
        if i in used:
            continue
        members = [j for j in demand if j not in used and float(x[i] @ x[j]) >= group]
        used.update(members)
        centre = _normalise(x[members].sum(axis=0, keepdims=True))[0]
        supply = sum(1 for p in products if float(centre @ x[p]) >= near)
        newest = max((cards[j].published_at or date(2000, 1, 1)) for j in members)
        recency = 1.0 / (1.0 + max(0, (today - newest).days) / 365.0)
        score = round(len(members) / (1 + supply) * (0.5 + 0.5 * recency), 4)
        anchor = cards[i]
        gaps.append(
            Gap(
                title=_clean_title(anchor.name)[:300],
                description=anchor.summary if anchor.summary != anchor.name else anchor.text[:500],
                evidence_ids=[f"{cards[j].id}#c0" for j in members],
                demand=len(members),
                supply=supply,
                score=score,
            )
        )
    gaps.sort(key=lambda g: (-g.score, g.title))
    return gaps[:limit]


# --- whole analysis ----------------------------------------------------------------


@dataclass
class NicheResult:
    id: str
    name: str
    keywords: list[str]
    card_ids: list[str]
    size: int
    products: int
    slope: float
    trend: str
    series: dict[str, MonthStat]
    gaps: list[Gap] = field(default_factory=list)


def analyse(
    cards: Sequence[IdeaCard], vectors: Matrix, *, today: date, seed: int = 7
) -> list[NicheResult]:
    if not len(cards):
        return []
    k = choose_k(len(cards))
    labels, _ = spherical_kmeans(vectors, k, seed=seed)
    names = name_clusters(cards, [int(v) for v in labels])
    results: list[NicheResult] = []
    used_names: Counter[str] = Counter()
    for label in sorted(names):
        idx = [i for i, value in enumerate(labels) if int(value) == label]
        members = [cards[i] for i in idx]
        keywords = names[label]
        name = " · ".join(keywords)
        used_names[name] += 1
        if used_names[name] > 1:
            name = f"{name} ({used_names[name]})"
        series = monthly_series(members)
        results.append(
            NicheResult(
                id=niche_id([*keywords, str(label)]),
                name=name,
                keywords=keywords,
                card_ids=[c.id for c in members],
                size=len(members),
                products=sum(1 for c in members if is_product(c)),
                slope=0.0,
                trend="flat",
                series=series,
                gaps=find_gaps(members, vectors[idx], today=today),
            )
        )
    sources = trend_sources(cards, today)
    total = period_counts(cards, today, sources)
    for r in results:
        members = [c for c in cards if c.id in set(r.card_ids)]
        r.slope = share_growth(period_counts(members, today, sources), total)
    quartile = float(np.percentile([r.products for r in results], 75)) if results else 0.0
    for r in results:
        r.trend = classify_trend(r.slope, r.products, quartile)
    return results
