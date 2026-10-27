"""Derived period values (TTM / single quarter) with re-derivable provenance.

The Agent must never do financial arithmetic in prose (MASTER_PLAN §10 red line
one).  These tests cover the deterministic outlet: the period engine produces the
row, ``EvidenceLedger.add_derived_periods`` mints the calculation chain behind it,
and ``get_cn_financials`` exposes both.  Numbers below are hand-checkable.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from src.agents.tools.cn_tools import GetCnFinancialsTool
from src.cn.evidence import EvidenceLedger
from src.cn.periods import DerivedPeriod
from src.cn.providers.snapshot import SnapshotProvider

SYMBOL = "600519.SH"
CUTOFF = "2026-01-01T00:00:00+08:00"

#: revenue / net_profit, as-filed cumulative YTD, chronological.
INCOME = {
    "2024Q1": (250.0, 100.0),
    "2024H1": (600.0, 240.0),
    "20249M": (700.0, 300.0),
    "2024FY": (1000.0, 400.0),
    "2025Q1": (300.0, 120.0),
    "2025H1": (650.0, 260.0),
    "20259M": (1200.0, 500.0),
}


def _snapshot_payload(**overrides) -> dict:
    payload = {
        "schema_version": "cn-snapshot-1.0.0",
        "snapshot_id": "600519.SH_derived_v1",
        "provider": "illustrative",
        "symbol": SYMBOL,
        "research_as_of": CUTOFF,
        "fetched_at": CUTOFF,
        "data_quality": "illustrative",
        "data": {
            "profile": {"name": "示例公司", "entity_type": "operating_company"},
            "bars": [],
            "statements": [
                {
                    "statement_type": "income",
                    "fiscal_period": period,
                    "period_basis": f"{period}_CUMULATIVE",
                    "published_at": "2025-10-31T00:00:00+08:00",
                    "available_at": "2025-10-31T00:00:00+08:00",
                    "currency": "CNY",
                    "unit": "CNY",
                    "values": {"revenue": revenue, "net_profit": profit},
                }
                for period, (revenue, profit) in INCOME.items()
            ],
        },
    }
    payload.update(overrides)
    return payload


def _ledger_with_facts() -> EvidenceLedger:
    ledger = EvidenceLedger(snapshot_id="600519.SH_derived_v1")
    for period, (revenue, profit) in INCOME.items():
        for metric, value in (("revenue", revenue), ("net_profit", profit)):
            ledger.add_fact(
                evidence_id=f"fact_600519_SH_{metric}_{period}", symbol=SYMBOL,
                metric=metric, value=value, currency="CNY", unit="CNY",
                fiscal_period=period, period_basis=period,
                published_at="2025-10-31T00:00:00+08:00",
                available_at="2025-10-31T00:00:00+08:00", provider="snapshot",
                field_path=f"statements.income.{period}.{metric}",
            )
    return ledger


def _ttm_row() -> DerivedPeriod:
    return DerivedPeriod(
        "income", "20259M", "TTM", {"revenue": 1500.0},
        ("20259M", "2024FY", "20249M"),
    )


# ---------------------------------------------------------------------------
# Ledger: the calculation chain behind a derived row
# ---------------------------------------------------------------------------

def test_three_source_ttm_mints_add_subtotal_then_subtract() -> None:
    ledger = _ledger_with_facts()
    rows, warnings = ledger.add_derived_periods(symbol=SYMBOL, rows=[_ttm_row()])

    assert warnings == []
    assert rows == [{
        "metric": "revenue", "value": 1500.0, "fiscal_period": "20259M",
        "period_basis": "TTM", "calculation_id": "calc_ttm_revenue_20259M",
        "value_evidence_id": "calc_ttm_revenue_20259M",
        "input_ids": ["calc_ttm_revenue_subtotal_20259M", "fact_600519_SH_revenue_20249M"],
        "source_periods": ["20259M", "2024FY", "20249M"],
    }]
    # 1200 + 1000 = 2200, then 2200 − 700 = 1500 — the ledger re-derives both.
    assert ledger.get("calc_ttm_revenue_subtotal_20259M").operation == "add"
    assert ledger.get("calc_ttm_revenue_20259M").operation == "subtract"
    validation = ledger.validate(research_as_of=CUTOFF)
    assert validation.valid, validation.errors


def test_two_source_single_quarter_is_one_subtract() -> None:
    ledger = _ledger_with_facts()
    row = DerivedPeriod(
        "income", "2025Q2", "SINGLE_QUARTER", {"revenue": 350.0}, ("2025H1", "2025Q1")
    )
    rows, warnings = ledger.add_derived_periods(symbol=SYMBOL, rows=[row])

    assert warnings == []
    assert rows[0]["calculation_id"] == "calc_sq_revenue_2025Q2"
    assert ledger.get("calc_sq_revenue_2025Q2").value == 350.0  # 650 − 300
    assert ledger.validate(research_as_of=CUTOFF).valid


def test_a_single_source_row_reuses_the_disclosed_fact_and_mints_nothing() -> None:
    """An FY row is its own TTM; wrapping a fact in a calculation adds no proof."""
    ledger = _ledger_with_facts()
    row = DerivedPeriod("income", "2024FY", "TTM", {"revenue": 1000.0}, ("2024FY",))
    rows, warnings = ledger.add_derived_periods(symbol=SYMBOL, rows=[row])

    assert warnings == []
    assert rows[0]["calculation_id"] is None
    assert rows[0]["value_evidence_id"] == "fact_600519_SH_revenue_2024FY"


def test_missing_input_is_declared_and_the_value_is_not_emitted() -> None:
    """Fail-closed: no source fact, no derived row. Never a guessed number."""
    ledger = _ledger_with_facts()
    row = DerivedPeriod(
        "income", "2026Q1", "TTM", {"revenue": 9999.0}, ("2026Q1", "2025FY", "2025Q1")
    )
    rows, warnings = ledger.add_derived_periods(symbol=SYMBOL, rows=[row])

    assert rows == []
    assert warnings == ["derived_skipped:revenue:2026Q1"]


def test_conflicting_recomputation_is_reported_instead_of_overwriting() -> None:
    ledger = _ledger_with_facts()
    ledger.add_derived_periods(symbol=SYMBOL, rows=[_ttm_row()])
    conflicting = DerivedPeriod(
        "income", "20259M", "TTM", {"revenue": 1600.0}, ("20259M", "2024FY", "20249M")
    )
    rows, warnings = ledger.add_derived_periods(symbol=SYMBOL, rows=[conflicting])

    assert warnings == ["derived_conflict:calc_ttm_revenue_20259M"]
    assert ledger.get("calc_ttm_revenue_20259M").value == 1500.0
    assert rows[0]["value"] == 1600.0, "the caller must still see which row clashed"


def test_calc_records_do_not_impersonate_disclosed_metrics() -> None:
    """A derived value keeps its own metric name.

    ``required_metrics=("revenue",)`` asks for the disclosed revenue; a TTM row
    must not satisfy it by wearing the same name.
    """
    ledger = _ledger_with_facts()
    ledger.add_derived_periods(symbol=SYMBOL, rows=[_ttm_row()])

    derived_metrics = {record.metric for record in ledger.records() if record.kind == "calculation"}
    assert derived_metrics == {"revenue_ttm", "revenue_ttm_subtotal"}


def test_derived_ids_match_the_report_builder_scheme() -> None:
    """One quantity, one evidence ID.

    ``src/cn/report.py:100-112`` already mints ``calc_ttm_net_profit_{period}``
    and its subtotal for the same TTM quantity the report renders. If these two
    schemes diverge, the same number carries two IDs and a citation stops meaning
    one thing.
    """
    ledger = _ledger_with_facts()
    row = DerivedPeriod(
        "income", "20259M", "TTM", {"net_profit": 600.0}, ("20259M", "2024FY", "20249M")
    )
    rows, _ = ledger.add_derived_periods(symbol=SYMBOL, rows=[row])

    assert rows[0]["calculation_id"] == "calc_ttm_net_profit_20259M"
    assert "calc_ttm_net_profit_subtotal_20259M" in rows[0]["input_ids"]


# ---------------------------------------------------------------------------
# Tool: the model-facing contract
# ---------------------------------------------------------------------------

def _run(tmp_path: Path, **arguments):
    path = tmp_path / "600519.SH_derived_v1.json"
    path.write_text(json.dumps(_snapshot_payload(), ensure_ascii=False), encoding="utf-8")
    payload = asyncio.run(GetCnFinancialsTool(SnapshotProvider(path)).execute(
        ticker=SYMBOL, **arguments
    ))
    return json.loads(payload)


def test_include_derived_defaults_to_the_previous_payload(tmp_path) -> None:
    """The schema change is additive: an optional flag, no reordering, same IDs."""
    result = _run(tmp_path, research_as_of=CUTOFF)

    assert result["status"] == "ok"
    assert result["derived"] == {}
    assert [item for item in result["evidence_ids"] if item.startswith("calc_")] == []
    assert result["evidence_ids"][:2] == [
        "fact_600519_SH_revenue_2024Q1", "fact_600519_SH_net_profit_2024Q1"
    ]


def test_include_derived_returns_a_recomputable_ttm(tmp_path) -> None:
    result = _run(tmp_path, research_as_of=CUTOFF, include_derived=True)

    ttm = {row["metric"]: row for row in result["derived"]["ttm"]}
    assert ttm["revenue"]["value"] == 1500.0  # 1200 + 1000 − 700
    assert ttm["revenue"]["calculation_id"] == "calc_ttm_revenue_20259M"
    assert ttm["net_profit"]["value"] == 600.0  # 500 + 400 − 300
    assert result["validation"] is True, result["validation_errors"]
    assert result["validation_errors"] == []
    cited = set(result["evidence_ids"])
    assert {"calc_ttm_revenue_20259M", "calc_ttm_net_profit_20259M"} <= cited
    # Every calc ID that is citable has its disclosed inputs citable too.
    for row in result["derived"]["ttm"]:
        for input_id in row["input_ids"]:
            assert input_id in cited or input_id.startswith("calc_")


def test_only_the_latest_anchor_of_each_kind_is_returned(tmp_path) -> None:
    """Bounded payload: a snapshot holds ~250 statements, an answer needs one TTM."""
    result = _run(tmp_path, research_as_of=CUTOFF, include_derived=True)

    assert {row["fiscal_period"] for row in result["derived"]["ttm"]} == {"20259M"}
    # 2025 9M − 2025H1: the newest quarter the filings can actually difference.
    assert {row["fiscal_period"] for row in result["derived"]["single_quarter"]} == {"2025Q3"}
    quarter = next(row for row in result["derived"]["single_quarter"] if row["metric"] == "revenue")
    assert quarter["value"] == 550.0
    assert quarter["calculation_id"] == "calc_sq_revenue_2025Q3"


def test_derivation_never_reads_a_post_cutoff_statement(tmp_path) -> None:
    """The cutoff filter is the provider's; a TTM must not use unpublished filings."""
    payload = _snapshot_payload()
    for statement in payload["data"]["statements"]:
        if statement["fiscal_period"] == "20259M":
            statement["available_at"] = "2026-04-30T00:00:00+08:00"
    path = tmp_path / "late.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = json.loads(asyncio.run(GetCnFinancialsTool(SnapshotProvider(path)).execute(
        ticker=SYMBOL, research_as_of=CUTOFF, include_derived=True
    )))

    assert {row["fiscal_period"] for row in result["derived"]["ttm"]} == {"2025H1"}
    revenue = next(row for row in result["derived"]["ttm"] if row["metric"] == "revenue")
    assert revenue["value"] == 1050.0  # 650 + 1000 − 600, without the unpublished 9M


