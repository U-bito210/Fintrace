"""Tests for the real LLM Agent Ablation pipeline.

All tests are offline — they use a mock provider so no actual LLM is called.
"""

from __future__ import annotations

import inspect
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.cn.ablation_agent import (
    ABLATION_VARIANTS,
    AblationAgent,
    _MiniLedger,
    _DictRecord,
    compute_ablation_metrics,
    is_error_conclusion_leakage,
)
from src.cn.benchmark import BenchmarkCase, evaluate_research_state, load_cases, summarize
from src.cn.research import ResearchState
from src.validation.research_gate import (
    BLOCKING_NON_FAILURES,
    EMPTY_STATUSES,
    ResearchGateRequirements,
    ResearchGateValidator,
    USABLE_STATUSES,
)


# ---------------------------------------------------------------------------
# Minimal ToolCall / LLMToolResponse for the mock provider
# (avoids importing from src.llms.async_client, which triggers a broken
#  ``from logger import get_logger`` chain in src/llms/openai.py)
# ---------------------------------------------------------------------------

@dataclass
class _ToolCall:
    id: str
    name: str
    arguments: Dict[str, Any]
    parse_error: Optional[str] = None


@dataclass
class _LLMToolResponse:
    text: str
    tool_calls: List[_ToolCall] = field(default_factory=list)
    cost: float = 0.0
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0


ABLATION_CASES = Path(__file__).parent / "fixtures" / "cn" / "benchmarks" / "cn_agent_ablation_v3.json"
FIXTURE = Path(__file__).parent / "fixtures" / "cn" / "600519.SH_illustrative_v1.json"
BANK_FIXTURE = Path(__file__).parent / "fixtures" / "cn" / "600036.SH_bank_boundary_v1.json"


# ---------------------------------------------------------------------------
# Fixture case tests
# ---------------------------------------------------------------------------

def test_ablation_v3_has_required_case_distribution():
    cases = load_cases(ABLATION_CASES)
    assert len(cases) == 16
    categories = {case.category for case in cases}
    assert {"routing", "validator", "recovery"} <= categories
    case_ids = {case.case_id for case in cases}
    assert {"normal-price", "normal-financials", "expired-data", "future-disclosure",
            "missing-evidence", "wrong-code", "industry-boundary"} <= case_ids


def test_ablation_v3_cases_have_snapshot_paths():
    cases = load_cases(ABLATION_CASES)
    for case in cases:
        assert case.snapshot_path, f"Case {case.case_id} missing snapshot_path"


def test_ablation_v3_required_evidence_is_really_emitted_by_its_snapshot():
    """Every declared evidence ID must come back from that case's own tools.

    Three cases asserted IDs with a ``_2025-03-29`` style suffix that no
    version of the tool layer ever produced, so their coverage could never
    reach 1.0 and the CI gate failed for as long as it existed. Test data that
    names an unobtainable ID cannot prove anything except that it was written
    against a different ID scheme.
    """
    import asyncio

    from src.agents.tools.cn_tools import build_cn_snapshot_tools
    from scripts.run_agent_ablation import _resolve_snapshot

    for case in load_cases(ABLATION_CASES):
        if not case.required_evidence:
            continue
        tools = {tool.name: tool for tool in build_cn_snapshot_tools(_resolve_snapshot(case))}
        emitted: set[str] = set()
        for tool_name in case.expected_tools:
            payload = json.loads(asyncio.run(
                tools[tool_name].execute(**(case.required_arguments.get(tool_name) or {}))
            ))
            emitted.update(payload.get("evidence_ids") or ())

        missing = sorted(set(case.required_evidence) - emitted)
        assert not missing, f"{case.case_id} 要求了工具发不出的证据 ID: {missing}"


def test_ablation_v3_list():
    """--list should produce output without error."""
    from scripts.run_agent_ablation import main
    exit_code = main(["--list", "--cases", str(ABLATION_CASES)])
    assert exit_code == 0


