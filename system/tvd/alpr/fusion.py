"""Track-level plate fusion (SDD 3.11 stage 7, FR-044).

Weighted per-character voting over reads of the same length; other lengths are aligned to the
best read by edit distance; unresolved conflicts make the result partial.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from tvd.core.types import PlateRead

from .grammar import validate


@dataclass
class RawRead:
    text: str
    char_conf: list[float]
    frame_idx: int
    plate_width_px: float
    sharpness: float  # e.g. variance of Laplacian

    @property
    def weight(self) -> float:
        mean_c = sum(self.char_conf) / len(self.char_conf) if self.char_conf else 0.0
        return mean_c * min(1.0, self.plate_width_px / 120.0) * min(1.0, self.sharpness / 100.0 + 0.2)


def _align(a: str, b: str) -> list[tuple[int, int]]:
    """Levenshtein alignment; returns index pairs (i in a, j in b) for matched/substituted chars."""
    n, m = len(a), len(b)
    D = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        D[i][0] = i
    for j in range(m + 1):
        D[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i][j] = min(D[i - 1][j] + 1, D[i][j - 1] + 1, D[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
    pairs, i, j = [], n, m
    while i > 0 and j > 0:
        if D[i][j] == D[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            pairs.append((i - 1, j - 1)); i -= 1; j -= 1
        elif D[i][j] == D[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def fuse(reads: list[RawRead], min_margin: float = 0.2, grammar: bool = True) -> PlateRead | None:
    """grammar=False for foreign plates: skip the Ethiopian unified-layout check/repair."""
    reads = [r for r in reads if r.text]
    if not reads:
        return None
    best = max(reads, key=lambda r: r.weight)
    L = len(best.text)
    votes: list[dict[str, float]] = [defaultdict(float) for _ in range(L)]
    for r in reads:
        if len(r.text) == L:
            pairs = [(i, i) for i in range(L)]
        else:
            pairs = [(j, i) for i, j in _align(r.text, best.text)]
        for pos_best, pos_r in pairs:
            c = r.char_conf[pos_r] if pos_r < len(r.char_conf) else 0.5
            votes[pos_best][r.text[pos_r]] += r.weight * c

    chars, confs, partial = [], [], False
    for v in votes:
        ranked = sorted(v.items(), key=lambda kv: -kv[1])
        total = sum(v.values()) or 1.0
        ch, s = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        if (s - second) / total < min_margin:
            partial = True
        chars.append(ch)
        confs.append(s / total)
    text = "".join(chars)
    if not grammar:
        return PlateRead(text, "unknown", None, confs, partial, best.frame_idx)
    text, layout, bad = validate(text)
    return PlateRead(text, layout or "unknown", None, confs, partial or bad, best.frame_idx)
