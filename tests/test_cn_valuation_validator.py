"""CARD-08 §10 校验器的"失败分支"用例。

`validate_valuation` 的价值在于**能否真的失败**：一份"看起来对、其实错"的估值
（单调但不可复算的敏感性矩阵、单点冒充区间、非 RAW 价格）必须被拦。这里用轻量
fake 对象逐条打到每个错误分支，而不是只跑引擎产出的 happy path。
"""

from __future__ import annotations

from types import SimpleNamespace as NS

from src.validation import validate_valuation
from src.validation.valuation_validator import _close, validate_valuation_corpus


class _Registry:
    def __init__(self, known=("a1",)):
        self.known = set(known)

    def has(self, key):
        return key in self.known


def _scenario(
    *,
    method="PE",
    name="bear",
    applicable=True,
    low=90.0,
    mid=100.0,
    high=110.0,
    driver=10.0,
    target=10.0,
    assumptions=("a1",),
    reason=None,
):
    return NS(
        method=method,
        scenario=name,
        applicable=applicable,
        value_low=low,
        value_mid=mid,
        value_high=high,
        driver_mid=driver,
        target_multiple=target,
        assumption_ids=assumptions,
        not_applicable_reason=reason,
    )


def _grid(*, name="eps_x_target_pe", x=(10.0, 11.0), y=(9.0, 10.0), matrix=None, monotonic=True, shares=1_000_000.0):
    if matrix is None:
        matrix = [[y[i] * x[j] for j in range(len(x))] for i in range(len(y))]
    return NS(name=name, x_values=x, y_values=y, matrix=matrix, monotonic=monotonic, shares_used=shares)


def _dispersion(**overrides):
    base = {
        "PE": {"applicable": True, "count": 3, "range": [90.0, 110.0]},
        "PB": {"applicable": True, "count": 2, "range": [1.0, 2.0]},
        "PS": {"applicable": True, "count": 2, "range": [2.0, 3.0]},
        "across_methods": {"base_scenario_mids": {"PE": 100.0}},
    }
    base.update(overrides)
    return base


def _result(**overrides):
    base = dict(
        scenarios=[_scenario()],
        sensitivity=[_grid()],
        method_dispersion=_dispersion(),
        status="ok",
        blocked_reason="",
        inputs={"evidence_ids": ["calc_pe"], "price_basis": "RAW"},
    )
    base.update(overrides)
    return NS(**base)


def test_a_well_formed_result_passes():
    outcome = validate_valuation(_result(), _Registry())
    assert outcome.valid is True
    assert outcome.errors == []


def test_missing_scenarios_and_registry_are_warnings_not_errors():
    outcome = validate_valuation(_result(scenarios=[], sensitivity=[]), None)
    assert outcome.valid is True
    assert any(item.startswith("scenarios_missing") for item in outcome.warnings)
    assert any(item.startswith("assumption_registry_not_supplied") for item in outcome.warnings)


def test_inputs_without_evidence_are_a_warning_not_a_pass():
    outcome = validate_valuation(_result(inputs={"evidence_ids": [], "price_basis": "RAW"}), _Registry())
    assert outcome.valid is True
    assert any(item.startswith("inputs_without_evidence") for item in outcome.warnings)


def test_a_non_raw_price_basis_is_an_error():
    outcome = validate_valuation(_result(inputs={"evidence_ids": ["x"], "price_basis": "QFQ"}), _Registry())
    assert outcome.valid is False
    assert any(item.startswith("price_basis_not_raw") for item in outcome.errors)


def test_blocked_without_reason_is_an_error():
    outcome = validate_valuation(_result(status="blocked", blocked_reason=""), _Registry())
    assert any(item.startswith("blocked_without_reason") for item in outcome.errors)


def test_unresolved_assumption_id_fails():
    outcome = validate_valuation(_result(scenarios=[_scenario(assumptions=("ghost",))]), _Registry())
    assert any(item.startswith("unresolved_assumption:ghost") for item in outcome.errors)


def test_a_scenario_without_assumption_ids_fails():
    outcome = validate_valuation(_result(scenarios=[_scenario(assumptions=())]), _Registry())
    assert any(item.startswith("scenario_without_assumption_ids") for item in outcome.errors)


def test_duplicate_assumption_ids_are_checked_once():
    """重复 id 只校验一次：第二次命中 seen 分支，不该再报一遍错。"""
    outcome = validate_valuation(
        _result(scenarios=[_scenario(assumptions=("a1", "a1"))]), _Registry()
    )
    assert outcome.errors == []


def test_sensitivity_shape_mismatch_fails():
    broken = _grid(matrix=[[1.0, 2.0]])  # 1 行 vs 2 个 y
    outcome = validate_valuation(_result(sensitivity=[broken]), _Registry())
    assert any(item.startswith("sensitivity_shape_mismatch") for item in outcome.errors)