def test_balance_sheet_only_snapshot_declares_what_is_missing(tmp_path) -> None:
    payload = _snapshot_payload()
    for statement in payload["data"]["statements"]:
        statement["statement_type"] = "balance"
    path = tmp_path / "balance.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = json.loads(asyncio.run(GetCnFinancialsTool(SnapshotProvider(path)).execute(
        ticker=SYMBOL, research_as_of=CUTOFF, include_derived=True
    )))

    assert result["status"] == "ok"
    assert result["derived"] == {"ttm": [], "single_quarter": [], "growth": []}
    assert set(result["derivation_warnings"]) == {
        "derivation_missing:ttm", "derivation_missing:single_quarter", "growth_missing:yoy",
    }


def test_the_gate_recomputes_a_derived_row_it_was_shown(tmp_path) -> None:
    """The gate trusts no reported derived number; it rebuilds it from the filings.

    This is the half that turns a derived value into something a conclusion can
    rest on: before it, an answer citing ``calc_ttm_…`` left the Validator with
    nothing to read and was blocked as ``no_evidence``.
    """
    from src.cn.research import ResearchState
    from src.validation.research_gate import snapshot_evidence_records

    result = _run(tmp_path, research_as_of=CUTOFF, include_derived=True)
    state = _state_citing(result)
    records = snapshot_evidence_records(
        json.loads((tmp_path / "600519.SH_derived_v1.json").read_text(encoding="utf-8")),
        state=state,
    )

    by_id = {record["evidence_id"]: record for record in records}
    ttm = by_id["calc_ttm_revenue_20259M"]
    assert ttm["kind"] == "calculation" and ttm["operation"] == "subtract"
    assert ttm["value"] == 1500.0 and ttm["metric"] == "revenue_ttm"
    # The subtract's first input is the materialised addition, so every input of
    # every emitted record is itself present in the ledger.
    for record in by_id.values():
        if record["kind"] == "calculation":
            for input_id in record["input_ids"]:
                assert input_id in by_id, f"{record['evidence_id']} 引用了不在账本里的 {input_id}"


