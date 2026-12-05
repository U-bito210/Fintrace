"""CARD-26 §10 校验器的失败分支。

FinFuzz 报告最容易犯的错不是"算错一个数"，而是**声称测过没测过的东西**：
真实模型未声明、holdout 未采集却带数字、跳过的样本没写原因、总体数字与结果集对不上、
空错误类型被当成 100% 召回。这里用轻量 fake 把每条规则打到失败。

fake 的前提：`compute_metrics([])` 对空结果集返回全 0，所以基线报告可以只写形状。
"""

from __future__ import annotations

from types import SimpleNamespace as NS

from src.cn.finfuzz.models import NOT_APPLICABLE, NOT_MEASURED, OPERATOR_ORDER
from src.validation.finfuzz_validator import validate_finfuzz


class _Spec:
    def __init__(self, **overrides):
        self.mutation_id = "m1"
        self.channel = "claim"
        self.description = "描述"
        self.text_edits = ()
        self._diff = {"revenue": ("100", "90")}
        self.expected_detection = True
        self.expected_check_types = ("numeric_error",)
        self.combination = ()
        self.operator = "numeric"
        self.is_combination = False
        for key, value in overrides.items():
            setattr(self, key, value)

    def diff(self):
        return self._diff


class _Result:
    def __init__(self, spec=None, *, planted=True, detected=True, failure_stage=None, operator="numeric",
                 detected_by="checker", detected_by_all=None):
        self.spec = spec or _Spec()
        self.planted = planted
        self.detected = detected
        self.failure_stage = failure_stage
        self.operator = operator
        # compute_metrics 会读这两个字段来归因检测器，缺了会直接 AttributeError。
        self.detected_by = detected_by
        self.detected_by_all = detected_by_all

    def to_adversarial_row(self):
        return {"mutation_id": self.spec.mutation_id, "operator": self.operator, "detected": self.detected}


def _per_type_rows():
    return {
        name: {"n": 0, "equivalent_n": 0, "detected": 0, "recall": NOT_APPLICABLE, "note": "本语料无该类型样本"}
        for name in OPERATOR_ORDER
    }


def _report(**overrides):
    base = dict(
        suite_id="suite-1",
        real_model=False,
        synthetic=True,
        baseline_holdout={"status": NOT_MEASURED},
        skipped=[],
        rows=[],
        extractor_vs_checker={"detected": 0, "extractor_failures": 0, "checker_failures": 0, "by_detector": {}},
        overall={
            "true_positive": 0, "false_positive": 0, "false_negative": 0,
            "true_negative": 0, "n": 0, "planted_n": 0, "equivalent_n": 0,
        },
        per_error_type=_per_type_rows(),
    )
    base.update(overrides)
    return NS(**base)


def _messages(outcome) -> str:
    return " | ".join(outcome.errors) + " || " + " | ".join(outcome.warnings)


def _report_with(results, **overrides):
    """行与结果一一对应：否则 identity 检查先报错，后面的规则会因为 `if errors: return` 不再执行。"""
    return _report(rows=[item.to_adversarial_row() for item in results], **overrides)


def test_baseline_report_without_results_only_warns_about_no_recheck():
    outcome = validate_finfuzz(_report())
    assert outcome.valid is True, outcome.errors
    assert any(item.startswith("metrics_not_rechecked") for item in outcome.warnings)


def test_report_shape_rules():
    cases = [
        (_report(suite_id=""), "suite_id_missing"),
        (_report(real_model=True), "real_model_claim_without_declared_run"),
        (_report(synthetic=False, real_model=False), "tier_undeclared"),
        (_report(baseline_holdout={"status": "measured", "recall": 0.9}), "unmeasured_holdout_carries_numbers"),
        (_report(skipped=[{"operator": "numeric", "reason": "  "}]), "skipped_entry_without_reason"),
        (_report(skipped=[{"operator": "numeric", "reason": "x", "detection_time_ms": 3}]), "skipped_entry_carries_timing"),
    ]
    for report, marker in cases:
        outcome = validate_finfuzz(report)
        assert marker in _messages(outcome), (marker, outcome.errors, outcome.warnings)


