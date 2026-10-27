"""Offline tests for the diagnostic-only prose audit of Agent answers.

Every expected value here is hand-checkable arithmetic in base units, per the
repo's discipline for deterministic modules.
"""

from __future__ import annotations

from pathlib import Path

from src.cn.checker.answer_audit import (
    AUDIT_STATUS,
    MAX_STORED_FINDINGS,
    audit_answer,
    facts_from_snapshot,
)
from src.validation import check_source_is_model_free, checker_module_source

FY25_REVENUE = 123_456_789_000.0          # = 1,234.56789 亿元
FY24_REVENUE = 100_000_000_000.0          # = 1,000.00 亿元
FY25_NET_PROFIT = 60_000_000_000.0

SNAPSHOT = {
    "snapshot_id": "600519.SH_audit_v1",
    "symbol": "600519.SH",
    "research_as_of": "2026-04-01T00:00:00+08:00",
    "data": {
        "profile": {"name": "测试样例"},
        "bars": [
            {"trade_date": "2026-03-31", "close": 1485.6, "adjustment": "RAW"},
            {"trade_date": "2026-03-30", "close": 1500.0, "adjustment": "QFQ"},
        ],
        "statements": [
            {
                "fiscal_period": "2025FY", "period_basis": "2025FY",
                "currency": "CNY", "unit": "CNY",
                "published_at": "2026-03-20T00:00:00+08:00",
                "available_at": "2026-03-20T00:00:00+08:00",
                "values": {"revenue": FY25_REVENUE, "net_profit": FY25_NET_PROFIT},
            },
            {
                "fiscal_period": "2024FY", "period_basis": "2024FY",
                "currency": "CNY", "unit": "CNY",
                "published_at": "2025-03-20T00:00:00+08:00",
                "available_at": "2025-03-20T00:00:00+08:00",
                "values": {"revenue": FY24_REVENUE},
            },
            {
                # Published after the cutoff — it can neither excuse nor condemn
                # a figure in an answer written on 2026-04-01.
                "fiscal_period": "2026Q1", "period_basis": "2026Q1",
                "currency": "CNY", "unit": "CNY",
                "published_at": "2026-04-28T00:00:00+08:00",
                "available_at": "2026-04-28T00:00:00+08:00",
                "values": {"revenue": 40_000_000_000.0, "ebit": 25_000_000.0},
            },
        ],
    },
}


def _audit(text: str, payload=SNAPSHOT, **kwargs) -> dict:
    return audit_answer(text, snapshot_payload=payload, **kwargs)


def test_rounding_to_the_written_digits_is_not_punished() -> None:
    """1,234.57 亿元 is 211,000 元 off the disclosure; half-ULP of 「.57」 is 500,000 元."""
    result = _audit("公司2025年全年营业收入为 1,234.57 亿元。")

    assert result["status"] == AUDIT_STATUS
    assert result["claims_extracted"] == 1
    assert result["error_findings"] == 0, result["findings"]


def test_fabricated_magnitude_is_reported_with_the_disclosed_value() -> None:
    result = _audit("公司2025年全年营业收入为 1,700.00 亿元。")

    assert result["error_findings"] >= 1
    numeric = [f for f in result["findings"] if f["check_type"] == "numeric_error"]
    assert numeric, result["findings"]
    assert "2025FY" in numeric[0]["expected"]


def test_a_ladder_slip_is_a_unit_error_not_a_wrong_number() -> None:
    """12,345,678.90 元 is the disclosure divided by exactly 10,000 — the number is
    right and the unit word is wrong, and §7.2 forbids calling that a wrong number."""
    result = _audit("公司2025年全年营业收入为 12,345,678.90 元。")

    types = {f["check_type"] for f in result["findings"]}
    assert "unit_error" in types, result["findings"]
    assert "numeric_error" not in types


def test_a_correct_derived_figure_is_flagged_and_that_is_the_documented_limit() -> None:
    """Characterization test for why this audit must not gate a conclusion.

    223,456,789,000 元 = 2025FY + 2024FY is correct arithmetic over disclosed
    values, yet it equals no single disclosure — so it reads exactly like a
    fabrication. If a future change teaches the audit about derived values, this
    is the test that must be updated deliberately, not as collateral.
    """
    combined = FY25_REVENUE + FY24_REVENUE
    result = _audit(f"公司2024与2025全年营业收入合计为 {combined/1e8:,.2f} 亿元。")

    assert combined == 223_456_789_000.0
    assert result["error_findings"] >= 1, "派生值的局限若被改掉，这里应先变红"


