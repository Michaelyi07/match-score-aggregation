# -*- coding: utf-8 -*-
"""Match scoring: aggregation, ranking and top-N extraction.

score = 100 * sum(weight * normalized_factor) - penalty, clamped to [0, 100],
rounded to one decimal. Every factor's raw value, normalized value, weight and
contribution are recorded; the sum of contributions minus penalties equals the
total score exactly. Ties break deterministically: higher complementarity
first, then higher 30-day activity, then candidate id ascending. Top N
(default 10, configurable) candidates are returned with tiers
(>= 80 High, 60-79 Medium, < 60 Low); candidates below SD_MIN_SCORE
(default 50) are excluded from review.

All inputs come from the matching pipeline read-model (stub interface named in
README); this module is pure over its inputs and performs no I/O.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Mapping, Sequence

# algo_version is a code constant. It MUST be incremented whenever the scoring
# logic in this module changes; scripts/check_algo_version.py enforces this in CI.
ALGO_VERSION = "1.0.0"

# Configurable via environment at the caller level; module defaults per spec.
DEFAULT_TOP_N = 10
DEFAULT_SD_MIN_SCORE = 50
HIGH_TIER_MIN = 80
MEDIUM_TIER_MIN = 60

# Tie-break priority keys, applied in this order on equal scores:
# 1. complementarity descending, 2. activity30d descending, 3. candidate id ascending.
TIEBREAK_KEYS = ("complementarity", "activity30d", "id")


class ScoringError(ValueError):
    """Raised for structurally invalid candidate input."""


@dataclass(frozen=True)
class FactorContribution:
    """Per-factor trace: raw value, normalized value, weight, contribution."""

    factor: str
    raw_value: float
    normalized_value: float
    weight: float
    contribution: float  # = 100 * normalized_value * weight

    def to_dict(self) -> dict[str, float | str]:
        return {
            "factor": self.factor,
            "raw_value": self.raw_value,
            "normalized_value": self.normalized_value,
            "weight": self.weight,
            "contribution": self.contribution,
        }


@dataclass
class ScoreResult:
    """Full scoring breakdown for one candidate; reconciliation guaranteed.

    Contributions and penalty are recorded at one-decimal precision (the same
    grid as the score), so ``sum(contributions) - penalty == score`` holds
    exactly for non-clamped results. ``raw_score`` keeps the unclamped,
    unrounded value for audit when clamping fires.
    """

    candidate_id: str
    score: float  # clamped to [0, 100], one decimal
    penalty: float  # one decimal
    contributions: list[FactorContribution] = field(default_factory=list)
    raw_score: float = 0.0  # pre-clamp, pre-rounding
    clamped: bool = False

    def reconcile(self) -> bool:
        """sum(contributions) - penalty == score, within 1e-9 float residue.

        Exact by construction (same 1-decimal grid). Clamped results reconcile
        against raw_score instead: score == clamp(raw_score, 0, 100).
        """
        total = sum(c.contribution for c in self.contributions) - self.penalty
        if self.clamped:
            return abs(min(max(self.raw_score, 0.0), 100.0) - self.score) <= 1e-9
        return abs(total - self.score) <= 1e-9

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "score": self.score,
            "penalty": self.penalty,
            "raw_score": self.raw_score,
            "clamped": self.clamped,
            "contributions": [c.to_dict() for c in self.contributions],
        }


def _as_float(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ScoringError(f"{what} must be a number, got {value!r}")
    return float(value)


def _normalize(value: float, lower: float, upper: float) -> float:
    """Clamp raw value into [lower, upper] then scale to [0, 1].

    A degenerate range (upper == lower) maps everything to 0.0 except an
    exactly-at-upper value, which maps to 1.0.
    """
    if upper < lower:
        raise ScoringError(f"invalid normalization range [{lower}, {upper}]")
    if upper == lower:
        return 1.0 if value >= upper else 0.0
    clamped = min(max(value, lower), upper)
    return (clamped - lower) / (upper - lower)


def _round1(value: float) -> float:
    """Round to one decimal on a fixed-point-safe path (no float drift)."""
    return float(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def score_candidate(
    candidate: Mapping[str, Any],
    factor_specs: Sequence[Mapping[str, Any]],
    penalties: Sequence[float] = (),
) -> ScoreResult:
    """Compute the score breakdown for one candidate.

    factor_specs: each item has
      - "factor":  factor key looked up in the candidate mapping
      - "weight":  float in [0, 1]
      - "lower" / "upper": normalization bounds (default 0 / 1)
    penalties: subtractive items in points (already in 0-100 scale).

    Reconciliation contract: every contribution and the penalty total are
    rounded to one decimal (the same grid as the final score) BEFORE summing,
    so the recorded breakdown sums to the recorded total exactly. Clamping to
    [0, 100] happens on the rounded aggregate; a clamped result keeps
    ``raw_score`` so the audit trail shows the pre-clamp value.
    """
    contributions: list[FactorContribution] = []
    rounded_sum = 0.0
    for spec in factor_specs:
        factor = str(spec["factor"])
        weight = _as_float(spec.get("weight", 0.0), f"weight of {factor}")
        if not 0.0 <= weight <= 1.0:
            raise ScoringError(f"weight of {factor} out of [0,1]: {weight}")
        raw = _as_float(candidate.get(factor), f"factor {factor}")
        normalized = _normalize(
            raw, _as_float(spec.get("lower", 0.0), "lower"), _as_float(spec.get("upper", 1.0), "upper")
        )
        contribution = _round1(100.0 * normalized * weight)
        contributions.append(
            FactorContribution(factor, raw, normalized, weight, contribution)
        )
        rounded_sum += contribution

    penalty = _round1(sum(_as_float(p, "penalty") for p in penalties))
    raw_score = rounded_sum - penalty
    clamped_value = min(max(raw_score, 0.0), 100.0)
    is_clamped = abs(clamped_value - raw_score) > 1e-9
    # For non-clamped results score == raw_score exactly (already 1-decimal);
    # for clamped results score is the boundary 0.0 / 100.0.
    score = _round1(clamped_value)
    cid = candidate.get("id")
    if not isinstance(cid, str) or not cid:
        raise ScoringError("candidate must carry a non-empty string id")
    return ScoreResult(
        candidate_id=cid, score=score, penalty=penalty, contributions=contributions,
        raw_score=raw_score, clamped=is_clamped,
    )


def _tiebreak_key(result: ScoreResult, candidate: Mapping[str, Any]) -> tuple:
    """Deterministic sort key: complementarity desc, activity30d desc, id asc."""
    comp = _as_float(candidate.get("complementarity", 0.0), "complementarity")
    act = _as_float(candidate.get("activity30d", 0.0), "activity30d")
    return (-comp, -act, result.candidate_id)


def rank_candidates(
    scored: Sequence[tuple[ScoreResult, Mapping[str, Any]]],
) -> list[tuple[ScoreResult, Mapping[str, Any]]]:
    """Sort by score descending, then deterministic tie-break keys.

    Python's sort is stable, so candidates equal on every key keep input order
    (ids are unique, so full determinism holds across runs).
    """
    return sorted(
        scored,
        key=lambda pair: (-pair[0].score, _tiebreak_key(pair[0], pair[1])),
    )


def tier_of(score: float) -> str:
    """Tier labels: >= 80 High, 60-79 Medium, < 60 Low (boundaries inclusive)."""
    if score >= HIGH_TIER_MIN:
        return "High"
    if score >= MEDIUM_TIER_MIN:
        return "Medium"
    return "Low"


def select_top_n(
    candidates: Sequence[Mapping[str, Any]],
    factor_specs: Sequence[Mapping[str, Any]],
    penalties_by_id: Mapping[str, Sequence[float]] | None = None,
    *,
    top_n: int = DEFAULT_TOP_N,
    sd_min_score: float = DEFAULT_SD_MIN_SCORE,
) -> list[dict[str, Any]]:
    """Full pipeline: score -> rank -> tier -> top-N cut -> review gate.

    Returns ranked entries: {rank, candidate_id, score, tier, in_review,
    breakdown}. Candidates below sd_min_score never enter review regardless
    of rank. A candidate at exactly sd_min_score DOES enter review.

    Review gate semantics (order text: candidates below SD_MIN_SCORE do not
    enter review): the gate labels entries with in_review but does NOT remove
    them from the returned top-N list — removal from ranking would contradict
    the top-N contract. Callers that need a review-only view filter on the
    in_review flag.
    """
    if top_n < 0:
        raise ScoringError(f"top_n must be >= 0, got {top_n}")
    penalties_by_id = penalties_by_id or {}
    scored = [
        (score_candidate(c, factor_specs, penalties_by_id.get(str(c.get("id")), ())), c)
        for c in candidates
    ]
    ranked = rank_candidates(scored)
    out: list[dict[str, Any]] = []
    for rank, (result, cand) in enumerate(ranked[:top_n], start=1):
        out.append(
            {
                "rank": rank,
                "candidate_id": result.candidate_id,
                "score": result.score,
                "tier": tier_of(result.score),
                "in_review": result.score >= sd_min_score,
                "breakdown": result.to_dict(),
            }
        )
    return out


def candidates_for_review(
    entries: Sequence[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    """Convenience view: the subset of ranked entries that enter review.

    This is where "below SD_MIN_SCORE does not enter review" takes effect —
    as a filter over the ranked output, not a mutation of the ranking.
    """
    return [e for e in entries if e.get("in_review")]