def test_identity_rules():
    spec = _Spec()
    duplicated = [_Result(spec), _Result(spec)]
    dup = validate_finfuzz(_report(), duplicated, specs=[spec, spec])
    assert any(item.startswith("mutation_id_not_unique") for item in dup.errors)

    length = validate_finfuzz(_report(), [_Result(spec)])
    assert any(item.startswith("rows_results_length_mismatch") for item in length.errors)

    row_mismatch = validate_finfuzz(_report(rows=[{"nope": 1}]), [_Result(spec)], specs=[spec])
    assert any(item.startswith("row_result_mismatch") for item in row_mismatch.errors)


def test_stage_split_rules():
    missing = validate_finfuzz(_report(extractor_vs_checker={"detected": 0}), [])
    assert any(item.startswith("extractor_vs_checker_missing_key") for item in missing.errors)

    miss = _Result(planted=True, detected=False, failure_stage="parser")
    bad_stage = validate_finfuzz(
        _report_with([miss], extractor_vs_checker={"detected": 0, "extractor_failures": 0, "checker_failures": 1}),
        [miss],
        specs=[miss.spec],
    )
    assert any(item.startswith("miss_without_valid_stage") for item in bad_stage.errors)

    miss2 = _Result(planted=True, detected=False, failure_stage="checker")
    counted = validate_finfuzz(
        _report_with([miss2], extractor_vs_checker={"detected": 0, "extractor_failures": 0, "checker_failures": 2}),
        [miss2],
        specs=[miss2.spec],
    )
    assert any(item.startswith("stage_count_not_recomputable") for item in counted.errors)

    detector = validate_finfuzz(
        _report(extractor_vs_checker={"detected": 0, "extractor_failures": 0, "checker_failures": 0, "by_detector": {"mystery": 0}}),
        [],
    )
    assert any(item.startswith("unknown_detector") for item in detector.errors)

    exceeds = validate_finfuzz(
        _report(extractor_vs_checker={"detected": 0, "extractor_failures": 0, "checker_failures": 0, "by_detector": {"checker": 3}}),
        [],
    )
    assert any(item.startswith("detector_count_exceeds_detections") for item in exceeds.errors)


def test_equivalent_accounting_rules():
    dropped = validate_finfuzz(_report(), [])
    assert dropped.valid is True  # 0 == 0，未丢样本

    mismatched = validate_finfuzz(_report(overall={**_report().overall, "equivalent_n": 2}), [])
    assert any(item.startswith("equivalent_samples_dropped") for item in mismatched.errors)

    denominator = validate_finfuzz(
        _report(overall={**_report().overall, "false_positive": 1, "true_negative": 0, "equivalent_n": 0}),
        [],
    )
    assert any(item.startswith("fpr_denominator_mismatch") for item in denominator.errors)

    declares = _Result(_Spec(expected_check_types=("numeric_error",), text_edits=("x",), _diff={}), planted=False)
    expected_types = validate_finfuzz(
        _report_with([declares], overall={**_report().overall, "equivalent_n": 1, "false_positive": 1, "true_negative": 0, "false_positive_rate": 1.0}),
        [declares],
        specs=[declares.spec],
    )
    assert any(item.startswith("equivalent_spec_declares_expected_types") for item in expected_types.errors)

    no_change = _Result(_Spec(expected_check_types=(), text_edits=(), _diff={}), planted=False)
    empty_rewrite = validate_finfuzz(
        _report_with([no_change], overall={**_report().overall, "equivalent_n": 1, "false_positive": 1, "true_negative": 0, "false_positive_rate": 1.0}),
        [no_change],
        specs=[no_change.spec],
    )
    assert any(item.startswith("equivalent_spec_changes_nothing") for item in empty_rewrite.errors)


def test_overall_must_be_recomputable():
    wrong = validate_finfuzz(_report(overall={**_report().overall, "true_positive": 9}), [])
    assert any(item.startswith("overall_not_recomputable:true_positive") for item in wrong.errors)


