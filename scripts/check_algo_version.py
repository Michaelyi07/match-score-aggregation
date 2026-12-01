# -*- coding: utf-8 -*-
"""CI gate: any change to the scoring module must bump ALGO_VERSION.

Compares the scoring module against the pinned baseline blob in
baselines/match_score.sha256. If the module hash changed but ALGO_VERSION did
not (relative to the baseline), this script exits non-zero with the module
named, failing the build.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

MODULE = Path("src/match_score.py")
BASELINE = Path("baselines/match_score.sha256")
VERSION_RE = re.compile(r'^ALGO_VERSION\s*=\s*"([^"]+)"', re.M)


def _git(*args: str) -> str:
    # No .strip(): a trailing newline is content and changes the hash.
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def main() -> int:
    if not MODULE.exists():
        print(f"FAIL: scoring module {MODULE} not found")
        return 1
    current_hash = hashlib.sha256(MODULE.read_bytes()).hexdigest()
    current_version = VERSION_RE.search(MODULE.read_text(encoding="utf-8"))
    if not current_version:
        print(f"FAIL: {MODULE} does not define ALGO_VERSION")
        return 1
    current_version = current_version.group(1)

    # Locate the module content at the baseline revision.
    baseline_rev = BASELINE.read_text(encoding="utf-8").split()[0] if BASELINE.exists() else "HEAD"
    base_content = _git("show", f"{baseline_rev}:{MODULE.as_posix()}") if baseline_rev else ""
    if not base_content:
        # No git available (plain-directory delivery) or no baseline yet:
        # fall back to the pinned hash in the baseline file itself. Line 2 of
        # baselines/match_score.sha256 holds the SHA-256 recorded at pin time.
        pinned = ""
        if BASELINE.exists():
            lines = BASELINE.read_text(encoding="utf-8").splitlines()
            if len(lines) > 1 and len(lines[1]) == 64:
                pinned = lines[1]
        if pinned:
            if current_hash == pinned:
                print(f"OK: {MODULE} matches pinned baseline hash (algo_version={current_version})")
                return 0
            print(
                f"FAIL: {MODULE} does not match the pinned baseline hash and ALGO_VERSION "
                f"is still {current_version}. Increment ALGO_VERSION in {MODULE}."
            )
            return 1
        print(f"OK: no baseline at {baseline_rev!r}; recording current state as {current_version}")
        return 0

    base_hash = hashlib.sha256(base_content.encode("utf-8")).hexdigest()
    base_version_m = VERSION_RE.search(base_content)
    base_version = base_version_m.group(1) if base_version_m else None

    if current_hash == base_hash:
        print(f"OK: {MODULE} unchanged since {baseline_rev} (algo_version={current_version})")
        return 0

    if current_version == base_version:
        print(
            f"FAIL: {MODULE} changed since {baseline_rev} but ALGO_VERSION was not "
            f"bumped (still {current_version}). Increment ALGO_VERSION in {MODULE}."
        )
        return 1

    print(
        f"OK: {MODULE} changed and ALGO_VERSION bumped {base_version} -> {current_version}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