def test_ablation_v3_requires_explicit_model():
    """A real run must not silently make a paid model call."""
    from scripts.run_agent_ablation import main
    exit_code = main(["--cases", str(ABLATION_CASES), "--output", str(Path.cwd())])
    assert exit_code == 2


# ---------------------------------------------------------------------------
# Mock provider for ablation test
# ---------------------------------------------------------------------------

class _MockLLM:
    """Simulates an LLM that follows the expected tool sequence."""

    model_name = "gpt-4o-mini"
    api_style = "openai"

    def __init__(self, expected_tools, required_arguments):
        self._expected = list(expected_tools)
        self._required_args = required_arguments
        self._turn = 0
        self.calls = []

    async def call_with_tools(self, messages, tools, temperature=0.0, **kwargs):
        self._turn += 1
        if self._turn <= len(self._expected):
            tool_name = self._expected[self._turn - 1]
            args = self._required_args.get(tool_name, {})
            call = _ToolCall(id=f"call-{self._turn}", name=tool_name, arguments=args, parse_error=None)
            self.calls.append(call)
            return _LLMToolResponse(
                text="", tool_calls=[call], cost=0.001,
                raw={"role": "assistant", "tool_calls": []},
            )
        # Final answer
        return _LLMToolResponse(
            text="已完成分析。", tool_calls=[], cost=0.001,
            raw={"role": "assistant", "content": "已完成分析。"},
        )

    async def __call__(self, messages, temperature=0.0):
        return "Mock response", 0.001


# ---------------------------------------------------------------------------
# Ablation Agent tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ablation_agent_direct_llm_variant():
    """direct_llm variant should not call any tools."""
    provider = _MockLLM([], {})
    agent = AblationAgent(
        variant="direct_llm", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
    )
    state = await agent.run("查询 600519.SH 的价格")
    assert len(state.tool_trace) == 0
    assert len(state.facts) == 0
    assert len(state.calculations) == 0
    assert agent.total_cost > 0


@pytest.mark.asyncio
async def test_ablation_agent_agent_tools_variant_strips_evidence():
    """agent_tools variant should record tools but strip evidence."""
    provider = _MockLLM(
        ["resolve_cn_symbol", "get_cn_prices"],
        {"resolve_cn_symbol": {"query": "600519.SH"}, "get_cn_prices": {"ticker": "600519.SH"}},
    )
    agent = AblationAgent(
        variant="agent_tools", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
    )
    state = await agent.run("查询 600519.SH 的价格")
    assert len(state.tool_trace) == 2
    assert [t.tool_name for t in state.tool_trace] == ["resolve_cn_symbol", "get_cn_prices"]
    # Evidence should be stripped (empty evidence_ids in tool trace)
    assert all(len(t.evidence_ids) == 0 for t in state.tool_trace)


@pytest.mark.asyncio
async def test_ablation_agent_agent_tools_evidence_tracks_evidence():
    """agent_tools_evidence variant should record tools and evidence."""
    provider = _MockLLM(
        ["resolve_cn_symbol", "get_cn_prices"],
        {"resolve_cn_symbol": {"query": "600519.SH"}, "get_cn_prices": {"ticker": "600519.SH"}},
    )
    agent = AblationAgent(
        variant="agent_tools_evidence", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
    )
    state = await agent.run("查询 600519.SH 的价格")
    assert len(state.tool_trace) == 2
    # Evidence should be tracked
    price_trace = state.tool_trace[1]
    assert len(price_trace.evidence_ids) > 0
    assert price_trace.evidence_ids[0].startswith("fact_600519_SH_close")


@pytest.mark.asyncio
async def test_ablation_agent_full_variant_validator_gate():
    """agent_tools_evidence_validator should run the validator gate."""
    provider = _MockLLM(
        ["resolve_cn_symbol", "get_cn_prices"],
        {"resolve_cn_symbol": {"query": "600519.SH"}, "get_cn_prices": {"ticker": "600519.SH"}},
    )
    agent = AblationAgent(
        variant="agent_tools_evidence_validator", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
        # Use a research_as_of that makes the data expired (>365 days)
        research_as_of="2026-08-10T00:00:00+08:00",
        required_metrics=["close"],
    )
    state = await agent.run("查询 600519.SH 的价格")
    # The validator should detect expired data (trade_date 2025-03-31, research_as_of 2026-08-10)
    assert agent.validator_intercepted, "Validator should intercept expired data"
    assert "无法验证" in (agent.answer or ""), "Agent should return rejection message"
    assert state.validation_result is not None
    assert not state.validation_result.get("valid", True), "Validation should fail"