def test_per_error_type_rules():
    missing = validate_finfuzz(_report(per_error_type={"numeric": _per_type_rows()["numeric"]}), [])
    assert any(item.startswith("per_error_type_rows_missing") for item in missing.errors)

    rows = _per_type_rows()
    rows["numeric"] = {"n": 5, "equivalent_n": 0, "detected": 0, "recall": NOT_APPLICABLE, "note": "x"}
    mismatch = validate_finfuzz(_report(per_error_type=rows), [])
    assert any(item.startswith("per_error_type_n_mismatch:numeric") for item in mismatch.errors)

    rows = _per_type_rows()
    rows["numeric"] = {"n": 0, "equivalent_n": 0, "detected": 0, "recall": 0.0, "note": "x"}
    na = validate_finfuzz(_report(per_error_type=rows), [])
    assert any(item.startswith("empty_type_not_marked_na") for item in na.errors)

    rows = _per_type_rows()
    rows["numeric"] = {"n": 0, "equivalent_n": 0, "detected": 0, "recall": NOT_APPLICABLE}
    no_reason = validate_finfuzz(_report(per_error_type=rows), [])
    assert any(item.startswith("empty_type_without_reason") for item in no_reason.warnings)


def test_spec_shape_rules():
    dup = validate_finfuzz(_report(), [], specs=[_Spec(), _Spec()])
    assert any(item.startswith("spec_id_not_unique") for item in dup.errors)

    no_desc = validate_finfuzz(_report(), [], specs=[_Spec(description=" ")])
    assert any(item.startswith("spec_without_description") for item in no_desc.errors)

    text_no_edits = validate_finfuzz(_report(), [], specs=[_Spec(channel="text", text_edits=())])
    assert any(item.startswith("text_spec_without_edits") for item in text_no_edits.errors)

    claim_no_diff = validate_finfuzz(_report(), [], specs=[_Spec(channel="claim", _diff={})])
    assert any(item.startswith("claim_spec_without_diff") for item in claim_no_diff.errors)

    planted_no_types = validate_finfuzz(
        _report(), [], specs=[_Spec(expected_detection=True, expected_check_types=())]
    )
    assert any(item.startswith("planted_spec_without_expected_types") for item in planted_no_types.errors)

    bad_member = validate_finfuzz(_report(), [], specs=[_Spec(combination=("numeric", "ghost"))])
    assert any(item.startswith("combination_member_not_listed") for item in bad_member.errors)

    label = validate_finfuzz(_report(), [], specs=[_Spec(combination=("numeric",), is_combination=False)])
    assert any(item.startswith("combination_label_without_two_operators") for item in label.errors)


def test_to_dict_is_serialisable():
    outcome = validate_finfuzz(_report())
    payload = outcome.to_dict()
    assert set(payload) == {"valid", "errors", "warnings"}
    assert isinstance(payload["errors"], list)


def test_both_stages_present_is_only_a_warning():
    extractor_miss = _Result(planted=True, detected=False, failure_stage="extractor")
    checker_miss = _Result(_Spec(mutation_id="m2"), planted=True, detected=False, failure_stage="checker")
    stage = {"detected": 0, "extractor_failures": 1, "checker_failures": 1}
    outcome = validate_finfuzz(
        _report_with([extractor_miss, checker_miss], extractor_vs_checker=stage),
        [extractor_miss, checker_miss],
        specs=[extractor_miss.spec, checker_miss.spec],
    )
    assert any(item.startswith("both_stages_present") for item in outcome.warnings)


def test_fpr_missing_despite_equivalent_samples_is_an_error():
    equivalent = _Result(_Spec(expected_check_types=(), _diff={"x": ("1", "2")}), planted=False, detected=True)
    overall = {
        "true_positive": 0, "false_positive": 1, "false_negative": 0,
        "true_negative": 0, "n": 1, "planted_n": 0, "equivalent_n": 1,
    }
    outcome = validate_finfuzz(
        _report_with([equivalent], overall=overall, per_error_type=_per_type_rows()),
        [equivalent],
        specs=[equivalent.spec],
    )
    assert "fpr_missing_despite_equivalent_samples" in outcome.errors
