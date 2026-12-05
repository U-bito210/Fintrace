"""CARD-22 §13 校验器的失败分支。

ACME 校验器挡的是"约束算过但结果被写坏"：来源不可解析、残差对不上、开放项没进复核队列、
自动更正却没有完整留痕、六个约束族有族没交代。每条规则都必须真的能失败，否则等于没写。
"""

from __future__ import annotations

from types import SimpleNamespace as NS

from src.cn.acme.models import (
    FAMILY_ACCOUNTING_IDENTITY,
    FAMILY_CROSS_MODAL,
    FAMILY_CROSS_PERIOD,
    FAMILY_CROSS_SOURCE,
    FAMILY_PERIOD,
    FAMILY_TABLE_STRUCTURAL,
    STATUS_PASSED,
    STATUS_VIOLATED,
    RESOLUTION_AUTO_CORRECTED,
    CorrectionTrail,
    ConstraintAvailability,
    ConstraintViolation,
    CrossModalInconsistency,
    IntegrityReport,
    SourceRef,
)
from src.validation.acme_validator import (
    open_findings,
    validate_acme_corpus,
    validate_acme_report,
)

ALL_FAMILIES = (
    FAMILY_ACCOUNTING_IDENTITY,
    FAMILY_TABLE_STRUCTURAL,
    FAMILY_PERIOD,
    FAMILY_CROSS_PERIOD,
    FAMILY_CROSS_SOURCE,
    FAMILY_CROSS_MODAL,
)


def _ref(resolvable=True):
    return SourceRef(document_id="doc" if resolvable else None, page=9 if resolvable else None)


def _violation(**overrides):
    base = dict(
        violation_id="v1",
        constraint_family=FAMILY_ACCOUNTING_IDENTITY,
        constraint_id="c1",
        inputs=(),
        expected_value=100.0,
        actual_value=90.0,
        residual=10.0,
        tolerance=0.0,
        status=STATUS_VIOLATED,
        source_refs=(_ref(),),
        severity="error",
        resolution_status="opened",
    )
    base.update(overrides)
    return ConstraintViolation(**base)


def _report(**overrides):
    base = dict(
        document_id="doc1",
        constraint_families_checked=ALL_FAMILIES,
        totals={},
        violations=(_violation(),),
        cross_modal=(),
        review_queue=("v1",),
        families_not_checked=(),
        constraints_not_available=(),
        validator_version="card22.v1",
    )
    base.update(overrides)
    return IntegrityReport(**base)


def _messages(outcome) -> str:
    return " | ".join(outcome.errors) + " || " + " | ".join(outcome.warnings)


def test_a_consistent_report_passes():
    outcome = validate_acme_report(_report())
    assert outcome.valid is True, outcome.errors


def test_empty_report_is_a_warning():
    outcome = validate_acme_report(_report(violations=(), review_queue=(), families_not_checked=ALL_FAMILIES, constraints_not_available=tuple(ConstraintAvailability(f, f, "no data") for f in ALL_FAMILIES)))
    assert "empty_report" in outcome.warnings


def test_shape_errors():
    cases = [
        (_violation(constraint_family="F9_UNKNOWN"), "unknown constraint_family"),
        (_violation(status="MYSTERY"), "unknown status"),
        (_violation(constraint_id=""), "missing constraint_id"),
        (_violation(severity="cosmetic"), "unknown severity"),
        (_violation(resolution_status="whenever"), "unknown resolution_status"),
        (_violation(tolerance=-1.0), "negative tolerance"),
        (_violation(severity="warning"), "violated but severity is 'warning'"),
    ]
    for violation, marker in cases:
        outcome = validate_acme_report(_report(violations=(violation,)))
        assert marker in _messages(outcome), (marker, outcome.errors)


def test_duplicate_violation_ids_and_missing_validator_version():
    outcome = validate_acme_report(_report(violations=(_violation(), _violation()), validator_version=""))
    assert any(item.startswith("duplicate_violation_ids") for item in outcome.errors)
    assert "missing validator_version" in outcome.errors


def test_source_refs_must_exist_and_resolve():
    no_refs = validate_acme_report(_report(violations=(_violation(source_refs=()),)))
    assert any("no source_refs to resolve" in item for item in no_refs.errors)

    unresolvable = validate_acme_report(_report(violations=(_violation(source_refs=(_ref(False),)),)))
    assert any("none of its 1 source_refs resolve" in item for item in unresolvable.errors)