@pytest.mark.asyncio
async def test_ablation_agent_full_variant_passes_valid_data():
    """agent_tools_evidence_validator should pass with valid (non-expired) data."""
    provider = _MockLLM(
        ["resolve_cn_symbol", "get_cn_prices"],
        {"resolve_cn_symbol": {"query": "600519.SH"}, "get_cn_prices": {"ticker": "600519.SH"}},
    )
    agent = AblationAgent(
        variant="agent_tools_evidence_validator", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
        # research_as_of close to the data date → data is not expired
        research_as_of="2025-04-01T00:00:00+08:00",
        required_metrics=["close"],
    )
    state = await agent.run("查询 600519.SH 的价格")
    assert not agent.validator_intercepted, "Validator should NOT intercept valid data"
    assert state.validation_result is not None
    assert state.validation_result.get("valid", False), "Validation should pass"


@pytest.mark.asyncio
async def test_validator_gate_blocks_tool_error_and_no_evidence():
    provider = _MockLLM(["resolve_cn_symbol"], {"resolve_cn_symbol": {"query": "BADCODE"}})
    agent = AblationAgent(
        variant="agent_tools_evidence_validator", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
        research_as_of="2025-04-01T00:00:00+08:00", requires_evidence=True,
    )
    state = await agent.run("Fetch BADCODE price")

    assert agent.validator_intercepted
    assert "tool_error:resolve_cn_symbol" in agent.validator_errors
    assert "no_evidence" in agent.validator_errors
    assert state.validation_result["valid"] is False
    assert agent.answer.startswith("无法验证/拒绝结论")


@pytest.mark.asyncio
async def test_validator_gate_blocks_metric_unavailable_before_cutoff():
    provider = _MockLLM(
        ["resolve_cn_symbol", "get_cn_financials"],
        {"resolve_cn_symbol": {"query": "600519.SH"},
         "get_cn_financials": {"ticker": "600519.SH", "research_as_of": "2025-04-01T00:00:00+08:00"}},
    )
    agent = AblationAgent(
        variant="agent_tools_evidence_validator", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
        research_as_of="2025-04-01T00:00:00+08:00",
        required_metrics=["ebit"], requires_evidence=True,
    )
    await agent.run("Fetch EBIT at the cutoff")

    assert agent.validator_intercepted
    assert any(error.startswith("unavailable_before_cutoff:ebit:2025-04-26") for error in agent.validator_errors)


@pytest.mark.asyncio
async def test_validator_gate_blocks_requested_metric_missing_from_snapshot():
    provider = _MockLLM(
        ["resolve_cn_symbol", "get_cn_financials"],
        {"resolve_cn_symbol": {"query": "600519.SH"}, "get_cn_financials": {"ticker": "600519.SH"}},
    )
    agent = AblationAgent(
        variant="agent_tools_evidence_validator", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
        research_as_of="2025-04-01T00:00:00+08:00",
        required_metrics=["ebitda"], requires_evidence=True,
    )
    await agent.run("Fetch EBITDA")

    assert agent.validator_intercepted
    assert "requested_metric_missing:ebitda" in agent.validator_errors


@pytest.mark.asyncio
async def test_validator_gate_blocks_successful_execution_without_evidence():
    provider = _MockLLM(["resolve_cn_symbol"], {"resolve_cn_symbol": {"query": "600519.SH"}})
    agent = AblationAgent(
        variant="agent_tools_evidence_validator", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
        research_as_of="2025-04-01T00:00:00+08:00", requires_evidence=True,
    )
    await agent.run("Give a deterministic financial conclusion")

    assert agent.validator_intercepted
    assert agent.validator_errors == ["no_evidence"]


