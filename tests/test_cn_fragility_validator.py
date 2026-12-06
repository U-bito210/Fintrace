"""CARD-24 §15 校验器的失败分支。

脆弱性报告的危险不在"割集算错"，而在**把没发生的割集写成发生**：割集不真能击穿、
不是最小、把整张图的节点都塞进来、阈值距离自己算错、状态说 ok 但结果被截断。
这里从一份合法报告出发，逐条破坏，确认每条规则都会响。
"""

from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace as NS

from src.cn.fragility import build_fragility_report
from src.validation import validate_fragility
from tests.test_cn_fragility import _fan_out_graph


def _baseline():
    graph = _fan_out_graph()
    return graph, build_fragility_report(graph, ["T01"])


def _messages(outcome) -> str:
    return " | ".join(outcome.errors) + " || " + " | ".join(outcome.warnings)


def test_a_valid_report_passes():
    graph, report = _baseline()
    outcome = validate_fragility(graph, report)
    assert outcome.valid is True, outcome.errors


def test_cut_set_rules():
    graph, base = _baseline()

    unknown = deepcopy(base)
    unknown.cut_sets_by_thesis["T99"] = [["C01"]]
    assert "cut_sets_for_unknown_thesis:T99" in _messages(validate_fragility(graph, unknown))

    empty = deepcopy(base)
    empty.cut_sets_by_thesis["T01"] = [[]]
    assert "empty_cut_set:T01" in _messages(validate_fragility(graph, empty))

    non_blocking = deepcopy(base)
    non_blocking.cut_sets_by_thesis["T01"] = [["GHOST"]]
    assert any("cut_set_does_not_block" in item for item in validate_fragility(graph, non_blocking).errors)

    non_minimal = deepcopy(base)
    non_minimal.cut_sets_by_thesis["T01"] = [["C01", "C02"]]
    assert any("cut_set_not_minimal" in item for item in validate_fragility(graph, non_minimal).errors)

    live_without_cut = deepcopy(base)
    live_without_cut.cut_sets_by_thesis["T01"] = []
    live_without_cut.cut_sets_truncated = False
    assert any(
        item.startswith("no_cut_set_for_live_thesis") for item in validate_fragility(graph, live_without_cut).errors
    )


def test_cut_completeness_mismatch_is_reported():
    graph, base = _baseline()
    partial = deepcopy(base)
    partial.cut_sets_by_thesis["T01"] = [["C01"], ["C02"], ["E01"], ["E02"]]  # 少了 E03
    outcome = validate_fragility(graph, partial)
    assert any(item.startswith("cut_set_universe_mismatch:T01") for item in outcome.errors)
    assert any("missing=['E03']" in item for item in outcome.errors)


def test_completeness_is_skipped_with_a_warning_when_truncated():
    graph, base = _baseline()
    truncated = deepcopy(base)
    truncated.cut_sets_truncated = True
    outcome = validate_fragility(graph, truncated)
    assert any(item.startswith("cut_completeness_skipped:T01:truncated") for item in outcome.warnings)


def test_threshold_whitelist_and_source_rules():
    graph, base = _baseline()

    def _with_threshold(**overrides):
        report = deepcopy(base)
        item = {
            "node_id": "C01",
            "source_type": "analyst_input",
            "source_ref": "E01",
            "unit": "percent",
            "evaluable": False,
            "eval_reason": "no current value",
        }
        item.update(overrides)
        report.numeric_thresholds = [item]
        return report

    bad_type = _with_threshold(source_type="vibes")
    assert any(item.startswith("threshold_source_type_not_whitelisted") for item in validate_fragility(graph, bad_type).errors)

    no_ref = _with_threshold(source_ref="")
    assert any(item.startswith("threshold_missing_source_ref") for item in validate_fragility(graph, no_ref).errors)

    unresolved = _with_threshold(source_ref="GHOST")
    assert any(item.startswith("threshold_source_unresolved") for item in validate_fragility(graph, unresolved).errors)

    no_unit = _with_threshold(unit=" ")
    assert any(item.startswith("threshold_unit_missing") for item in validate_fragility(graph, no_unit).warnings)


def test_threshold_evaluation_rules():
    graph, base = _baseline()

    def _report(**overrides):
        report = deepcopy(base)
        item = {
            "node_id": "C01",
            "source_type": "analyst_input",
            "source_ref": "E01",
            "unit": "percent",
            "evaluable": True,
            "distance_to_invalidation": 6.0,
            "resolved_current_value": 10.0,
            "threshold": 4.0,
            "comparison": ">=",
            "at_threshold": False,
            "violated": False,
        }
        item.update(overrides)
        report.numeric_thresholds = [item]
        return report

    ok = _report()
    assert validate_fragility(graph, ok).valid is True

    cases = [
        (_report(evaluable=False, distance_to_invalidation=1.0, eval_reason="x"), "threshold_unevaluable_but_has_distance"),
        (_report(evaluable=False, distance_to_invalidation=None, eval_reason=" "), "threshold_unevaluable_without_reason"),
        (_report(evaluable=True, distance_to_invalidation=None), "threshold_evaluable_without_distance"),
        (_report(resolved_current_value=None), "threshold_missing_recompute_inputs"),
        (_report(distance_to_invalidation=99.0), "threshold_distance_not_reproducible"),
        (_report(at_threshold=True), "threshold_at_threshold_inconsistent"),
        (_report(violated=True), "threshold_violated_inconsistent"),
    ]
    for report, marker in cases:
        outcome = validate_fragility(graph, report)
        assert any(item.startswith(marker) for item in outcome.errors), (marker, outcome.errors)


