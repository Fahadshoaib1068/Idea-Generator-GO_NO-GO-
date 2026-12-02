"""Computed features (Description Section 5.1): numbers calculated in code from
the knowledge base and the profile, never by a model. Every scorer receives
them, the model sees them in its prompt, and the rule fallback scores from them.
"""

from __future__ import annotations

import re

from schemas.api import SearchResponse
from schemas.common import Dimension, Source
from schemas.profile import Compute, StudentProfile
from services.analyst.analysis import is_demand_text
from services.common.evidence import STRONG_MATCH, relevant_hits
from services.kb.keyword import tokenize

Features = dict[str, float | int | bool | str]

# Building blocks and rough effort in hours for one student (documented assumptions).
BASE_EFFORT_HOURS = 60.0
_COMPONENTS: tuple[tuple[str, float, str], ...] = (
    (r"\b(log ?in|sign ?up|account|auth)", 15, "accounts"),
    (r"\b(payment|stripe|billing|subscription|checkout)", 25, "payments"),
    (r"\b(mobile|android|ios|iphone)\b", 60, "mobile app"),
    (r"\b(real[- ]?time|sync|collaborat|multiplayer|websocket)", 40, "real-time sync"),
    (r"\b(machine learning|\bml\b|model|neural|llm|ai\b|embedding|classif)", 50, "ML/AI"),
    (r"\b(integrat|api|connect|import from|export to)", 15, "integrations"),
    (r"\b(multi[- ]tenant|saas|marketplace|platform)\b", 40, "multi-tenant/platform"),
    (r"\b(scrap|crawl)", 20, "scraping"),
    (r"\b(dashboard|analytics|report|chart)", 15, "dashboard"),
    (r"\b(offline|desktop app|electron)", 20, "offline/desktop"),
    (r"\b(video|audio|stream|image recognition|computer vision)", 60, "media processing"),
    (r"\b(browser extension|chrome extension|plugin)", 10, "extension"),
)
# Whole-product scope: each of these alone is far beyond a semester (documented assumption).
_SCOPE: tuple[tuple[str, float, str], ...] = (
    (r"\b(operating system|kernel|device drivers?)\b", 3000, "operating system"),
    (r"\b(self-driving|autonomous (driving|vehicles?|cars?))\b", 5000, "autonomous driving"),
    (r"\b(massively multiplayer|mmorpg|mmo|open world)\b", 3000, "MMO game"),
    (r"\b(social network for everyone|general social network)\b", 1500, "social network"),
    (r"\b(search engine|web browser)\b", 2000, "search engine or browser"),
    (r"\b(clone of|same as|exactly like)\b", 400, "full clone of a product"),
)
_CLONE = re.compile(r"\b(?:clone of|same as|exactly like)\s+([A-Z][\w.]*(?: [A-Z][\w.]*)?)")
_GPU = re.compile(
    r"\b(train(ing)? (a |an )?(model|network)|computer vision|video analytics|"
    r"fine-?tun|deep learning|image recognition)",
    re.IGNORECASE,
)
_TECH = {
    "python",
    "javascript",
    "typescript",
    "react",
    "vue",
    "angular",
    "node",
    "django",
    "flask",
    "fastapi",
    "java",
    "kotlin",
    "swift",
    "flutter",
    "go",
    "rust",
    "sql",
    "postgres",
    "ml",
    "pytorch",
    "tensorflow",
    "docker",
    "kubernetes",
    "android",
    "ios",
    "css",
    "html",
    "c++",
    "c#",
    "php",
    "laravel",
    "rails",
    "ruby",
    "electron",
    "llm",
    "api",
    "mobile",
    "web",
}
_REGULATED = re.compile(
    r"\b(medical|diagnos\w*|prescri\w*|lend(ing)?|loan|gambl\w*|betting|legal advice|"
    r"insurance|crypto trading|securities|surveillance|children'?s? data|minors|"
    r"self-driving|autonomous (?:driving|vehicles?|cars?)|public roads|stock market|"
    r"trading bot|trades? \w+'? ?savings|private (?:\w+ ){0,3}profiles|without (?:their )?consent|"
    r"personal data from)\b",
    re.IGNORECASE,
)
_PERSONAL = re.compile(
    r"\b(bank|health|location|contacts|biometric|salary|passport|patient|therapy)\b",
    re.IGNORECASE,
)
_PLATFORM = re.compile(
    r"\b(instagram|linkedin|tiktok|whatsapp|twitter|facebook|youtube|reddit|amazon|"
    r"scrap\w*)\b",
    re.IGNORECASE,
)
PRODUCT_SOURCES = (Source.GITHUB, Source.PRODUCTHUNT)


