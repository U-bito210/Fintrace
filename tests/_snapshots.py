"""Skip gates for tests that assert against local (git-ignored) Tushare snapshots.

`data/` is git-ignored by design (see AGENTS.md), so a fresh clone has only the
six illustrative demo snapshots that ``scripts/bootstrap_demo.py`` creates.  The
tests below assert against real provider data — peer coverage, real KPI
evidence, the report CLI's provenance block — and none of that can be derived
from the illustrative fixtures.

They are therefore *skipped with an explicit reason* instead of failing, so that
``pytest`` on a clone (and on CI) is green while the coverage gap stays visible
in the summary line.  Skipping is the honest option: shipping real Tushare
snapshots is not allowed, and a test that silently degrades its assertions would
be worse than one that says it did not run.

To run them, collect the snapshots first (``docs/RUN_GUIDE.md`` §「真实 Tushare
快照」): they live under ``data/snapshots/cn/`` and are addressed by id.
"""

from __future__ import annotations

from pathlib import Path

import pytest

#: The provider's on-disk location, resolved like the tests themselves do.
SNAPSHOT_DIR = Path(__file__).resolve().parents[1] / "data" / "snapshots" / "cn"


def missing_snapshots(*snapshot_ids: str) -> tuple[str, ...]:
    """The ids whose JSON file is absent, in the order they were asked for."""
    return tuple(
        snapshot_id
        for snapshot_id in snapshot_ids
        if not (SNAPSHOT_DIR / f"{snapshot_id}.json").is_file()
    )


def requires_snapshots(*snapshot_ids: str):
    """Mark a test as skipped unless every named snapshot is present locally."""
    missing = missing_snapshots(*snapshot_ids)
    missing_text = "、".join(missing) if missing else "（无）"
    reason = (
        f"本地 Tushare 快照缺失：{missing_text}；data/ 不入库，"
        "采集后（见 docs/RUN_GUIDE.md）即可运行这条用例"
    )
    return pytest.mark.skipif(bool(missing), reason=reason)


def requires_symbol_snapshot(symbol: str):
    """Mark a test as skipped unless at least one snapshot of *symbol* exists."""
    present = any(SNAPSHOT_DIR.glob(f"{symbol}_*.json"))
    return pytest.mark.skipif(
        not present,
        reason=(
            f"本地没有 {symbol} 的任何快照；data/ 不入库，"
            "采集后（见 docs/RUN_GUIDE.md）即可运行这条用例"
        ),
    )


__all__ = [
    "SNAPSHOT_DIR",
    "missing_snapshots",
    "requires_snapshots",
    "requires_symbol_snapshot",
]