def test_residual_rules():
    orphan = _violation(expected_value=None, actual_value=None, residual=5.0)
    assert "residual 5.0 without both" in validate_acme_report(_report(violations=(orphan,))).errors[0]

    missing = _violation(residual=None)
    assert any("residual is missing" in item for item in validate_acme_report(_report(violations=(missing,))).errors)

    wrong = _violation(residual=7.0)
    assert any("!= expected" in item for item in validate_acme_report(_report(violations=(wrong,))).errors)


def test_review_queue_rules():
    missing = validate_acme_report(_report(violations=(_violation(),), review_queue=()))
    assert any(item.startswith("review_queue_missing_open_findings") for item in missing.errors)

    unknown = validate_acme_report(_report(review_queue=("v1", "ghost")))
    assert "review_queue_names_unknown_findings:ghost" in unknown.errors

    duplicated = validate_acme_report(_report(review_queue=("v1", "v1")))
    assert "review_queue_has_duplicates" in duplicated.errors


def test_correction_trail_rules():
    incomplete_trail = CorrectionTrail(
        original_value=100.0, candidate_values=(), constraint_id="c1",
        selected_value=90.0, selection_reason="", manual_review_status="",
    )
    auto = _violation(resolution_status=RESOLUTION_AUTO_CORRECTED, correction=None)
    assert any("auto_corrected without a complete" in item for item in validate_acme_report(_report(violations=(auto,))).errors)

    stray = _violation(correction=incomplete_trail)
    assert any("incomplete correction trail on a non-corrected record" in item for item in validate_acme_report(_report(violations=(stray,))).errors)


def test_family_coverage_rules():
    unknown = validate_acme_report(_report(constraint_families_checked=("F9_UNKNOWN",) + ALL_FAMILIES[1:]))
    assert any(item.startswith("unknown_families") for item in unknown.errors)

    overlap = validate_acme_report(_report(families_not_checked=(FAMILY_PERIOD,), constraints_not_available=(ConstraintAvailability(FAMILY_PERIOD, FAMILY_PERIOD, "no data"),)))
    assert any(item.startswith("family_both_checked_and_not_checked") for item in overlap.errors)

    uncovered = validate_acme_report(_report(constraint_families_checked=(FAMILY_ACCOUNTING_IDENTITY,)))
    assert any(item.startswith("family_neither_checked_nor_declared") for item in uncovered.errors)

    no_reason = validate_acme_report(_report(families_not_checked=(FAMILY_PERIOD,), constraints_not_available=()))
    assert "not_checked_family_without_reason:period" in _messages(no_reason)

    all_checked = validate_acme_report(_report())
    assert "all_six_families_checked" in all_checked.warnings


def test_cross_modal_rules():
    def _cross(**overrides):
        base = dict(
            inconsistency_id="x1",
            metric="revenue",
            values={"body": 1.0, "table": 2.0, "chart": None},
            computed_value=1.5,
            conflict_type="value_mismatch",
            resolution_status="unresolved",
            source_refs=(_ref(),),
        )
        base.update(overrides)
        return CrossModalInconsistency(**base)

    ok = validate_acme_report(_report(cross_modal=(_cross(),), review_queue=("v1", "x1")))
    assert ok.valid is True, ok.errors

    cases = [
        (_cross(metric=""), "missing metric"),
        (_cross(conflict_type="nonsense"), "unknown conflict_type"),
        (_cross(resolution_status="later"), "unknown resolution_status"),
        (_cross(source_refs=(_ref(False),)), "no resolvable source_refs"),
        (_cross(values={"body": 1.0}), "party 'table' missing"),
        (_cross(computed_value=None), None),
    ]
    for cross, marker in cases:
        outcome = validate_acme_report(_report(cross_modal=(cross,), review_queue=("v1", "x1")))
        if marker is None:
            assert any("no computed benchmark" in item for item in outcome.warnings)
        else:
            assert marker in _messages(outcome), (marker, outcome.errors)


def test_immutability_guard_fires_for_mutable_classes(monkeypatch):
    import src.validation.acme_validator as mod

    mutable = type("ConstraintViolation", (), {"__dataclass_params__": NS(frozen=False)})
    monkeypatch.setattr(mod, "ConstraintViolation", mutable)
    outcome = mod.validate_acme_report(_report())
    assert any("ConstraintViolation is not frozen" in item for item in outcome.errors)


def test_open_findings_and_corpus():
    passed = _violation(violation_id="v2", status=STATUS_PASSED)
    report = _report(violations=(_violation(), passed), review_queue=("v1",))
    assert [item.violation_id for item in open_findings(report)] == ["v1"]

    corpus = validate_acme_corpus([report])
    assert corpus.valid is True
    assert validate_acme_corpus([]).warnings == ["no_acme_reports_supplied"]