def test_a_derived_id_no_trusted_call_returned_produces_no_record(tmp_path) -> None:
    """Provenance is unchanged by derivation: registered is not enough."""
    from src.cn.research import ResearchState
    from src.validation.research_gate import snapshot_evidence_records

    result = _run(tmp_path, research_as_of=CUTOFF, include_derived=True)
    state = _state_citing(result, evidence_ids=[
        item for item in result["evidence_ids"] if not item.startswith("calc_")
    ])
    payload = json.loads((tmp_path / "600519.SH_derived_v1.json").read_text(encoding="utf-8"))

    records = snapshot_evidence_records(payload, state=state)
    assert [r for r in records if r["kind"] == "calculation"] == []
    assert records, "披露事实仍应重建出来，收紧派生记录不能把事实也弄丢"


def test_a_failed_call_exposes_no_derived_records_even_when_ids_are_registered(tmp_path) -> None:
    from src.cn.research import ResearchState
    from src.validation.research_gate import snapshot_evidence_records

    result = _run(tmp_path, research_as_of=CUTOFF, include_derived=True)
    state = _state_citing(result, result_status="error")
    payload = json.loads((tmp_path / "600519.SH_derived_v1.json").read_text(encoding="utf-8"))

    assert snapshot_evidence_records(payload, state=state) == []