def test_a_ttm_sentence_is_read_as_an_as_filed_one() -> None:
    """Measured with ``scripts/measure_prose_derived_phrasing.py``.

    「2025年…TTM营业收入」 resolves to period ``2025FY`` and nothing records the TTM
    qualifier: ``DraftClaim`` has no basis field and ``check_report`` matches on
    (metric, period) only (the checker mentions ``period_basis`` in exactly one
    place, checker.py:793). So the audit compares a TTM figure against the
    as-filed annual number — which is why a correct TTM reads as an error.
    """
    result = _audit("公司2025年全年TTM营业收入为 2,000.00 亿元。")

    numeric = [f for f in result["findings"] if f["check_type"] == "numeric_error"]
    assert numeric, result["findings"]
    assert "2025FY" in numeric[0]["expected"]


def test_widening_the_fact_base_by_period_key_would_produce_a_false_pass() -> None:
    """The guard against the obvious fix.

    Adding the engine's TTM row under the same (metric, period) as a disclosure
    makes the very same sentence pass. Here that "TTM row" is a made-up number, and
    the audit stops saying anything about it: a false pass, strictly worse than the
    false positive above. Any real fix has to carry the basis on the claim *and*
    select facts by it — never widen this key.
    """
    import copy

    polluted = copy.deepcopy(SNAPSHOT)
    extra = dict(polluted["data"]["statements"][0])
    extra["values"] = {"revenue": 200_000_000_000.0}
    polluted["data"]["statements"].append(extra)

    clean = _audit("公司2025年全年TTM营业收入为 2,000.00 亿元。")
    widened = _audit("公司2025年全年TTM营业收入为 2,000.00 亿元。", polluted)

    assert clean["error_findings"] >= 1
    assert widened["fact_base_size"] == clean["fact_base_size"] + 1
    assert [f for f in widened["findings"] if f["check_type"] == "numeric_error"] == [], (
    "同键塞进第二个值就把错误数字放行了——这条断言失败说明事实库被放宽了，"
    "必须先给 claim 带上期间口径再谈派生值")


def test_figures_inside_tables_reach_no_verdict() -> None:
    """Measured on five reports (346–807 disclosures each): tables yield 0 claims,
    because the extractor needs metric, number and unit word in one sentence. The
    audit therefore has to report that it saw figures it could not turn into claims.
    """
    answer = (
        "## 收入\n\n"
        "| 期间 | 营业收入（CNY） | Evidence ID |\n"
        "|---|---:|---|\n"
        f"| 2025FY | {FY25_REVENUE:,.2f} | `fact_600519_SH_revenue_2025FY` |\n"
    )
    result = _audit(answer)

    assert result["claims_extracted"] == 0
    assert result["numeric_literals_in_answer"] > 0
    assert result["findings_total"] == 0


def test_post_cutoff_disclosures_never_join_the_fact_base() -> None:
    facts = facts_from_snapshot(SNAPSHOT)

    assert "ebit" not in {fact.metric for fact in facts}
    assert "2026Q1" not in {fact.period_key for fact in facts}
    assert "2025FY" in {fact.period_key for fact in facts}


def test_only_raw_prices_join_the_fact_base() -> None:
    """A QFQ close is an adjusted series value, not a disclosed market price."""
    closes = [(fact.period_key, fact.value) for fact in facts_from_snapshot(SNAPSHOT)
              if fact.metric == "close"]

    assert closes == [("2026-03-31", 1485.6)]


def test_the_audit_never_blocks_and_always_declares_its_limits() -> None:
    result = _audit("随便写点东西，公司2025年全年营业收入为 999.00 亿元。")

    assert result["blocking"] is False
    assert result["model_free"] is True
    assert len(result["caveats"]) >= 3


def test_degraded_input_is_declared_instead_of_raising() -> None:
    for payload in ({}, {"snapshot_id": "", "data": None}, SNAPSHOT):
        result = _audit("", payload=payload)

        assert result["status"] in {AUDIT_STATUS, "audit_failed", "audit_skipped"}
        assert result["blocking"] is False


def test_findings_are_bounded_so_a_task_record_stays_a_report() -> None:
    answer = "".join(
        f"公司2025年全年营业收入为 {1700.00 + index:.2f} 亿元。"
        for index in range(MAX_STORED_FINDINGS + 5)
    )
    result = _audit(answer)

    assert result["findings_total"] > MAX_STORED_FINDINGS
    assert len(result["findings"]) == MAX_STORED_FINDINGS
    assert result["findings_truncated"] is True


def test_the_audit_imports_no_model_client() -> None:
    """The decision side stays model-free — the same rule CARD-05's checker obeys."""
    problems = check_source_is_model_free(
        checker_module_source(Path("src/cn/checker/answer_audit.py")),
        label="answer_audit.py",
    )

    assert problems == []
