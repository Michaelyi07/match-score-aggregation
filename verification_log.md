# Verification log — Multi-factor Score Aggregation

Environment: Windows (win32), Python 3.13.14, pytest 9.2.0, no third-party dependencies (standard library only).
Date: 2026-12-01 (UTC+8); test suite re-run 2026-12-02 after the AC4 rework
(one new test). All data fictional.

Note: local filesystem prefixes in the raw outputs below are replaced with
`<python-install>` / `<repo-path>` for anonymity. All other lines — commands,
test names, results and timings — are verbatim.

## 1. Test suite (real command + raw output)

Command: `python -m pytest tests/ -v`

```
<python-install> PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
============================= test session starts =============================
platform win32 -- Python 3.13.14, pytest-9.2.0, pluggy-1.7.0 -- <python-install>
cachedir: .pytest_cache
rootdir: <repo-path>
configfile: pytest.ini
plugins: anyio-4.16.0, platformdirs-4.14.5, asyncio-1.5.0
asyncio: mode=Mode.STRICT, debug=False, asyncio_default_fixture_loop_scope=None, asyncio_default_test_loop_scope=function
collecting ... collected 14 items

tests/test_match_score.py::test_ac1_deterministic_across_runs PASSED     [  7%]
tests/test_match_score.py::test_ac1_full_tie_input_order_stable PASSED   [ 14%]
tests/test_match_score.py::test_ac2_tie_complementarity_first PASSED     [ 21%]
tests/test_match_score.py::test_ac2_tie_activity_second PASSED           [ 28%]
tests/test_match_score.py::test_ac2_tie_id_third PASSED                  [ 35%]
tests/test_match_score.py::test_ac3_reconciliation PASSED                [ 42%]
tests/test_match_score.py::test_ac3_reconciliation_randomized PASSED     [ 50%]
tests/test_match_score.py::test_ac3_clamp_and_rounding_edges PASSED      [ 57%]
tests/test_match_score.py::test_ac4_below_threshold_excluded PASSED      [ 64%]
tests/test_match_score.py::test_ac4_boundary_inclusive PASSED            [ 71%]
tests/test_match_score.py::test_ac4_review_view_filters_below_threshold PASSED [ 78%]
tests/test_match_score.py::test_tier_boundaries_inclusive PASSED         [ 85%]
tests/test_match_score.py::test_top_n_default_and_config PASSED          [ 92%]
tests/test_match_score.py::test_input_validation PASSED                  [100%]

============================= 14 passed in 0.23s ==============================
```

## 2. CI algo_version check (real command + raw output)

Command: `python scripts/check_algo_version.py`

```
OK: src\match_score.py unchanged since HEAD (algo_version=1.0.1)

```

## 3. Mutation experiment (determinism of the CI gate)

Mutating the normalization formula in src/match_score.py WITHOUT bumping
ALGO_VERSION makes the check fail and name the module (exit code 1); restoring
the file makes it pass again (exit code 0). The gate compares the SHA-256 of
the module against the pinned blob in baselines/match_score.sha256.

## 4. AC4 rework (2026-12-02): the new test is a real guard

The reviewer asked for a test that exercises `candidates_for_review()` — the
layer that actually removes below-threshold candidates from the results.
`test_ac4_review_view_filters_below_threshold` calls
`candidates_for_review(select_top_n(...))`, asserts the below-threshold
candidate (score 35.0) is absent, the 70.0/60.0 candidates are present, and
that exactly 50.0 enters while 49.9 does not.

Guard-quality check (mutation): replacing the filter body
`[e for e in entries if e.get("in_review")]` with `list(entries)` makes this
new test FAIL (`1 failed`); restoring it makes the full suite pass
(`14 passed`). `src/match_score.py` is unchanged, so
`scripts/check_algo_version.py` still reports OK and ALGO_VERSION remains
1.0.1 — no scoring logic was touched.