def test_the_validator_accepts_a_run_built_on_a_derived_record(tmp_path) -> None:
    """End to end through the composition the Agent actually uses."""
    from src.cn.research import ResearchState
    from src.validation.research_gate import (
        ResearchGateRequirements, ResearchGateValidator, SnapshotEvidenceLedger,
        snapshot_evidence_records,
    )

    result = _run(tmp_path, research_as_of=CUTOFF, include_derived=True)
    state = _state_citing(result)
    payload = json.loads((tmp_path / "600519.SH_derived_v1.json").read_text(encoding="utf-8"))
    records = snapshot_evidence_records(payload, state=state)

    validation = ResearchGateValidator().validate(
        SnapshotEvidenceLedger(records), state=state, snapshot_payload=payload,
        research_as_of=CUTOFF,
        requirements=ResearchGateRequirements(
            requires_evidence=True,
            required_tools=("get_cn_financials",),
            required_metrics=("revenue", "revenue_ttm"),
        ),
    )
    assert validation.valid, validation.errors
    assert any(record["kind"] == "calculation" for record in records)


def _state_citing(result, *, evidence_ids=None, result_status: str = "ok"):
    from src.cn.research import ResearchState

    ids = list(evidence_ids if evidence_ids is not None else result["evidence_ids"])
    state = ResearchState.create(query="TTM 收入", symbol=SYMBOL, research_as_of=CUTOFF)
    state.register_evidence(ids)
    state.record_tool(
        tool_name="get_cn_financials",
        arguments={"ticker": SYMBOL, "research_as_of": CUTOFF, "include_derived": True},
        started_at=CUTOFF, result_status=result_status, provider="snapshot",
        evidence_ids=ids,
    )
    return state


def test_duplicate_coverage_returns_an_error_envelope(tmp_path) -> None:
    """A snapshot carrying two rows for one period is a data defect, not a crash.

    Found by this feature's tests: the ledger refused the duplicate before
    ``execute`` had any try/except around it, so the model would have seen a
    traceback instead of an envelope.
    """
    payload = _snapshot_payload()
    payload["data"]["statements"].append(dict(payload["data"]["statements"][-1]))
    path = tmp_path / "dupe.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = json.loads(asyncio.run(GetCnFinancialsTool(SnapshotProvider(path)).execute(
        ticker=SYMBOL, research_as_of=CUTOFF, include_derived=True
    )))

    assert result["status"] == "error"
    assert "Duplicate evidence ID" in result["error"]
    assert "20259M" in result["error"]


# ---------------------------------------------------------------------------
# Year-over-year: the same outlet for the most common prose division
# ---------------------------------------------------------------------------

def _income_statements():
    from src.cn.domain import FinancialStatement

    return [
        FinancialStatement(
            statement_type="income", fiscal_period=period,
            period_basis=f"{period}_CUMULATIVE",
            published_at="2025-10-31T00:00:00+08:00",
            available_at="2025-10-31T00:00:00+08:00",
            currency="CNY", unit="CNY",
            values={"revenue": revenue, "net_profit": profit},
        )
        for period, (revenue, profit) in INCOME.items()
    ]


