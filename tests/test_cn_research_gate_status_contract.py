"""Tool status vocabulary vs. the research gate (MASTER_PLAN §9.3).

Completeness statuses describe how much a tool produced, not whether its
conclusion may be output. The gate may not translate them into execution
failures, and it may not let an empty or negatively-validated result pass as
coverage.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.cn.ablation_agent import _MiniLedger
from src.cn.research import ResearchState
from src.validation.research_gate import (
    BLOCKING_NON_FAILURES,
    EMPTY_STATUSES,
    ResearchGateRequirements,
    ResearchGateValidator,
    USABLE_STATUSES,
)

FIXTURE = Path(__file__).parent / "fixtures" / "cn" / "600519.SH_illustrative_v1.json"
RESEARCH_AS_OF = "2025-04-01T00:00:00+08:00"
TOOL = "detect_cn_scope_signals"


def _state_with_trace(result_status: str) -> ResearchState:
    state = ResearchState.create(
        query="检测口径信号", symbol="600519.SH", research_as_of=RESEARCH_AS_OF,
    )
    state.record_tool(
        tool_name=TOOL, arguments={"document_id": "doc_1"},
        started_at=RESEARCH_AS_OF, result_status=result_status, provider="snapshot",
        evidence_ids=[],
    )
    return state


def _validate(state: ResearchState, **requirements: Any):
    return ResearchGateValidator().validate(
        _MiniLedger([]), state=state,
        snapshot_payload=json.loads(FIXTURE.read_text(encoding="utf-8")),
        research_as_of=RESEARCH_AS_OF,
        requirements=ResearchGateRequirements(**requirements),
    )


@pytest.mark.parametrize("result_status", sorted(USABLE_STATUSES | EMPTY_STATUSES | {"invalid"}))
def test_a_completed_call_is_never_reported_as_an_execution_failure(result_status: str) -> None:
    result = _validate(_state_with_trace(result_status))

    assert f"tool_error:{TOOL}" not in result.errors, (
        f"status={result_status!r} 是工具执行完成后的产出分级，不是调用失败；"
        "记成 tool_error 会阻断一条本来正常跑通的研究。"
    )


@pytest.mark.parametrize("result_status", sorted(USABLE_STATUSES - {"ok"}))
def test_partial_output_still_satisfies_coverage(result_status: str) -> None:
    result = _validate(_state_with_trace(result_status), required_tools=(TOOL,))

    assert f"required_tool_missing:{TOOL}" not in result.errors


@pytest.mark.parametrize("result_status", sorted(EMPTY_STATUSES))
def test_empty_output_does_not_satisfy_coverage(result_status: str) -> None:
    result = _validate(_state_with_trace(result_status), required_tools=(TOOL,))

    assert f"required_tool_missing:{TOOL}" in result.errors, (
        f"status={result_status!r} 表示工具跑完但零产出；"
        "若算作覆盖率，一条什么都没算出来的运行就能满足要求。"
    )


def test_a_tool_reporting_its_own_validation_failed_still_blocks() -> None:
    result = _validate(_state_with_trace("invalid"))

    assert not result.valid, "invalid 是实质性的负面判定，不能因为不是崩溃就放行。"
    assert f"tool_invalid:{TOOL}" in result.errors


def test_real_tool_failure_still_blocks() -> None:
    assert f"tool_error:{TOOL}" in _validate(_state_with_trace("error")).errors


def test_status_outside_the_vocabulary_fails_closed() -> None:
    assert f"tool_error:{TOOL}" in _validate(_state_with_trace("succeeded")).errors


def test_tool_statuses_that_can_reach_the_gate_are_all_classified() -> None:
    """A status nobody classified silently becomes a tool failure.

    ``ingest_cn_document`` passes the document layer's own vocabulary straight
    through (cn_tools.py:621), so a new ``DOC_STATUS_*`` value would otherwise
    block every run that touched it.
    """
    from src.cn.documents.models import (
        DOC_STATUS_DEGRADED,
        DOC_STATUS_ERROR,
        DOC_STATUS_OK,
        DOC_STATUS_PARTIAL,
    )

    classified = USABLE_STATUSES | EMPTY_STATUSES | BLOCKING_NON_FAILURES | {"error"}
    document_vocabulary = {
        DOC_STATUS_OK, DOC_STATUS_PARTIAL, DOC_STATUS_DEGRADED, DOC_STATUS_ERROR,
    }

    unclassified = sorted(document_vocabulary - classified)
    assert not unclassified, f"文档层状态未被闸门分类，会被当成调用失败: {unclassified}"


def _financials_replay(result_status: str):
    """A real ``get_cn_financials`` call, replayed under a chosen status."""
    import asyncio

    from src.agents.tools.cn_tools import GetCnFinancialsTool
    from src.cn.providers.snapshot import SnapshotProvider

    provider = SnapshotProvider(FIXTURE)
    payload = json.loads(asyncio.run(
        GetCnFinancialsTool(provider).execute(
            ticker="600519.SH", research_as_of=RESEARCH_AS_OF
        )
    ))
    state = ResearchState.create(
        query="读取财务报表", symbol="600519.SH", research_as_of=RESEARCH_AS_OF,
    )
    state.register_evidence(payload["evidence_ids"])
    state.record_tool(
        tool_name="get_cn_financials",
        arguments={"ticker": "600519.SH", "research_as_of": RESEARCH_AS_OF},
        started_at=RESEARCH_AS_OF, result_status=result_status, provider="snapshot",
        evidence_ids=payload["evidence_ids"],
    )
    return state, payload["evidence_ids"]


def test_evidence_reconstruction_trusts_ok_only_and_loses_nothing_today() -> None:
    """``snapshot_evidence_records`` requires ``result_status == "ok"`` (research_gate.py:241).

    Measured, not assumed: the three tools it reconstructs (``get_cn_prices`` /
    ``get_cn_financials`` / ``generate_cn_research_report``) emit ``tool_ok`` or
    ``tool_error`` and nothing else (cn_tools.py:159-262), so the filter drops no
    real evidence today.  The test exists to make the coupling declared rather than
    tacit — if one of those tools starts grading completeness, its evidence stops
    reaching the Validator, and this is where that shows up.  Withholding is the
    correct direction for a provenance adapter: it never invents records.

    The two states differ in exactly one field, ``result_status``; the same IDs are
    registered in both, so the delta below can only come from the status filter.
    Note which line is load-bearing: widening the ``trusted_ids`` comprehension at
    research_gate.py:226-231 on its own changes nothing observable (measured),
    because the loop guard at :241 is what withholds the records.
    """
    from src.validation.research_gate import snapshot_evidence_records

    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    ok_state, ok_ids = _financials_replay("ok")
    partial_state, partial_ids = _financials_replay("partial")

    assert partial_ids == ok_ids and set(partial_state.facts) >= set(ok_ids)
    trusted = snapshot_evidence_records(payload, state=ok_state)
    withheld = snapshot_evidence_records(payload, state=partial_state)

    assert len(trusted) > 0, "夹具或重建逻辑变了：这条对照的前提（ok 能重建出证据）不再成立"
    assert "revenue" in {record["metric"] for record in trusted}
    assert withheld == []
