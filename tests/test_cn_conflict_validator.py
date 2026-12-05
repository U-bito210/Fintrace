"""CARD-13 §10 校验器的失败分支。

规则本身很短，但每条都必须能真的失败：选中的值不在两个候选里、未裁决却带着赢家、
被替代的旧值没留痕、未裁决指标仍出现在 claim 里 —— 这些是"静默覆盖"会露出的地方。
"""

from __future__ import annotations

from types import SimpleNamespace as NS

from src.cn.conflict import ConflictRecord
from src.validation.conflict_validator import (
    blocked_metric_keys,
    validate_conflicts,
    validate_conflicts_corpus,
)

_SOURCE_A = "doc_a"
_SOURCE_B = "doc_b"


def _record(**overrides):
    base = dict(
        conflict_id="c1",
        change_kind="NEW_INFORMATION",
        source_a=_SOURCE_A,
        source_b=_SOURCE_B,
        selected_source=_SOURCE_A,
        reason="rule.new_period_no_supersession",
        resolver="card13.v1",
        timestamp="2026-12-05T00:00:00+00:00",
        metric="revenue",
        period_key="2024FY",
        candidate_a="cand_a",
        candidate_b="cand_b",
        value_a=100.0,
        value_b=200.0,
        selected_value=100.0,
    )
    base.update(overrides)
    return ConflictRecord(**base)


def test_a_clean_record_set_passes_without_graph():
    outcome = validate_conflicts([_record()])
    assert outcome.valid is True
    assert outcome.errors == []
    # 没给图时规则 3 只能是 skipped，不能算通过。
    assert "no_graph_blocking_check_skipped" in outcome.warnings


def test_empty_record_set_is_a_warning_not_silence():
    outcome = validate_conflicts([])
    assert outcome.valid is True
    assert "no_conflict_records" in outcome.warnings


def test_shape_errors():
    cases = [
        (_record(conflict_id="k1", change_kind="NOT_A_KIND"), "unknown change_kind"),
        (_record(conflict_id="k2", status="MYSTERY"), "unknown status"),
        (_record(conflict_id="k3", resolver=""), "missing resolver version"),
        (_record(conflict_id="k4", source_b=_SOURCE_A, candidate_b="cand_a"), "compared a candidate with itself"),
    ]
    for record, marker in cases:
        outcome = validate_conflicts([record])
        assert any(marker in item for item in outcome.errors), (marker, outcome.errors)


def test_missing_timestamp_is_a_warning():
    outcome = validate_conflicts([_record(timestamp="")])
    assert outcome.valid is True
    assert any("missing timestamp" in item for item in outcome.warnings)


def test_duplicate_conflict_ids_are_an_error():
    outcome = validate_conflicts([_record(), _record()])
    assert any(item.startswith("duplicate_conflict_ids") for item in outcome.errors)


def test_rule_traceability_errors():
    cases = [
        (_record(reason="hand-waved because I said so"), "is not a known rule id"),
        (_record(selected_source=None), "RESOLVED without a selected_source"),
        (_record(status="UNRESOLVED", selected_source=_SOURCE_A), "UNRESOLVED but a selected_source is set"),
    ]
    for record, marker in cases:
        outcome = validate_conflicts([record])
        assert any(marker in item for item in outcome.errors), (marker, outcome.errors)


def test_selection_must_be_backed_by_a_candidate():
    cases = [
        (_record(selected_source="doc_elsewhere"), "is neither of the two compared sources"),
        (_record(selected_value=999.0), "matches neither"),
        (
            _record(change_kind="VERSION_SUPERSESSION", reason="rule.regulatory_correction_supersedes_prior", superseded_source=None),
            "VERSION_SUPERSESSION without superseded_source",
        ),
    ]
    for record, marker in cases:
        outcome = validate_conflicts([record])
        assert any(marker in item for item in outcome.errors), (marker, outcome.errors)


def test_a_supersession_with_the_old_source_recorded_passes():
    record = _record(
        change_kind="VERSION_SUPERSESSION",
        reason="rule.regulatory_correction_supersedes_prior",
        superseded_source=_SOURCE_B,
    )
    assert validate_conflicts([record]).valid is True


def test_unresolved_metric_must_stay_out_of_claims():
    unresolved = _record(status="UNRESOLVED", selected_source=None, selected_value=None)
    graph = NS(claims={"claim_1": NS(claim_id="claim_1", metric="revenue", period_key="2024FY")})
    outcome = validate_conflicts([unresolved], graph=graph)
    assert any(item.startswith("unresolved_metric_in_claim") for item in outcome.errors)


def test_claim_without_period_is_a_warning_and_claim_without_metric_is_skipped():
    unresolved = _record(status="UNRESOLVED", selected_source=None, selected_value=None)
    graph = NS(
        claims={
            "no_period": NS(claim_id="no_period", metric="revenue", period_key=None),
            "no_metric": NS(claim_id="no_metric", metric=None, period_key="2024FY"),
        }
    )
    outcome = validate_conflicts([unresolved], graph=graph)
    assert outcome.valid is True
    assert any(item.startswith("unresolved_metric_claim_period_unknown:no_period") for item in outcome.warnings)


def test_graph_without_any_unresolved_record_short_circuits():
    graph = NS(claims={"claim_1": NS(claim_id="claim_1", metric="revenue", period_key="2024FY")})
    outcome = validate_conflicts([_record()], graph=graph)
    assert outcome.valid is True
    assert "no_graph_blocking_check_skipped" not in outcome.warnings


def test_corpus_validator_merges_and_flags_empty_corpus():
    bad = [_record(reason="not a rule")]
    merged = validate_conflicts_corpus([[_record()], bad])
    assert merged.valid is False

    empty = validate_conflicts_corpus([])
    assert empty.valid is True
    assert "no_conflict_runs_supplied" in empty.warnings


def test_blocked_metric_keys_names_scope_and_unknown_scope():
    unresolved = _record(status="UNRESOLVED", selected_source=None, selected_value=None, scope=None)
    scoped = _record(
        conflict_id="c2", status="UNRESOLVED", selected_source=None, selected_value=None, scope="合并"
    )
    keys = blocked_metric_keys([unresolved, scoped, _record(conflict_id="c3")])
    assert "revenue@2024FY/未知口径" in keys
    assert "revenue@2024FY/合并" in keys
    assert len(keys) == 2  # 已裁决的那条不算阻断


def test_immutability_guard_fires_when_the_record_class_is_not_frozen(monkeypatch):
    """§10 要求记录 append-only：类一旦丢掉 frozen，必须报错而不是"照常通过"。"""
    import src.validation.conflict_validator as mod

    monkeypatch.setattr(mod, "ConflictRecord", NS(__dataclass_params__=NS(frozen=False)))
    outcome = mod.validate_conflicts([_record()])
    assert any("is not frozen" in item for item in outcome.errors)