def test_growth_row_compares_like_for_like() -> None:
    """The newest cumulative period against the same period last year — not against FY."""
    from src.cn.periods import latest_growth_rows

    rows, warnings = latest_growth_rows(_income_statements())

    assert warnings == []
    assert len(rows) == 1
    assert rows[0].fiscal_period == "20259M" and rows[0].period_basis == "YOY"
    assert rows[0].source_periods == ("20259M", "20249M")


def test_growth_chain_is_two_records_and_the_ledger_recomputes_it() -> None:
    """``subtract`` then ``divide``: the stored ratio is bit-identical to the derived one."""
    from src.cn.periods import latest_growth_rows

    ledger = _ledger_with_facts()
    rows, _ = latest_growth_rows(_income_statements())
    created, mint_warnings = ledger.add_growth_calculations(symbol=SYMBOL, rows=rows)

    assert mint_warnings == []
    by_metric = {row["metric"]: row for row in created}
    expected = (1200.0 - 700.0) / 700.0
    assert by_metric["revenue"]["growth"] == expected
    assert by_metric["revenue"]["growth_percent"] == round(expected * 100.0, 4)

    ratio = ledger.get("calc_yoy_revenue_20259M")
    assert ratio.operation == "divide" and ratio.unit == "ratio"
    assert ratio.metric == "revenue_yoy"
    assert ratio.input_ids == (
        "calc_delta_yoy_revenue_20259M", "fact_600519_SH_revenue_20249M",
    )
    assert ledger.validate(research_as_of=CUTOFF).valid


def test_growth_skips_a_zero_denominator_before_minting() -> None:
    from dataclasses import replace

    from src.cn.periods import latest_growth_rows

    statements = [
        replace(item, values=dict(item.values, revenue=0.0))
        if item.fiscal_period == "20249M" else item
        for item in _income_statements()
    ]
    rows, warnings = latest_growth_rows(statements)

    assert warnings == ["growth_zero_base:revenue:20259M"]
    assert "revenue" not in rows[0].values
    assert rows[0].values["net_profit"] == (500.0 - 300.0) / 300.0


def test_a_ratio_without_its_inputs_is_skipped() -> None:
    ledger = _ledger_with_facts()
    row = DerivedPeriod("income", "2026Q1", "YOY", {"revenue": 0.5}, ("2026Q1", "2025Q1"))

    created, warnings = ledger.add_growth_calculations(symbol=SYMBOL, rows=[row])

    assert created == []
    assert warnings == ["derived_skipped:revenue:2026Q1"]


def test_ttm_over_ttm_is_declared_unsupported_rather_than_guessed() -> None:
    """A ratio of two *calculations* needs different plumbing; this says so out loud.

    Minting it anyway would mean pointing ``divide`` at an operand ID this ledger
    never produced, and the recomputation would then validate against the wrong
    number — silently. See ``periods.latest_growth_rows`` for the reasoning.
    """
    ledger = _ledger_with_facts()
    row = DerivedPeriod("income", "20259M", "YOY_TTM", {"revenue": 0.5}, ("20259M", "20249M"))

    created, warnings = ledger.add_growth_calculations(symbol=SYMBOL, rows=[row])

    assert created == []
    assert warnings == ["growth_basis_unsupported:YOY_TTM"]


def test_include_derived_returns_a_citable_yoy(tmp_path) -> None:
    result = _run(tmp_path, research_as_of=CUTOFF, include_derived=True)

    growth = {row["metric"]: row for row in result["derived"]["growth"]}
    assert growth["revenue"]["growth"] == (1200.0 - 700.0) / 700.0
    assert growth["revenue"]["calculation_id"] == "calc_yoy_revenue_20259M"
    assert result["validation"] is True, result["validation_errors"]
    assert {"calc_yoy_revenue_20259M", "calc_delta_yoy_revenue_20259M"} <= set(result["evidence_ids"])


def test_the_gate_recomputes_the_ratio_it_was_shown(tmp_path) -> None:
    from src.validation.research_gate import snapshot_evidence_records

    result = _run(tmp_path, research_as_of=CUTOFF, include_derived=True)
    records = snapshot_evidence_records(
        json.loads((tmp_path / "600519.SH_derived_v1.json").read_text(encoding="utf-8")),
        state=_state_citing(result),
    )

    by_id = {record["evidence_id"]: record for record in records}
    ratio = by_id["calc_yoy_revenue_20259M"]
    assert ratio["value"] == (1200.0 - 700.0) / 700.0
    assert ratio["operation"] == "divide"
    for input_id in ratio["input_ids"]:
        assert input_id in by_id
