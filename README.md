# Match Score Aggregation, Ranking and Top-N Extraction

Multi-factor candidate scoring for the matching pipeline: weighted factor
aggregation with penalty deductions, deterministic ranking, tiering and a
configurable review gate. Pure Python 3.11+ (standard library only), no
external services.

All data in this repository is fictional. No real persons or enterprises.

## Score model

```
score = clamp(sum_i(round1(100 * normalized_i * weight_i)) - round1(sum(penalties)), 0, 100)
```

- Each factor's raw value is clamped into `[lower, upper]` and normalized to
  `[0, 1]`: `normalized = (clamped - lower) / (upper - lower)`.
- Every contribution is rounded to one decimal **before** summing, on the same
  grid as the final score, so the recorded breakdown reconciles exactly:
  `sum(contributions) - penalty == score` (verified to 1e-9 in tests).
- Clamping to `[0, 100]` applies to the rounded aggregate; a clamped result
  keeps `raw_score` (pre-clamp) for audit.
- Rounding is half-up via `Decimal` (no float drift).

## Deterministic ranking

Sort key: `(-score, -complementarity, -activity30d, id)`. Equal scores break
by higher supply-demand complementarity, then higher last-30-day activity,
then candidate id ascending. Ids are unique, so ranking is fully determined —
identical input produces identical order across runs (AC1 test reruns the
ranking 10 times).

## Tiers and review gate

- `>= 80` High, `60-79` Medium, `< 60` Low (boundaries inclusive: 80.0 is
  High, 60.0 is Medium).
- Candidates with `score < SD_MIN_SCORE` (default 50) never enter review
  (`in_review: false`); a score of exactly 50.0 does enter review. The gate
  labels entries via `in_review`; `candidates_for_review(entries)` returns the
  review-only subset (filtering the ranked output, not mutating the ranking).
- Top-N cut (default 10) is applied after sorting; `top_n=0` returns an empty
  list; fewer than N candidates returns all.

## algo_version and CI enforcement

`ALGO_VERSION` in `src/match_score.py` is a code constant (`"1.0.1"`). Any
change to the scoring module without a version bump fails CI:

```
python scripts/check_algo_version.py
```

The script hashes `src/match_score.py` against the pinned baseline blob in
`baselines/match_score.sha256`. Verified by mutation experiment: mutating the
normalization formula without bumping the version exits 1 and names the
module; restoring passes (see `verification_log.md`).

## Running

```
python -m pytest tests/ -q          # 14 tests covering all acceptance criteria
python scripts/check_algo_version.py
```

Requires Python 3.11+ (standard library only; no third-party dependencies).
Environment variables are read by the caller, not this module; `SD_MIN_SCORE`
and top-N are function parameters (`select_top_n(..., sd_min_score=50,
top_n=10)`).

## Integration points (stubs per order terms)

- **Factor values and penalties**: supplied by the matching pipeline
  read-model. `score_candidate(candidate: Mapping, factor_specs: Sequence,
  penalties: Sequence[float])` accepts plain dicts — the pipeline adapter
  (not in this ticket) feeds rows in.
- **Config**: `SD_MIN_SCORE` / top-N arrive as parameters from the existing
  config service; defaults match the order text (50 / 10).
- **Persistence**: `ScoreResult.to_dict()` is JSON-serializable for the
  breakdown snapshot table; schema/migration is out of scope for this ticket.

## Test map (acceptance criteria -> tests)

| Acceptance criterion (order text) | Tests |
|---|---|
| Identical input, ranking identical across multiple runs | `test_ac1_deterministic_across_runs` (10 reruns), `test_ac1_full_tie_input_order_stable` |
| Ties ranked by the specified rules | `test_ac2_tie_complementarity_first`, `test_ac2_tie_activity_second`, `test_ac2_tie_id_third` |
| Sum of contributions minus penalties equals total | `test_ac3_reconciliation`, `test_ac3_reconciliation_randomized` (200 cases), `test_ac3_clamp_and_rounding_edges` |
| Below-threshold candidates absent from results | `test_ac4_below_threshold_excluded`, `test_ac4_boundary_inclusive`, `test_ac4_review_view_filters_below_threshold` (end-to-end through `candidates_for_review`, boundary 50.0 in / 49.9 out) |
| Top N (default 10, configurable) | `test_top_n_default_and_config` |
| Tiers >= 80 High / 60-79 Medium / < 60 Low | `test_tier_boundaries_inclusive` |
| algo_version bumped on scoring change (CI) | `scripts/check_algo_version.py` + mutation experiment (see `verification_log.md`) |

Input validation (`ScoringError` on missing factors, out-of-range weights,
negative top-N, non-string ids) is covered by `test_input_validation`.