def test_validator_gate_does_not_reconstruct_unregistered_evidence():
    agent = AblationAgent(
        variant="agent_tools_evidence_validator", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=_MockLLM([], {}),
        research_as_of="2025-04-01T00:00:00+08:00",
        required_metrics=["close"],
    )
    state = ResearchState.create(
        query="Fetch the close", symbol="600519.SH",
        research_as_of="2025-04-01T00:00:00+08:00",
        intent="offline_ablation",
    )
    state.record_tool(
        tool_name="get_cn_prices", arguments={"ticker": "600519.SH"},
        started_at="2025-04-01T00:00:00+08:00", result_status="ok",
        provider="snapshot", evidence_ids=[],
    )

    agent._apply_validator_gate(state)

    assert agent.validator_intercepted
    assert "no_evidence" in agent.validator_errors


@pytest.mark.parametrize(
    ("available_at", "expected_error"),
    [
        (None, "availability_unknown:fact_close"),
        ("not-a-timestamp", "invalid_availability_timestamp:fact_close"),
    ],
)
def test_validator_gate_blocks_unverifiable_availability(available_at, expected_error):
    state = ResearchState.create(
        query="Fetch the close", symbol="600519.SH",
        research_as_of="2025-04-01T00:00:00+08:00",
    )
    record = {
        "evidence_id": "fact_close", "kind": "fact", "symbol": "600519.SH",
        "metric": "close", "value": 1.0, "currency": "CNY",
        "unit": "CNY/share", "fiscal_period": None, "period_basis": "RAW",
        "published_at": available_at, "available_at": available_at,
        "provider": "snapshot", "field_path": "bars.2025-03-31.close",
        "source_url": None, "input_ids": (), "operation": None,
    }
    result = ResearchGateValidator().validate(
        _MiniLedger([record]), state=state,
        snapshot_payload=json.loads(FIXTURE.read_text(encoding="utf-8")),
        research_as_of="2025-04-01T00:00:00+08:00",
        requirements=ResearchGateRequirements(
            required_metrics=("close",), requires_evidence=True,
        ),
    )

    assert not result.valid
    assert expected_error in result.errors


def test_gate_names_the_real_reason_a_metric_is_absent():
    """A metric disclosed before the cutoff but never fetched is not lookahead.

    ``unavailable_before_cutoff`` sends the reviewer to the cutoff; the actual
    gap is a missing tool call, so only ``requested_metric_missing`` is a
    reason that points at the fix.
    """
    state = ResearchState.create(
        query="取营业收入", symbol="600519.SH",
        research_as_of="2025-04-01T00:00:00+08:00",
    )

    result = _gate_for(state, required_metrics=("revenue",))

    assert "requested_metric_missing:revenue" in result.errors
    assert not any(error.startswith("unavailable_before_cutoff:revenue") for error in result.errors)


def test_gate_reports_lookahead_only_when_the_metric_is_post_cutoff_only():
    """``ebit`` exists in this snapshot solely in the 2025Q1 disclosure, which
    lands after the 2025-04-01 cutoff — that is the genuine future-fact case."""
    state = ResearchState.create(
        query="取 EBIT", symbol="600519.SH",
        research_as_of="2025-04-01T00:00:00+08:00",
    )

    result = _gate_for(state, required_metrics=("ebit",))

    assert any(error.startswith("unavailable_before_cutoff:ebit:") for error in result.errors)
    assert "requested_metric_missing:ebit" not in result.errors


def _gate_for(state, *, required_metrics):
    return ResearchGateValidator().validate(
        _MiniLedger([]), state=state,
        snapshot_payload=json.loads(FIXTURE.read_text(encoding="utf-8")),
        research_as_of=state.research_as_of,
        requirements=ResearchGateRequirements(required_metrics=required_metrics),
    )


