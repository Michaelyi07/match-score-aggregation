# -*- coding: utf-8 -*-
"""AC mapping (order text verbatim -> tests):

AC1 "Identical input, ranking is exactly identical across multiple runs (test)"
        -> test_ac1_deterministic_across_runs, test_ac1_full_tie_input_order_stable
AC2 "Ties are ranked by the specified rules (test)"
        -> test_ac2_tie_complementarity_first / _activity_second / _id_third
AC3 "Sum of per-factor contributions minus penalties equals the total (test)"
        -> test_ac3_reconciliation / test_ac3_reconciliation_randomized
AC4 "Candidates below the threshold do not appear in the results (test)"
        -> test_ac4_below_threshold_excluded / test_ac4_boundary_inclusive
        / test_ac4_review_view_filters_below_threshold (the candidates_for_review
          layer that actually removes below-threshold entries from the results)

Edge-case gates: clamping, one-decimal rounding, degenerate range, N=0,
fewer-than-N, tier boundaries 80/60, penalty-only negative clamp.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from match_score import (  # noqa: E402
    DEFAULT_SD_MIN_SCORE,
    DEFAULT_TOP_N,
    ScoringError,
    candidates_for_review,
    score_candidate,
    select_top_n,
    tier_of,
)

SPECS = [
    {"factor": "complementarity", "weight": 0.4, "lower": 0.0, "upper": 1.0},
    {"factor": "capacity", "weight": 0.3, "lower": 0.0, "upper": 100.0},
    {"factor": "distance", "weight": 0.3, "lower": 0.0, "upper": 50.0},
]


def _cand(cid: str, comp: float, cap: float, dist: float, act: float = 0.5) -> dict:
    return {
        "id": cid,
        "complementarity": comp,
        "capacity": cap,
        "distance": dist,
        "activity30d": act,
    }


# ---------- AC1: identical input -> identical ranking across runs ----------

def test_ac1_deterministic_across_runs():
    cands = [
        _cand(f"c{i:02d}", comp=0.4 + (i % 3) * 0.1, cap=50 + i, dist=40 - i, act=(i % 5) / 10)
        for i in range(30)
    ]
    run1 = [(e["candidate_id"], e["score"]) for e in select_top_n(cands, SPECS, top_n=20)]
    for _ in range(9):
        run_n = [(e["candidate_id"], e["score"]) for e in select_top_n(cands, SPECS, top_n=20)]
        assert run_n == run1, "ranking differed between runs on identical input"


def test_ac1_full_tie_input_order_stable():
    # Every key identical except id; ids unique so ranking is fully determined.
    cands = [_cand(f"id-{i}", comp=0.5, cap=50.0, dist=25.0) for i in range(8)]
    out = select_top_n(cands, SPECS)
    assert [e["candidate_id"] for e in out] == [f"id-{i}" for i in range(8)]


# ---------- AC2: tie-break rules in the specified order ----------

def test_ac2_tie_complementarity_first():
    # Tie at 40.0 built differently: complementarity 1.0 alone (0.4*100),
    # vs capacity 100% + distance 100%? No: 0.3*100/100=30 + 0.3*0/50=0 -> 30.
    # Correct pair: comp 0.6 (0.4*60=24) vs capacity 100% (30) - not a tie.
    # True tie: comp 0.75 -> 30.0, and capacity 1.0 -> 30.0.
    lo = {"id": "c-lo", "complementarity": 0.0, "capacity": 100.0, "distance": 0.0}
    hi = {"id": "c-hi", "complementarity": 0.75, "capacity": 0.0, "distance": 0.0}
    out = select_top_n([lo, hi], SPECS)
    scores = {e["candidate_id"]: e["score"] for e in out}
    assert scores["c-hi"] == scores["c-lo"] == 30.0, "fixture must produce a tie"
    assert out[0]["candidate_id"] == "c-hi", "higher complementarity wins the tie"


def test_ac2_tie_activity_second():
    # Same score AND same complementarity -> higher activity30d first.
    a = _cand("a", comp=1.0, cap=0.0, dist=0.0, act=0.1)
    b = _cand("b", comp=1.0, cap=0.0, dist=0.0, act=0.9)
    out = select_top_n([b, a], SPECS)  # deliberately reversed input order
    assert [e["candidate_id"] for e in out] == ["b", "a"]


def test_ac2_tie_id_third():
    a = _cand("B-2", comp=1.0, cap=0.0, dist=0.0, act=0.5)
    b = _cand("A-9", comp=1.0, cap=0.0, dist=0.0, act=0.5)
    out = select_top_n([a, b], SPECS)
    assert [e["candidate_id"] for e in out] == ["A-9", "B-2"]


# ---------- AC3: contributions minus penalties == total ----------

def test_ac3_reconciliation():
    r = score_candidate(_cand("x", comp=0.6, cap=70.0, dist=10.0), SPECS, penalties=[2.5, 1.25])
    total = sum(c.contribution for c in r.contributions) - r.penalty
    assert abs(total - r.score) <= 1e-9, "breakdown must reconcile exactly (1-decimal grid)"
    assert r.reconcile()


def test_ac3_reconciliation_randomized():
    rng = random.Random(42)
    for _ in range(200):
        c = _cand(
            "r",
            comp=rng.random(),
            cap=rng.uniform(0, 100),
            dist=rng.uniform(0, 50),
        )
        pens = [rng.uniform(0, 20) for _ in range(rng.randint(0, 4))]
        r = score_candidate(c, SPECS, penalties=pens)
        total = sum(x.contribution for x in r.contributions) - r.penalty
        if r.clamped:
            # Clamped: score is the 0/100 boundary; raw_score carries the audit value.
            assert r.score in (0.0, 100.0)
            assert abs(r.raw_score - total) <= 1e-9
        else:
            assert abs(total - r.score) <= 1e-9, (total, r.score)
        assert r.reconcile()


def test_ac3_clamp_and_rounding_edges():
    # Negative raw score clamps to 0.0 exactly.
    r = score_candidate(_cand("neg", comp=0.0, cap=0.0, dist=0.0), SPECS, penalties=[50.0])
    assert r.score == 0.0 and r.clamped and r.raw_score < 0.0
    assert r.reconcile()
    # Over-100 needs weights that can exceed 100: use a single factor over norm.
    r2 = score_candidate(
        {"id": "big", "complementarity": 1.0, "capacity": 100.0, "distance": 50.0},
        SPECS, penalties=[],
    )
    assert r2.score == 100.0 and not r2.clamped and r2.raw_score == 100.0
    # Force over-100 via extra specs (weights sum > 1); both factors present.
    over2 = score_candidate(
        {"id": "over", "complementarity": 1.0, "capacity": 100.0},
        [{"factor": "complementarity", "weight": 1.0}, {"factor": "capacity", "weight": 0.5}],
    )
    assert over2.score == 100.0 and over2.clamped and over2.raw_score == 150.0
    # One-decimal rounding on the fixed-point path, half-up.
    r3 = score_candidate(
        {"id": "z", "complementarity": 0.3333, "capacity": 0.0, "distance": 0.0},
        [{"factor": "complementarity", "weight": 1.0}],
    )
    assert r3.score == 33.3
    # Half-up boundary: 0.335 -> 0.34 of 100-scale? 100*0.335=33.5 -> 33.5 stays
    r4 = score_candidate(
        {"id": "w", "complementarity": 0.335, "capacity": 0.0, "distance": 0.0},
        [{"factor": "complementarity", "weight": 1.0}],
    )
    assert r4.score == 33.5
    # Half-up rounds 33.55 -> 33.6 (Decimal(str) avoids float 33.549999...).
    r5 = score_candidate(
        {"id": "v", "complementarity": 0.3355, "capacity": 0.0, "distance": 0.0},
        [{"factor": "complementarity", "weight": 1.0}],
    )
    assert r5.score == 33.6


# ---------- AC4: below-threshold candidates never enter review ----------

def test_ac4_below_threshold_excluded():
    cands = [_cand("hi", comp=1.0, cap=100.0, dist=0.0), _cand("lo", comp=0.2, cap=10.0, dist=40.0)]
    out = select_top_n(cands, SPECS, sd_min_score=50)
    by_id = {e["candidate_id"]: e for e in out}
    assert by_id["lo"]["in_review"] is False
    assert by_id["hi"]["in_review"] is True


def test_ac4_boundary_inclusive():
    # Exactly 50.0 -> in review; 49.9 -> not. (Spec: below SD_MIN_SCORE excluded.)
    near = {"id": "near", "complementarity": 0.5, "capacity": 0.0, "distance": 0.0}
    out = select_top_n([near], [{"factor": "complementarity", "weight": 1.0}], sd_min_score=50)
    assert out[0]["score"] == 50.0 and out[0]["in_review"] is True
    just_under = {"id": "under", "complementarity": 0.499, "capacity": 0.0, "distance": 0.0}
    out2 = select_top_n([just_under], [{"factor": "complementarity", "weight": 1.0}], sd_min_score=50)
    assert out2[0]["score"] < 50.0 and out2[0]["in_review"] is False


def test_ac4_review_view_filters_below_threshold():
    # The layer that actually implements "below-threshold candidates do not
    # appear in the results" is candidates_for_review() over the ranked output
    # (select_top_n only labels via in_review). Scores: hi=70.0, mid=60.0,
    # lo=8.0+3.0+24.0=35.0 -> below the 50 threshold.
    cands = [
        _cand("hi", comp=1.0, cap=100.0, dist=0.0),
        _cand("mid", comp=0.75, cap=100.0, dist=0.0),
        _cand("lo", comp=0.2, cap=10.0, dist=40.0),
    ]
    entries = select_top_n(cands, SPECS, sd_min_score=50)
    review = candidates_for_review(entries)
    ids = [e["candidate_id"] for e in review]
    assert "lo" not in ids, "below-threshold candidate must not appear in review results"
    assert "hi" in ids and "mid" in ids, "above-threshold candidates must enter review"
    assert all(e["in_review"] for e in review)
    # Boundary: exactly 50.0 enters the review view; 49.9 does not.
    at_boundary = select_top_n(
        [{"id": "at", "complementarity": 0.5, "capacity": 0.0, "distance": 0.0}],
        [{"factor": "complementarity", "weight": 1.0}],
        sd_min_score=50,
    )
    assert [e["candidate_id"] for e in candidates_for_review(at_boundary)] == ["at"]
    just_under = select_top_n(
        [{"id": "below", "complementarity": 0.499, "capacity": 0.0, "distance": 0.0}],
        [{"factor": "complementarity", "weight": 1.0}],
        sd_min_score=50,
    )
    assert candidates_for_review(just_under) == []


# ---------- tier boundaries and top-N config ----------

def test_tier_boundaries_inclusive():
    assert tier_of(100.0) == "High"
    assert tier_of(80.0) == "High"
    assert tier_of(79.9) == "Medium"
    assert tier_of(60.0) == "Medium"
    assert tier_of(59.9) == "Low"
    assert tier_of(0.0) == "Low"


def test_top_n_default_and_config():
    cands = [_cand(f"c{i:02d}", comp=1.0 - i * 0.02, cap=80.0, dist=5.0) for i in range(15)]
    out_default = select_top_n(cands, SPECS)
    assert len(out_default) == DEFAULT_TOP_N == 10
    out_n3 = select_top_n(cands, SPECS, top_n=3)
    assert [e["candidate_id"] for e in out_n3] == [e["candidate_id"] for e in out_default[:3]]
    assert select_top_n(cands, SPECS, top_n=0) == []
    few = select_top_n(cands[:4], SPECS, top_n=10)
    assert len(few) == 4


def test_input_validation():
    import pytest

    with pytest.raises(ScoringError):
        score_candidate({"id": "x"}, SPECS)  # missing factor
    with pytest.raises(ScoringError):
        score_candidate(_cand("x", 0.5, 50, 25), [{"factor": "capacity", "weight": 1.5}])
    with pytest.raises(ScoringError):
        select_top_n([_cand("x", 0.5, 50, 25)], SPECS, top_n=-1)