def _overlap(a: str, b: str) -> float:
    left = set(tokenize(a))
    return round(len(left & set(tokenize(b))) / len(left), 3) if left else 0.0


def evidence_features(evidence: SearchResponse) -> Features:
    hits = relevant_hits(evidence)
    cards = {h.evidence.card_id for h in hits}
    platforms = {h.evidence.source.value for h in hits}
    complaints = sum(1 for h in hits if is_demand_text(h.evidence.quote))
    return {
        "n_sources": len(cards),
        "n_platforms": len(platforms),
        "complaint_count": complaints,
    }


def product_features(idea_text: str, products: SearchResponse) -> Features:
    hits = relevant_hits(products)
    sims = [(_overlap(idea_text, h.evidence.quote), h) for h in hits]
    # Close: shares most of the idea's words, or the reranker says it answers the same need.
    close = [(s, h) for s, h in sims if s >= 0.3 or h.score > STRONG_MATCH]
    top = max(sims, key=lambda pair: pair[0], default=None)
    features: Features = {
        "n_products": len(hits),
        "n_close_products": len(close),
        "top_similarity": top[0] if top else 0.0,
    }
    if top and top[0] >= 0.6:
        features["duplicate_product"] = top[1].evidence.quote[:80]
    clone = _CLONE.search(idea_text)
    if clone:
        features["duplicate_product"] = f"{clone.group(1).rstrip('.')} (the idea says it copies it)"
    return features


def effort_hours(idea_text: str) -> tuple[float, list[str]]:
    table = _COMPONENTS + _SCOPE
    found = [(h, name) for pattern, h, name in table if re.search(pattern, idea_text, re.I)]
    parts = [name for _, name in found]
    hours = BASE_EFFORT_HOURS + sum(h for h, _ in found)
    return hours, parts


def feasibility_features(idea_text: str, profile: StudentProfile) -> Features:
    hours, _ = effort_hours(idea_text)
    available = profile.total_hours
    tech = {t for t in tokenize(idea_text) if t in _TECH}
    skills = {s.lower() for s in profile.skills}
    skill_match = round(len(tech & skills) / len(tech), 3) if tech else 1.0
    needs_gpu = bool(_GPU.search(idea_text))
    return {
        "estimated_effort_hours": hours,
        "available_hours": available,
        "effort_ratio": round(hours / available, 3) if available else 99.0,
        "skill_match": skill_match,
        "needs_gpu": needs_gpu,
        "compute": profile.compute.value,
    }


def learning_features(idea_text: str, profile: StudentProfile) -> Features:
    words = set(tokenize(idea_text))
    tech = {t for t in words if t in _TECH}
    skills = {s.lower() for s in profile.skills}
    interests = {w for i in profile.interests for w in tokenize(i)}
    return {
        "skill_overlap": len(tech & skills),
        "interest_overlap": len(words & interests),
        "new_skills": len(tech - skills),
        "goal": profile.goal.value,
    }


def risk_features(idea_text: str) -> Features:
    regulated_hits = [m.group(0).lower() for m in _REGULATED.finditer(idea_text)]
    personal = [m.group(0).lower() for m in _PERSONAL.finditer(idea_text)]
    platforms = [m.group(0).lower() for m in _PLATFORM.finditer(idea_text)]
    terms = sorted(set(regulated_hits + personal + platforms))
    features: Features = {
        "risk_terms": ", ".join(terms),
        "regulated_domain": bool(regulated_hits),
        "platform_dependency": bool(platforms),
        "personal_data": bool(personal),
    }
    if regulated_hits:
        domains = ", ".join(sorted(set(regulated_hits)))
        features["risk_blocker"] = f"Regulated or unsafe domain: {domains}"
    return features


def for_dimension(
    dimension: Dimension,
    idea_text: str,
    profile: StudentProfile,
    evidence: SearchResponse,
    products: SearchResponse,
) -> Features:
    base = evidence_features(evidence)
    if dimension is Dimension.DEMAND_PAIN:
        return base
    if dimension in (Dimension.COMPETITION, Dimension.DIFFERENTIATION):
        return {**base, **product_features(idea_text, products)}
    if dimension is Dimension.FEASIBILITY:
        return {**base, **feasibility_features(idea_text, profile)}
    if dimension is Dimension.LEARNING:
        return {**base, **learning_features(idea_text, profile)}
    return {**base, **risk_features(idea_text)}


def compute_fits(profile: StudentProfile, needs_gpu: bool) -> bool:
    return not needs_gpu or profile.compute is not Compute.LAPTOP