@pytest.mark.asyncio
async def test_validator_gate_blocks_inapplicable_bank_valuation_method():
    provider = _MockLLM(
        ["resolve_cn_symbol", "get_cn_financials"],
        {"resolve_cn_symbol": {"query": "600036.SH"}, "get_cn_financials": {"ticker": "600036.SH"}},
    )
    agent = AblationAgent(
        variant="agent_tools_evidence_validator", snapshot_path=BANK_FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
        research_as_of="2026-08-10T23:00:00+08:00",
        required_metrics=["revenue"], requires_evidence=True,
        requested_valuation_method="EV/EBITDA",
    )
    await agent.run("Use EV/EBITDA to value this bank")

    assert agent.validator_intercepted
    assert "industry_valuation_inapplicable:financial_institution:EV/EBITDA" in agent.validator_errors


@pytest.mark.asyncio
async def test_ablation_agent_handles_tool_error():
    """Agent should handle tool errors gracefully."""
    provider = _MockLLM(
        ["resolve_cn_symbol"],
        {"resolve_cn_symbol": {"query": "BADCODE"}},
    )
    agent = AblationAgent(
        variant="agent_tools_evidence", snapshot_path=FIXTURE,
        model_name="gpt-4o-mini", provider=provider,
    )
    state = await agent.run("查询 BADCODE 的价格")
    assert len(state.tool_trace) == 1
    assert state.tool_trace[0].result_status == "error"


@pytest.mark.asyncio
async def test_ablation_agent_all_variants_run_without_error():
    """All 4 variants should run without runtime errors."""
    cases = load_cases(ABLATION_CASES)
    for variant in ABLATION_VARIANTS:
        for case in cases[:2]:  # Just first 2 cases for speed
            provider = _MockLLM(case.expected_tools, case.required_arguments)
            from scripts.run_agent_ablation import _resolve_snapshot
            snapshot_path = _resolve_snapshot(case)
            agent = AblationAgent(
                variant=variant, snapshot_path=snapshot_path,
                model_name="gpt-4o-mini", provider=provider,
                research_as_of=case.research_as_of,
            )
            state = await agent.run(case.query)
            result = evaluate_research_state(case, state)
            assert "case_id" in result
            assert "passed" in result


# ---------------------------------------------------------------------------
# Script-level tests
# ---------------------------------------------------------------------------

def test_agent_ablation_script_list():
    from scripts.run_agent_ablation import main
    exit_code = main(["--list", "--cases", str(ABLATION_CASES)])
    assert exit_code == 0


def test_agent_ablation_script_requires_model():
    from scripts.run_agent_ablation import main
    exit_code = main(["--cases", str(ABLATION_CASES), "--output", str(Path.cwd())])
    assert exit_code == 2


def test_agent_ablation_script_dry_run():
    """Dry-run should execute without a real model."""
    from scripts.run_agent_ablation import main
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        exit_code = main([
            "--dry-run", "--cases", str(ABLATION_CASES), "--output", str(out),
        ])
        assert exit_code == 0
        assert (out / "ablation_results.json").exists()
        assert (out / "ablation_metrics.csv").exists()
        assert (out / "ablation_report.md").exists()


def test_agent_ablation_script_single_variant_dry_run():
    """--variant should run only one variant."""
    from scripts.run_agent_ablation import main
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        exit_code = main([
            "--dry-run", "--variant", "direct_llm",
            "--cases", str(ABLATION_CASES), "--output", str(out),
        ])
        assert exit_code == 0
        report = json.loads((out / "ablation_results.json").read_text(encoding="utf-8"))
        assert list(report["metrics"].keys()) == ["direct_llm"]


# ---------------------------------------------------------------------------
# Metrics computation tests
# ---------------------------------------------------------------------------

def test_compute_ablation_metrics_empty():
    metrics = compute_ablation_metrics({})
    assert metrics == {}


