"""Keyword half of hybrid search: Okapi BM25 over the chunk texts.

Vector search alone misses exact product names and rare terms; BM25 catches
them. The index is rebuilt from the vector store's chunks after each ingestion,
so both halves always search the same chunks.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable

_TOKEN = re.compile(r"[a-z0-9]+(?:[.+#-][a-z0-9]+)*(?:\+\+|#)?")
_STOPWORD_TEXT = (
    "a an and are as at be but by for from has have how i if in into is it its of on or "
    "our so that the their them there these this to was we what when which who why will "
    "with you your can do does not no"
)
STOPWORDS = frozenset(_STOPWORD_TEXT.split(" "))


def tokenize(text: str) -> list[str]:
    """Words, keeping compounds (node.js, c++, beekeeper-studio) and also their parts,
    so "Beekeeper Studio" matches the repository name beekeeper-studio."""
    tokens: list[str] = []
    for token in _TOKEN.findall(text.lower()):
        tokens.append(token)
        parts = [p for p in re.split(r"[.+#-]", token) if p]
        if len(parts) > 1:
            tokens.extend(parts)
    return [t for t in tokens if t not in STOPWORDS and len(t) > 1]


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._ids: list[str] = []
        self._tf: list[Counter[str]] = []
        self._lengths: list[int] = []
        self._df: Counter[str] = Counter()
        self._avg = 0.0

    def build(self, documents: Iterable[tuple[str, str]]) -> None:
        self._ids, self._tf, self._lengths = [], [], []
        self._df = Counter()
        for doc_id, text in documents:
            tokens = tokenize(text)
            counts = Counter(tokens)
            self._ids.append(doc_id)
            self._tf.append(counts)
            self._lengths.append(len(tokens))
            self._df.update(counts.keys())
        self._avg = sum(self._lengths) / len(self._lengths) if self._lengths else 0.0

    def __len__(self) -> int:
        return len(self._ids)

    def _idf(self, term: str) -> float:
        n = len(self._ids)
        df = self._df.get(term, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def search(
        self, query: str, k: int, allowed: set[str] | None = None
    ) -> list[tuple[str, float]]:
        terms = set(tokenize(query))
        if not terms or not self._ids:
            return []
        idf = {t: self._idf(t) for t in terms if t in self._df}
        scored = []
        for doc_id, tf, length in zip(self._ids, self._tf, self._lengths, strict=True):
            if allowed is not None and doc_id not in allowed:
                continue
            score = 0.0
            for term, weight in idf.items():
                freq = tf.get(term, 0)
                if freq:
                    norm = self.k1 * (1 - self.b + self.b * length / (self._avg or 1))
                    score += weight * freq * (self.k1 + 1) / (freq + norm)
            if score > 0:
                scored.append((doc_id, score))
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:k]
