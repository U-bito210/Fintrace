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
    derived_window_facts,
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


def _income(period: str, revenue: float, available_at: str) -> dict:
    """One income statement as a snapshot payload carries it (``providers/snapshot.py``)."""
    return {
        "statement_type": "income", "fiscal_period": period, "period_basis": period,
        "currency": "CNY", "unit": "CNY",
        "published_at": available_at, "available_at": available_at,
        "values": {"revenue": revenue},
    }


#: A filing history that *can* produce window rows, so the window filter has something
#: to filter. Every number below is hand-checkable:
#:   TTM(2025 前三季度) = 20259M + 2024FY − 20249M = 900 + 1,000 − 800 = 1,100 亿元
#:   TTM(2025 上半年)   = 2025H1 + 2024FY − 2024H1 = 700 + 1,000 − 500 = 1,200 亿元
#:   TTM(2024FY)        = the annual filing itself = 1,000 亿元
#:   单季 2024Q3 = 20249M − 2024H1 = 800 − 500 = 300 亿元
#:   单季 2024Q4 = 2024FY − 20249M = 1,000 − 800 = 200 亿元
#:   单季 2025Q1 = Q1 报表本身 = 300 亿元（单源，账本不为它铸造计算记录）
#:   单季 2025Q2 = 2025H1 − 2025Q1 = 700 − 300 = 400 亿元
#:   单季 2025Q3 = 20259M − 2025H1 = 900 − 700 = 200 亿元
#: 2025Q1 has no 2024Q1 to complete its TTM window, so it yields no TTM row.
NINE_MONTH_SNAPSHOT = {
    "snapshot_id": "600519.SH_ttm_v1",
    "symbol": "600519.SH",
    "research_as_of": "2026-04-01T00:00:00+08:00",
    "data": {
        "profile": {"name": "测试样例"},
        "bars": [],
        "statements": [
            _income("20259M", 90_000_000_000.0, "2025-10-30T00:00:00+08:00"),
            _income("2025H1", 70_000_000_000.0, "2025-08-30T00:00:00+08:00"),
            _income("2025Q1", 30_000_000_000.0, "2025-04-30T00:00:00+08:00"),
            _income("2024FY", 100_000_000_000.0, "2025-03-20T00:00:00+08:00"),
            _income("20249M", 80_000_000_000.0, "2024-10-30T00:00:00+08:00"),
            _income("2024H1", 50_000_000_000.0, "2024-08-30T00:00:00+08:00"),
        ],
    },
}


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
    values, yet it equals no single disclosure and no TTM window either — so it
    still reads exactly like a fabrication. v3.12 taught the audit about TTM; this
    test pins the derived shapes it still cannot see.
    """
    combined = FY25_REVENUE + FY24_REVENUE
    result = _audit(f"公司2024与2025全年营业收入合计为 {combined/1e8:,.2f} 亿元。")

    assert combined == 223_456_789_000.0
    assert result["error_findings"] >= 1, "该派生形态若被放行，说明窗口过滤被放宽了"


def test_the_engine_rows_join_the_base_under_the_ledgers_ids() -> None:
    """``derived_window_facts`` must not invent identifiers, nor widen silently.

    ``EvidenceLedger.add_derived_periods`` mints ``calc_ttm_…`` / ``calc_sq_…`` for a
    differenced row and reuses the disclosed ``fact_…`` id when one filing *is* the
    window (an annual report is its own TTM; a 一季报 is its own Q1). Same rule here,
    or a finding would cite an evidence id that no ledger has ever produced. The third
    assertion is the composition the envelope carries, so a base that grew is a stated
    fact rather than a quiet widening.
    """
    rows, warnings, composition = derived_window_facts(NINE_MONTH_SNAPSHOT)

    assert warnings == []
    assert {row.normalized_fact_id: row.value for row in rows} == {
        "fact_600519_SH_revenue_2024FY": 100_000_000_000.0,
        "calc_ttm_revenue_20259M": 110_000_000_000.0,
        "calc_ttm_revenue_2025H1": 120_000_000_000.0,
        "calc_sq_revenue_2024Q3": 30_000_000_000.0,
        "calc_sq_revenue_2024Q4": 20_000_000_000.0,
        "fact_600519_SH_revenue_2025Q1": 30_000_000_000.0,
        "calc_sq_revenue_2025Q2": 40_000_000_000.0,
        "calc_sq_revenue_2025Q3": 20_000_000_000.0,
    }
    assert {
        (row.period_key, row.period_basis) for row in rows
    } == {
        ("2024FY", "TTM"), ("20259M", "TTM"), ("2025H1", "TTM"),
        ("2024Q3", "SINGLE_QUARTER"), ("2024Q4", "SINGLE_QUARTER"),
        ("2025Q1", "SINGLE_QUARTER"), ("2025Q2", "SINGLE_QUARTER"),
        ("2025Q3", "SINGLE_QUARTER"),
    }
    assert composition == {
        "window_values": 8,
        "ttm_periods": 3,
        "ttm_values": 3,
        "quarter_periods": 5,
        "quarter_values": 5,
    }


def test_every_differenced_quarter_period_stays_in_the_base() -> None:
    """An answer may cite 2024第三季度 as legitimately as the current quarter.

    A budget that kept only the newest period was tried first and measured away: across
    the 145 local snapshots the whole window layer is at most 422 values beside the 381
    disclosed values of the same snapshot, and the slowest single call costs 3.7 ms
    (``scripts/measure_prose_derived_phrasing.py``), so keeping every period buys real
    coverage for nothing worth measuring. Dropping the older ones would have made a
    *correct* two-year-old quarter figure read as something the audit cannot see — the
    last assertion is what that claim rests on.
    """
    rows, _warnings, composition = derived_window_facts(NINE_MONTH_SNAPSHOT)
    quarters = {row.period_key for row in rows if row.period_basis == "SINGLE_QUARTER"}

    assert quarters == {"2024Q3", "2024Q4", "2025Q1", "2025Q2", "2025Q3"}
    assert composition["quarter_periods"] == 5


def test_a_ttm_row_is_knowable_only_after_its_newest_input() -> None:
    """The window is 20259M + 2024FY − 20249M; the last of those lands 2025-10-30."""
    rows, _warnings, _composition = derived_window_facts(NINE_MONTH_SNAPSHOT)
    by_id = {row.normalized_fact_id: row for row in rows}

    assert by_id["calc_ttm_revenue_20259M"].available_at == "2025-10-30T00:00:00+08:00"


def test_a_single_quarter_row_is_knowable_only_after_its_newest_input() -> None:
    """2025Q3 = 20259M − 2025H1, and the nine-month filing (2025-10-30) makes it known."""
    rows, _warnings, _composition = derived_window_facts(NINE_MONTH_SNAPSHOT)
    by_id = {row.normalized_fact_id: row for row in rows}

    assert by_id["calc_sq_revenue_2025Q3"].available_at == "2025-10-30T00:00:00+08:00"


def test_a_statement_after_the_cutoff_contributes_no_window() -> None:
    """2025FY arrives on 2026-04-28, ten days after the research date.

    Its annual filing would otherwise be its own TTM row *and* the newest quarter
    (2025Q4 = FY − 9M) — either could condemn, or bless, a figure nobody could have
    known yet.
    """
    import copy

    payload = copy.deepcopy(NINE_MONTH_SNAPSHOT)
    late = _income("2025FY", 130_000_000_000.0, "2026-04-28T00:00:00+08:00")
    payload["data"]["statements"].append(late)

    rows, _warnings, composition = derived_window_facts(payload)
    keys = {row.period_key for row in rows}

    assert keys == {
        "2024FY", "20259M", "2025H1",
        "2024Q3", "2024Q4", "2025Q1", "2025Q2", "2025Q3",
    }
    assert "2025FY" not in keys
    assert "2025Q4" not in keys
    assert composition["quarter_periods"] == 5


def test_a_named_ttm_figure_is_now_judged_against_ttm_rows() -> None:
    """1,100.00 亿元 = 900 + 1,000 − 800: correct, and said to be TTM in the sentence.

    Before v3.12 this was reported ``numeric_error`` against the annual figure — the
    false positive measured in ``scripts/measure_prose_derived_phrasing.py``.
    """
    result = _audit("公司2025年前三季度TTM营业收入为 1,100.00 亿元。", NINE_MONTH_SNAPSHOT)

    assert result["claims_extracted"] == 1
    assert result["derived_values_in_base"] == 8
    assert result["error_findings"] == 0, result["findings"]


def test_a_single_quarter_figure_is_judged_against_the_quarter_only() -> None:
    """400 亿元 = 2025H1 − 2025Q1: a quarter no filing prints as a statement row.

    Before the quarter tag was representable, 「2025年第二季度」 resolved to ``2025FY`` and
    a correct quarter number was compared against the annual disclosure. The expected
    value names the *quarter* key, so a finding cannot be misread as a nine-month
    correction, and the evidence id is the differenced row's, not a filing's.
    """
    right = _audit("公司2025年第二季度营业收入为 400.00 亿元。", NINE_MONTH_SNAPSHOT)
    wrong = _audit("公司2025年第二季度营业收入为 450.00 亿元。", NINE_MONTH_SNAPSHOT)

    assert right["error_findings"] == 0, right["findings"]
    numeric = [f for f in wrong["findings"] if f["check_type"] == "numeric_error"]
    assert numeric, wrong["findings"]
    assert numeric[0]["expected"] == "40,000,000,000元（2025Q2）"
    assert numeric[0]["evidence_ids"] == ["calc_sq_revenue_2025Q2"]


def test_an_older_quarter_is_answered_by_its_own_row() -> None:
    """Coverage the budget would have thrown away: 2024Q3 is judged, not shrugged at.

    2024Q3 (= 800 − 500 = 300 亿元) is a two-year-old differenced quarter, and a
    research answer does cite those. With the whole derivation in the base it matches
    its own row; the same sentence one 亿 higher is a ``numeric_error`` pointed at
    2024Q3 — not at whatever newest quarter the base happened to keep.
    """
    right = _audit("公司2024年第三季度营业收入为 300.00 亿元。", NINE_MONTH_SNAPSHOT)
    wrong = _audit("公司2024年第三季度营业收入为 350.00 亿元。", NINE_MONTH_SNAPSHOT)

    assert right["error_findings"] == 0, right["findings"]
    numeric = [f for f in wrong["findings"] if f["check_type"] == "numeric_error"]
    assert numeric, wrong["findings"]
    assert numeric[0]["expected"] == "30,000,000,000元（2024Q3）"
    assert numeric[0]["evidence_ids"] == ["calc_sq_revenue_2024Q3"]


def test_a_quarter_sentence_cannot_borrow_the_cumulative_row() -> None:
    """The window still filters by kind when the base holds every period.

    「2024年前三季度」 quoting 300 亿元 claims a *cumulative* figure; 300 亿元 is real
    (it is 2024Q3 and also the disclosed 2025Q1) but it is not what the nine-month
    window holds, so the sentence comes back ``period_error`` pointed at the 800 亿元
    the nine-month disclosure actually reports. Widening the base adds rows to compare
    against; it does not loosen what a period is allowed to mean.
    """
    wrong_cumulative = _audit(
        "公司2024年前三季度营业收入为 300.00 亿元。", NINE_MONTH_SNAPSHOT)

    flagged = [
        f for f in wrong_cumulative["findings"]
        if f["check_type"] in {"numeric_error", "period_error"}
    ]
    assert [f["check_type"] for f in flagged] == ["period_error"], (
        wrong_cumulative["findings"])
    assert flagged[0]["expected"] == "80,000,000,000元（20249M）"


def test_a_first_quarter_stays_an_as_filed_disclosure() -> None:
    """Q1 is a *reported* statement, so 「2025年第一季度」 is not a derived window.

    The engine does difference out a Q1 row (a 一季报 is its own quarter), but a draft
    naming the first quarter is quoting a filing that exists, and the as-filed row is
    what answers it — see ``QUARTER_WINDOW_TAGS``. Pinning this here keeps a future
    "consistency" edit from putting Q1 into the window vocabulary and turning ordinary
    first-quarter sentences into ones the base cannot answer.
    """
    result = _audit("公司2025年第一季度营业收入为 300.00 亿元。", NINE_MONTH_SNAPSHOT)

    assert result["error_findings"] == 0, result["findings"]
    cited = [f for f in result["findings"] if f["evidence_ids"]]
    assert cited == [] or all(
        "fact_600519_SH_revenue_2025Q1" in f["evidence_ids"] for f in cited
    ), result["findings"]


def test_a_fabricated_ttm_figure_is_still_a_numeric_error() -> None:
    """The widening only forgives the number the filings actually produce."""
    result = _audit("公司2025年前三季度TTM营业收入为 1,150.00 亿元。", NINE_MONTH_SNAPSHOT)

    numeric = [f for f in result["findings"] if f["check_type"] == "numeric_error"]
    assert numeric, result["findings"]
    assert numeric[0]["expected"] == "110,000,000,000元（20259M）"
    assert numeric[0]["evidence_ids"] == ["calc_ttm_revenue_20259M"]


def test_an_as_filed_sentence_cannot_borrow_the_ttm_row() -> None:
    """The guard v3.10 asked for, now enforced by the window rather than by fear.

    Same period, same metric, same 1,100 亿元 — but the sentence names no window, so
    it claims an as-filed nine-month figure and is judged against one (900 亿元). A
    TTM row must never be able to satisfy it, or widening the base would turn a
    fabricated number into a silent pass.
    """
    result = _audit("公司2025年前三季度营业收入为 1,100.00 亿元。", NINE_MONTH_SNAPSHOT)

    numeric = [f for f in result["findings"] if f["check_type"] == "numeric_error"]
    assert numeric, result["findings"]
    assert numeric[0]["expected"] == "90,000,000,000元（20259M）"
    assert numeric[0]["evidence_ids"] == ["fact_600519_SH_revenue_20259M"]


def test_a_ttm_growth_claim_is_not_recomputed_from_as_filed_rows() -> None:
    """「TTM 同比增长」 divides TTM by TTM, and this history has no 2024 TTM window.

    With no window on the claim, the checker took the as-filed ends and computed
    (900 − 800) / 800 = +12.5%, reporting a 10% sentence as an arithmetic error. Now
    it says what it cannot see instead of answering a different question.
    """
    result = _audit("公司2025年前三季度TTM营业收入同比增长 10.00%。", NINE_MONTH_SNAPSHOT)

    types = {f["check_type"] for f in result["findings"]}
    assert "calculation_error" not in types, result["findings"]
    assert "missing_citation" in types, result["findings"]
    assert result["error_findings"] == 0


def test_an_unusable_income_row_is_declared_and_the_rest_stay_auditable() -> None:
    """One bad row must not cost the audit its whole window layer.

    The engine needs 2024H1 for the 2025H1 TTM and for the 2024Q3 quarter, so dropping
    it loses exactly those two and says so — the nine-month window keeps being checked,
    the newest quarter is still there, and the envelope carries the reason instead of
    quietly having fewer facts.
    """
    import copy

    payload = copy.deepcopy(NINE_MONTH_SNAPSHOT)
    for item in payload["data"]["statements"]:
        if item["fiscal_period"] == "2024H1":
            item["unexpected_provider_key"] = 1

    rows, warnings, composition = derived_window_facts(payload)
    result = _audit("公司2025年前三季度TTM营业收入为 1,100.00 亿元。", payload)

    assert {row.period_key for row in rows} == {
        "2024FY", "20259M", "2024Q4", "2025Q1", "2025Q2", "2025Q3",
    }
    assert composition["ttm_periods"] == 2
    assert composition["quarter_periods"] == 4
    assert any(item.startswith("derived_row_unusable:2024H1") for item in warnings)
    assert result["derivation_warnings"] == warnings[:6]
    assert result["error_findings"] == 0, result["findings"]


def test_a_duplicated_period_keeps_the_last_row() -> None:
    """The gate's rule, reused: one row per period, last one wins.

    Anything else would put two conflicting values under one evidence id, and the
    audit would then be judging a sentence against whichever row the dict happened to
    keep while citing an id whose meaning changed.
    """
    import copy

    payload = copy.deepcopy(NINE_MONTH_SNAPSHOT)
    payload["data"]["statements"].append(
        _income("20259M", 95_000_000_000.0, "2025-10-31T00:00:00+08:00")
    )

    rows, warnings, composition = derived_window_facts(payload)
    by_key = {row.period_key: row.value for row in rows}

    assert warnings == []
    assert by_key["20259M"] == 115_000_000_000.0      # 950 + 1,000 − 800
    assert len([row for row in rows if row.period_key == "20259M"]) == 1
    assert composition["window_values"] == 8
    assert by_key["2025Q3"] == 25_000_000_000.0       # 950 − 700: every window moves with it


def test_no_window_rows_means_a_window_sentence_is_unverified_not_passed() -> None:
    """``SNAPSHOT`` carries no ``statement_type``, so nothing is derivable.

    The audit has to keep working and say plainly that it could not build any window:
    a TTM sentence there is unverifiable, never read as verified.
    """
    result = _audit("公司2025年前三季度TTM营业收入为 1,100.00 亿元。")

    assert result["derived_values_in_base"] == 0
    assert result["status"] == AUDIT_STATUS
    assert result["error_findings"] == 0
    assert any("推不出任何 TTM 行" in item for item in result["caveats"])
    assert any("推不出任何单季行" in item for item in result["caveats"])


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