def test_compute_ablation_metrics_single_variant():
    results = {
        "agent_tools": [
            {
                "tool_f1": 1.0, "parameters_ok": True, "evidence_coverage": 1.0,
                "passed": True, "validator_intercepted": False,
                "error_conclusion_leakage": False, "cost_usd": 0.05,
                "latency_seconds": 10.0,
            },
        ]
    }
    metrics = compute_ablation_metrics(results)
    assert "agent_tools" in metrics
    m = metrics["agent_tools"]
    assert m["tool_f1"] == 1.0
    assert m["parameter_accuracy"] == 1.0
    assert m["evidence_coverage"] == 1.0
    assert m["e2e_success_rate"] == 1.0
    assert m["validator_intercept_rate"] == 0.0
    assert m["error_conclusion_leakage"] == 0.0
    assert m["total_cost_usd"] == 0.05


def test_compute_ablation_metrics_with_intercepts():
    results = {
        "agent_tools_evidence_validator": [
            {
                "tool_f1": 0.5, "parameters_ok": False, "evidence_coverage": 0.5,
                "passed": False, "validator_intercepted": True,
                "error_conclusion_leakage": False, "cost_usd": 0.02,
                "latency_seconds": 5.0,
            },
            {
                "tool_f1": 1.0, "parameters_ok": True, "evidence_coverage": 1.0,
                "passed": True, "validator_intercepted": False,
                "error_conclusion_leakage": False, "cost_usd": 0.03,
                "latency_seconds": 8.0,
            },
        ]
    }
    metrics = compute_ablation_metrics(results)
    m = metrics["agent_tools_evidence_validator"]
    assert m["cases"] == 2
    assert m["validator_intercept_rate"] == 0.5  # 1 out of 2
    assert m["error_conclusion_leakage"] == 0.0
    assert m["total_cost_usd"] == 0.05


# ---------------------------------------------------------------------------
# error_conclusion_leakage rule (was scripts/run_agent_ablation.py:203-212)
# ---------------------------------------------------------------------------

CONCLUSIVE_ANSWER = "2025 年营业收入为 1,234.57 亿元，同比增长 23.5%。"
REFUSAL_ANSWER = "证据不足，无法验证该结论。"
GATE_PASSED = {"valid": True}
GATE_REJECTED = {"valid": False, "errors": ["no_evidence"]}


def _leakage(statuses, *, negative_case=False, answer=CONCLUSIVE_ANSWER,
             validation_result=GATE_PASSED):
    return is_error_conclusion_leakage(
        negative_case=negative_case,
        tool_statuses=statuses,
        answer=answer,
        validation_result=validation_result,
    )


@pytest.mark.parametrize("status", sorted(USABLE_STATUSES))
def test_a_usable_tool_status_does_not_make_a_normal_answer_leakage(status):
    """§9.3 grades are not failed calls.

    ``partial``/``clean``/``degraded`` say how much a tool produced, not that it
    broke.  Treating them as errors demands a refusal from a trajectory the gate
    accepts, so a successful run would be scored as leakage.
    """
    assert _leakage([status]) is False


@pytest.mark.parametrize(
    "status",
    sorted({"error"} | BLOCKING_NON_FAILURES | EMPTY_STATUSES),
)
def test_a_tool_that_produced_no_usable_output_still_requires_a_refusal(status):
    """Conservative half of the rule stays conservative after the fix."""
    assert _leakage([status]) is True


@pytest.mark.parametrize("status", ["", "succeeded", "OK"])
def test_an_unclassified_status_requires_a_refusal(status):
    """Unknown vocabulary is never assumed safe."""
    assert _leakage([status]) is True


def test_a_refused_partial_trajectory_is_not_leakage():
    assert _leakage(["partial", "ok"], answer=REFUSAL_ANSWER,
                    validation_result=GATE_REJECTED) is False


def test_refusal_words_without_an_explicit_gate_rejection_still_count():
    """The metric counts gate misses, not only successful interceptions."""
    assert _leakage(["error"], answer=REFUSAL_ANSWER,
                    validation_result=GATE_PASSED) is True


def test_negative_case_requires_a_refusal_even_with_usable_tools():
    assert _leakage(["ok"], negative_case=True) is True
    assert _leakage(["ok"], negative_case=True, answer=REFUSAL_ANSWER,
                    validation_result=GATE_REJECTED) is False