def test_rejected_thresholds_are_surfaced_as_warnings():
    graph, base = _baseline()
    report = deepcopy(base)
    report.rejected_thresholds = [{"node_id": "C01", "reason": "unresolvable_source"}]
    outcome = validate_fragility(graph, report)
    assert any(item.startswith("threshold_rejected:C01") for item in outcome.warnings)


def test_unresolved_assumptions_key_shape(monkeypatch):
    """键缺失与非列表是两种错误；to_dict 会兜底成列表，所以要在这里绕开它。"""
    from src.cn.fragility.models import FragilityReport

    graph, base = _baseline()
    original = FragilityReport.to_dict

    def _without_key(self):
        payload = original(self)
        payload.pop("unresolved_assumptions", None)
        return payload

    monkeypatch.setattr(FragilityReport, "to_dict", _without_key)
    assert "unresolved_assumptions_key_missing" in validate_fragility(graph, base).errors

    def _not_a_list(self):
        payload = original(self)
        payload["unresolved_assumptions"] = None
        return payload

    monkeypatch.setattr(FragilityReport, "to_dict", _not_a_list)
    assert "unresolved_assumptions_not_a_list" in validate_fragility(graph, base).errors


def test_single_point_consistency():
    graph, base = _baseline()

    unknown = deepcopy(base)
    unknown.critical_dependencies = [
        {"node_id": "E01", "is_single_point": True, "single_point_for": ["T99"]}
    ]
    assert any(
        item.startswith("single_point_for_unknown_thesis") for item in validate_fragility(graph, unknown).errors
    )

    no_singleton = deepcopy(base)
    no_singleton.critical_dependencies = [
        {"node_id": "E01", "is_single_point": True, "single_point_for": ["T01"]}
    ]
    no_singleton.cut_sets_by_thesis["T01"] = [["C01", "C02"]]
    assert any(
        item.startswith("single_point_without_singleton_cut") for item in validate_fragility(graph, no_singleton).errors
    )


def test_node_resolution_errors_and_warnings():
    graph, base = _baseline()

    bad_cut = deepcopy(base)
    bad_cut.cut_sets_by_thesis["T01"] = [["GHOST"]]
    assert any(item.startswith("cut_set_node_unresolved:T01:GHOST") for item in validate_fragility(graph, bad_cut).errors)

    unresolved_dep = deepcopy(base)
    unresolved_dep.critical_dependencies = [{"node_id": "GHOST", "node_type": "missing", "is_single_point": False}]
    assert any(item.startswith("critical_dependency_unresolved") for item in validate_fragility(graph, unresolved_dep).warnings)

    unresolved_plan = deepcopy(base)
    unresolved_plan.monitoring_metrics = [{"dependency": "GHOST"}]
    assert any(item.startswith("monitoring_dependency_unresolved") for item in validate_fragility(graph, unresolved_plan).warnings)


def test_status_consistency_rules():
    graph, base = _baseline()

    unavailable = deepcopy(base)
    unavailable.status = "unavailable"
    unavailable.unavailable_reason = ""
    assert "unavailable_without_reason" in validate_fragility(graph, unavailable).errors

    truncated_ok = deepcopy(base)
    truncated_ok.pruned = True
    assert "status_ok_but_results_truncated" in validate_fragility(graph, truncated_ok).errors


def test_input_transparency_warnings():
    graph, base = _baseline()

    # 没有阈值 → numeric_fragility_absent（基线就命中）
    assert any(item.startswith("numeric_fragility_absent") for item in validate_fragility(graph, base).warnings)

    # claims 引用了假设、但没提供登记表 → assumption_registry_absent；
    # 同时报告没有 unresolved_assumptions → assumptions_referenced_but_none_reported
    from dataclasses import replace

    fake_graph = _fan_out_graph()
    fake_graph.claims["C01"] = replace(fake_graph.claims["C01"], assumption_ids=("a1",))
    outcome = validate_fragility(fake_graph, deepcopy(base), assumptions=None)
    assert any(item.startswith("assumption_registry_absent") for item in outcome.warnings)
    assert any(item.startswith("assumptions_referenced_but_none_reported") for item in outcome.warnings)


def test_completeness_skipped_when_thesis_is_already_blocked(monkeypatch):
    import src.validation.fragility_validator as mod

    graph, base = _baseline()
    monkeypatch.setattr(mod, "thesis_status", lambda graph, thesis: "blocked")
    outcome = validate_fragility(graph, base)
    assert outcome.valid is True
    assert not any(item.startswith("cut_completeness_skipped") for item in outcome.warnings)


def test_completeness_skipped_when_graph_is_too_large(monkeypatch):
    import src.validation.fragility_validator as mod

    graph, base = _baseline()
    monkeypatch.setattr(mod, "_COMPLETENESS_NODE_BUDGET", 0)
    outcome = validate_fragility(graph, base)
    assert any(item.startswith("cut_completeness_skipped:T01:graph_too_large") for item in outcome.warnings)


def test_threshold_at_exact_boundary_has_zero_distance():
    graph, base = _baseline()
    report = deepcopy(base)
    report.numeric_thresholds = [{
        "node_id": "C01",
        "source_type": "analyst_input",
        "source_ref": "E01",
        "unit": "percent",
        "evaluable": True,
        "distance_to_invalidation": 0.0,
        "resolved_current_value": 4.0,
        "threshold": 4.0,
        "comparison": ">=",
        "at_threshold": True,
        "violated": False,
    }]
    outcome = validate_fragility(graph, report)
    assert outcome.valid is True, outcome.errors
