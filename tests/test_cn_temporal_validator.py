"""CARD-30 §16 时间重验证校验器的失败分支。

这一层挡的是"时点纪律被悄悄破坏"：报告自称增量与全量一致、状态差分的节点不在受影响子图里、
旧值被物理覆盖、三态变化被压成一种、缺图外域却给 None。每条规则都必须能真的响。
"""

from __future__ import annotations

import pytest

from src.cn.temporal import TemporalError
from src.validation import validate_temporal, validate_temporal_corpus
from tests.test_cn_temporal import _lineage_for, _supersession_graph, _valid_report


def _messages(outcome) -> str:
    return " | ".join(outcome.errors) + " || " + " | ".join(outcome.warnings)


def test_clean_report_passes():
    outcome = validate_temporal(_valid_report())
    assert outcome.valid is True, outcome.errors


def test_state_diff_shape_rules():
    missing_id = _valid_report(state_diff=({"node_type": "claim", "after": "stale"},))
    assert "state_diff_entry_without_node_id" in validate_temporal(missing_id).errors

    no_op = _valid_report(
        state_diff=(
            {"node_id": "C01", "node_type": "claim", "before": "supported", "after": "supported", "reason": "x"},
        )
    )
    assert any(item.startswith("state_diff_no_op") for item in validate_temporal(no_op).errors)

    unknown_after = _valid_report(
        state_diff=({"node_id": "C01", "node_type": "claim", "before": "supported", "after": "vibes", "reason": "x"},)
    )
    assert any(item.startswith("state_diff_unknown_after") for item in validate_temporal(unknown_after).errors)

    unknown_before = _valid_report(
        state_diff=({"node_id": "C01", "node_type": "claim", "before": "vibes", "after": "stale", "reason": "x"},)
    )
    assert any(item.startswith("state_diff_unknown_before") for item in validate_temporal(unknown_before).errors)


def test_fallback_bookkeeping_rules():
    wrong_count = _valid_report(
        full_vs_incremental={"nodes_recomputed": 2, "full_nodes": 5, "results_identical": False, "fell_back": True},
        status="partial",
        fallback="full_recomputation",
        warnings=("incremental_full_mismatch: x",),
    )
    assert any(item.startswith("fallback_nodes_recomputed_wrong") for item in validate_temporal(wrong_count).errors)

    zero_full = _valid_report(
        full_vs_incremental={"nodes_recomputed": 0, "full_nodes": 0, "results_identical": True, "fell_back": False},
    )
    assert any(item.startswith("full_nodes_is_zero") for item in validate_temporal(zero_full).errors)


def test_event_effects_must_cover_all_three_kinds(monkeypatch):
    import src.validation.temporal_validator as mod

    monkeypatch.setattr(mod, "EVENT_EFFECTS", {})
    outcome = mod.validate_temporal(_valid_report())
    assert any(item.startswith("event_effects_incomplete") for item in outcome.errors)


def test_truncated_subgraph_keeps_status_ok_as_a_warning():
    truncated = _valid_report(warnings=("affected_subgraph_truncated:max_depth=2",))
    outcome = validate_temporal(truncated)
    assert any(item.startswith("subgraph_truncated_but_status_ok") for item in outcome.warnings)


def test_lineage_snippets_and_non_dict_entries():
    graph = _supersession_graph()
    lineage = _lineage_for(["E-OLD", "E-NEW"], superseded=["E-OLD"], superseded_by="E-NEW")

    # 报告里的血缘片段不是 dict：跳过它，但 _superseded_old_ids 也不能因此报错
    report = _valid_report(lineage=(None,), changed_nodes=("E-OLD",), affected_subgraph=("E-OLD", "E-NEW"))
    outcome = validate_temporal(report, lineage=lineage)
    assert any(item.startswith("superseded_id_absent_from_subgraph") is False for item in outcome.errors)

    # 已知 fact 但状态与血缘不一致
    mismatch = _valid_report(lineage=({"fact_id": "E-OLD", "version_status": "active"},))
    outcome = validate_temporal(mismatch, lineage=lineage)
    assert any(item.startswith("report_lineage_status_mismatch") for item in outcome.errors)

    unknown = _valid_report(lineage=({"fact_id": "GHOST", "version_status": "active"},))
    assert any(item.startswith("report_lineage_unknown_fact") for item in validate_temporal(unknown, lineage=lineage).errors)


def test_reproduce_is_skipped_on_large_graphs(monkeypatch):
    import src.validation.temporal_validator as mod

    monkeypatch.setattr(mod, "_REPRODUCE_NODE_LIMIT", 0)
    graph = _supersession_graph()
    outcome = validate_temporal(_valid_report(), graph=graph)
    assert any(item.startswith("subgraph_reproduce_skipped") for item in outcome.warnings)


def test_reproduce_failure_is_an_error(monkeypatch):
    import src.validation.temporal_validator as mod

    def _boom(*_args, **_kwargs):
        raise TemporalError("cannot walk")

    monkeypatch.setattr(mod, "subgraph_view", _boom)
    graph = _supersession_graph()
    outcome = validate_temporal(_valid_report(), graph=graph)
    assert any(item.startswith("subgraph_reproduce_failed") for item in outcome.errors)


def test_max_depth_parsing_from_warning(monkeypatch):
    import src.validation.temporal_validator as mod

    graph = _supersession_graph()
    seen = {}

    def _capture(graph_obj, seeds, *, max_depth):
        seen["max_depth"] = max_depth
        return type("View", (), {"nodes": seeds})()

    monkeypatch.setattr(mod, "subgraph_view", _capture)
    validate_temporal(_valid_report(warnings=("affected_subgraph_truncated:max_depth=3",)), graph=graph)
    assert seen["max_depth"] == 3

    validate_temporal(_valid_report(warnings=("affected_subgraph_truncated:max_depth=abc",)), graph=graph)
    from src.cn.temporal import DEFAULT_MAX_DEPTH

    assert seen["max_depth"] == DEFAULT_MAX_DEPTH


def test_corpus_length_mismatch_raises():
    report = _valid_report()
    with pytest.raises(TemporalError):
        validate_temporal_corpus([report], lineages=[None, None])
    with pytest.raises(TemporalError):
        validate_temporal_corpus([report], graphs=[None, None])


def test_corpus_merges_outcomes_with_index_prefix():
    bad = _valid_report(state_diff=({"node_type": "claim", "after": "stale"},))
    outcome = validate_temporal_corpus([_valid_report(), bad])
    assert outcome.valid is False
    assert any(item.startswith("[1] state_diff_entry_without_node_id") for item in outcome.errors)