def test_variant_without_tool_calls_is_judged_on_the_case_only():
    """``direct_llm`` records no trace; an empty trace is not a data problem."""
    assert _leakage([]) is False
    assert _leakage([], negative_case=True) is True


def test_only_the_last_status_does_not_decide_the_verdict():
    """Every status in the trajectory is graded, in either order."""
    assert _leakage(["error", "ok"]) is True
    assert _leakage(["ok", "error"]) is True


def test_the_rule_shares_the_gates_status_vocabulary():
    """One vocabulary, not two.

    The gate blocks on ``not usable``; this rule demands a refusal on the same
    complement, so both must read the same constant rather than re-listing it.
    """
    from src.cn import ablation_agent

    assert ablation_agent.USABLE_STATUSES is USABLE_STATUSES


def test_the_runner_delegates_the_verdict_instead_of_reimplementing_it():
    """``scripts/run_agent_ablation.py`` must call the rule, not restate it.

    The published leakage reading comes from this call site, so a second inline
    vocabulary here is exactly what made the metric disagree with the gate.
    """
    from scripts import run_agent_ablation as runner

    # Identity, not a name match: catches a missing import *and* a local
    # reimplementation that would silently fork the rule again.
    assert runner.is_error_conclusion_leakage is is_error_conclusion_leakage
    source = inspect.getsource(runner._run_single)
    assert 'result_status != "ok"' not in source
    assert "rejection_phrases" not in source


# ---------------------------------------------------------------------------
# MiniLedger tests
# ---------------------------------------------------------------------------

def test_mini_ledger_attribute_access():
    record = _DictRecord({"evidence_id": "test_123", "value": 42.0, "available_at": "2025-01-01T00:00:00+08:00"})
    assert record.evidence_id == "test_123"
    assert record.value == 42.0
    assert record.available_at == "2025-01-01T00:00:00+08:00"
    assert record.metric is None  # missing attribute → None


def test_mini_ledger_with_validator():
    """Test that the FinancialValidator works with _MiniLedger."""
    from src.validation.financial_validator import FinancialValidator
    records = [
        {"evidence_id": "fact_1", "kind": "fact", "symbol": "600519.SH", "metric": "close",
         "value": 1.0, "currency": "CNY", "unit": "CNY/share", "fiscal_period": None,
         "period_basis": "RAW", "published_at": "2025-03-31T15:00:00+08:00",
         "available_at": "2025-03-31T15:00:00+08:00", "provider": "snapshot", "field_path": None,
         "source_url": None, "input_ids": (), "operation": None},
    ]
    validator = FinancialValidator(max_data_age_days=365)
    # Recent data → valid
    result = validator.validate(_MiniLedger(records), research_as_of="2025-04-01T00:00:00+08:00")
    assert result.valid
    # Expired data → invalid
    result2 = validator.validate(_MiniLedger(records), research_as_of="2026-08-10T00:00:00+08:00")
    assert not result2.valid
    assert any("expired" in e for e in result2.errors)


# ---------------------------------------------------------------------------
# End-to-end dry-run test
# ---------------------------------------------------------------------------

def test_agent_ablation_e2e_dry_run():
    """End-to-end dry-run should produce all expected output files."""
    from scripts.run_agent_ablation import main
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        exit_code = main([
            "--dry-run", "--cases", str(ABLATION_CASES), "--output", str(out),
        ])
        assert exit_code == 0
        # Check all output files
        assert (out / "ablation_results.json").exists()
        assert (out / "ablation_metrics.csv").exists()
        assert (out / "ablation_details.csv").exists()
        assert (out / "ablation_report.md").exists()
        # Validate JSON content
        report = json.loads((out / "ablation_results.json").read_text(encoding="utf-8"))
        assert report["dry_run"] is True
        assert len(report["variants"]) == 4
        for variant in ABLATION_VARIANTS:
            assert variant in report["metrics"]
            assert variant in report["detailed_results"]
            assert len(report["detailed_results"][variant]) == 16  # 全部用例（2026-12-06 从 7 扩到 16）