def test_single_point_axis_fails():
    outcome = validate_valuation(_result(sensitivity=[_grid(x=(10.0,), y=(9.0,))]), _Registry())
    assert any(item.startswith("sensitivity_axis_single_point") for item in outcome.errors)


def test_non_increasing_axes_fail():
    outcome = validate_valuation(
        _result(sensitivity=[_grid(x=(11.0, 10.0), y=(10.0, 9.0))]), _Registry()
    )
    messages = " ".join(outcome.errors)
    assert "sensitivity_x_not_increasing" in messages
    assert "sensitivity_y_not_increasing" in messages


def test_monotonic_but_wrong_cell_fails_reproducibility():
    """每个格子都要能从自己的坐标重算：翻倍过的矩阵必须被抓。"""
    wrong = _grid(matrix=[[200.0, 220.0], [180.0, 200.0]])
    outcome = validate_valuation(_result(sensitivity=[wrong]), _Registry())
    assert any(item.startswith("sensitivity_cell_not_reproducible") for item in outcome.errors)


def test_non_numeric_cell_is_reported_not_raised():
    """畸形矩阵（字符串格子）要变成一条错误，而不是让校验器抛异常。"""
    outcome = validate_valuation(
        _result(sensitivity=[_grid(matrix=[["abc", 0.0], [0.0, 0.0]])]), _Registry()
    )
    assert any(item.startswith("sensitivity_values_not_numeric") for item in outcome.errors)


def test_non_monotonic_flag_and_bad_shares_fail():
    outcome = validate_valuation(
        _result(sensitivity=[_grid(monotonic=False, shares=0)]), _Registry()
    )
    messages = " ".join(outcome.errors)
    assert "sensitivity_not_monotonic" in messages
    assert "sensitivity_without_valid_shares" in messages


def test_missing_sensitivity_for_an_applicable_method_fails():
    outcome = validate_valuation(_result(sensitivity=[]), _Registry())
    assert any(item.startswith("sensitivity_matrix_missing") for item in outcome.errors)


def test_dispersion_report_guards():
    for dispersion, marker in (
        (None, "dispersion_report_missing"),
        ({}, "dispersion_report_empty"),
        ({"PE": None, "PB": {"applicable": True, "count": 2, "range": [1, 2]}, "PS": {"applicable": True, "count": 2, "range": [1, 2]}}, "dispersion_entry_missing:PE"),
        (_dispersion(PE={"applicable": True, "count": 1, "range": [1, 2]}), "dispersion_single_point:PE"),
        (_dispersion(PE={"applicable": True, "count": 3}), "dispersion_range_missing:PE"),
        ({k: v for k, v in _dispersion().items() if k != "across_methods"}, "dispersion_across_methods_missing"),
    ):
        outcome = validate_valuation(_result(method_dispersion=dispersion), _Registry())
        assert any(marker in item for item in outcome.errors), (marker, outcome.errors)


def test_applicable_scenario_without_mid_fails_twice():
    outcome = validate_valuation(_result(scenarios=[_scenario(mid=None, low=None, high=None)]), _Registry())
    messages = " ".join(outcome.errors)
    assert "applicable_without_interval" in messages
    assert "applicable_scenario_without_mid" in messages


def test_scenario_interval_rules():
    cases = [
        (_scenario(low=110.0, mid=100.0, high=90.0), "interval_not_ordered"),
        (_scenario(low=-1.0, mid=0.0, high=1.0), "non_positive_implied_price"),
        (_scenario(driver=None), "scenario_without_driver_or_multiple"),
        (_scenario(mid=999.0), "scenario_mid_not_reproducible"),
        (_scenario(applicable=False, reason=None), "not_applicable_without_reason"),
        (_scenario(applicable=False, reason="负 EPS", low=None, mid=None, high=None, driver=None, target=None), None),
        (_scenario(applicable=False, reason="负 EPS", low=1.0), "not_applicable_with_values"),
    ]
    for scenario, marker in cases:
        outcome = validate_valuation(_result(scenarios=[scenario]), _Registry())
        if marker is None:
            assert outcome.errors == [], outcome.errors
        else:
            assert any(marker in item for item in outcome.errors), (marker, outcome.errors)


def test_corpus_validator_merges_outcomes_and_flags_empty_corpus():
    good = _result()
    bad = _result(scenarios=[_scenario(assumptions=("ghost",))])
    merged = validate_valuation_corpus([good, bad], _Registry())
    assert merged.valid is False
    assert any("unresolved_assumption" in item for item in merged.errors)

    empty = validate_valuation_corpus([], _Registry())
    assert empty.valid is True
    assert any(item.startswith("corpus_empty") for item in empty.warnings)


def test_close_returns_false_for_values_it_cannot_compare():
    """`_close` 遇到不可比较的值只能返回 False —— 不能让一个坏格子把校验器炸掉。"""
    assert _close("abc", 1.0) is False
    assert _close(None, 1.0) is False
    assert _close(1.0, 1.0) is True
    assert _close(1.0, 1.0 + 1e-12) is True
