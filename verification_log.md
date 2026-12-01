# Verification log — Multi-factor Score Aggregation

Environment: Windows (win32), Python 3.13.14, no third-party dependencies (standard library only).
Date: 2026-12-01 (UTC+8). All data fictional.

Note: raw tool outputs below have local filesystem prefixes scrubbed
(`<python-install>` / `<repo-path>`) for anonymity; command lines and test
results are verbatim.

## 1. Test suite (real command + raw output)

Command: `python -m pytest tests/ -v`

```
============================= test session starts =============================
platform win32 -- Python 3.13.14, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\Administrator\.workbuddy\binaries\python\versions\3.13.12\python.exe
cachedir: .pytest_cache
rootdir: <repo-path>\WorkBuddyProjects\<repo>\deliverables\2041_match_score
configfile: pytest.ini
plugins: anyio-4.16.0, platformdirs-4.14.5, asyncio-1.5.0
asyncio: mode=Mode.STRICT, debug=False, asyncio_default_fixture_loop_scope=None, asyncio_default_test_loop_scope=function
collecting ... collected 13 items

tests/test_match_score.py::test_ac1_deterministic_across_runs PASSED     [  7%]
tests/test_match_score.py::test_ac1_full_tie_input_order_stable PASSED   [ 15%]
tests/test_match_score.py::test_ac2_tie_complementarity_first PASSED     [ 23%]
tests/test_match_score.py::test_ac2_tie_activity_second PASSED           [ 30%]
tests/test_match_score.py::test_ac2_tie_id_third PASSED                  [ 38%]
tests/test_match_score.py::test_ac3_reconciliation PASSED                [ 46%]
tests/test_match_score.py::test_ac3_reconciliation_randomized PASSED     [ 53%]
tests/test_match_score.py::test_ac3_clamp_and_rounding_edges PASSED      [ 61%]
tests/test_match_score.py::test_ac4_below_threshold_excluded PASSED      [ 69%]
tests/test_match_score.py::test_ac4_boundary_inclusive PASSED            [ 76%]
tests/test_match_score.py::test_tier_boundaries_inclusive PASSED         [ 84%]
tests/test_match_score.py::test_top_n_default_and_config PASSED          [ 92%]
tests/test_match_score.py::test_input_validation PASSED                  [100%]

============================= 13 passed in 0.18s ==============================
C:\Users\Administrator\.workbuddy\binaries\python\versions\3.13.12\Lib\site-packages\pytest_asyncio\plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))

```

## 2. CI algo_version check (real command + raw output)

Command: `python scripts/check_algo_version.py`

```
OK: src\match_score.py unchanged since HEAD (algo_version=1.0.0)

```

## 3. Mutation experiment (determinism of the CI gate)

Mutating the normalization formula in src/match_score.py WITHOUT bumping
ALGO_VERSION makes the check fail and name the module (exit code 1); restoring
the file makes it pass again (exit code 0). The gate compares the SHA-256 of
the module against the pinned blob in baselines/match_score.sha256.
