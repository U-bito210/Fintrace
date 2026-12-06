"""CARD-09 §10 校验器的失败分支。

图谱校验器挡的是"结论声称自己有出处、其实没有"：事实没有证据、推论没有推导来源、
数字没有绑定、引用悬空、计算复算不出来、fact 追不到页码、thesis 状态与传播表不一致。
这里从最小合法图出发，逐条破坏。
"""

from __future__ import annotations

from src.cn.graph import (
    CLAIM_FACT,
    CLAIM_INFERENCE,
    CLAIM_OPINION,
    Claim,
    CalculationNode,
    EvidenceNode,
    build_graph,
)
from src.validation import validate_graph, validate_graph_corpus


def _evidence(evidence_id="E01", *, page=1, value=1.0, kind="fact", document_id="DOC"):
    return EvidenceNode(
        evidence_id=evidence_id,
        kind=kind,
        document_id=document_id,
        page=page,
        bbox=(1.0, 2.0, 3.0, 4.0) if page is not None else None,
        available_at=None,
        metric="m",
        value=value,
        unit="元",
        provider="test",
    )


def _calculation(calculation_id="CAL1", *, value=0.5, status="ok"):
    return CalculationNode(
        calculation_id=calculation_id,
        metric="ratio",
        formula="a / b",
        operation="divide",
        inputs=(),
        output={"value": value, "unit": "MULTIPLE", "period_key": "2024FY", "period_basis": "FY"},
        validation_status=status,
    )


class _Registry:
    def __init__(self, values=None, fail=False):
        self.values = values or {}
        self.fail = fail

    def recalculate(self, calculation_id):
        if self.fail:
            raise KeyError(calculation_id)
        return self.values.get(calculation_id, 0.5)


def _text_fact(claim_id="C01", evidence_ids=("E01",)):
    return Claim(claim_id=claim_id, claim_type=CLAIM_FACT, text="公司营业收入保持增长", evidence_ids=evidence_ids)


def test_validation_payload_round_trips():
    graph = build_graph("run", claims=[_text_fact()], evidence_index=[_evidence()])
    payload = validate_graph(graph).to_dict()
    assert set(payload) == {"valid", "errors", "warnings", "detection"}


def test_orphan_fact_has_no_evidence():
    graph = build_graph("run", claims=[_text_fact(evidence_ids=())], evidence_index=[])
    assert any(item.startswith("orphan_claim:C01") for item in validate_graph(graph).errors)


def test_numeric_fact_without_binding():
    numeric = Claim(claim_id="C01", claim_type=CLAIM_FACT, text="2024FY 营业收入 10 亿元", evidence_ids=("E01",))
    graph = build_graph("run", claims=[numeric], evidence_index=[_evidence(value=None)])
    assert any(item.startswith("numeric_fact_without_binding") for item in validate_graph(graph).errors)


def test_numeric_fact_bound_by_a_failing_registry_is_unbound():
    """有 calculation_ids 但登记表复算不出来时，不能算"已绑定"。"""
    numeric = Claim(claim_id="C02", claim_type=CLAIM_FACT, text="2024FY 净利润 10 亿元", evidence_ids=("E01",), calculation_ids=("CAL1",))
    graph = build_graph("run", claims=[numeric], calculations=[_calculation()], evidence_index=[_evidence()])
    outcome = validate_graph(graph, registry=_Registry(fail=True))
    assert any(item.startswith("numeric_fact_without_binding:C02") for item in outcome.errors)


def test_numeric_fact_bound_when_evidence_is_published_as_calculation():
    numeric = Claim(claim_id="C03", claim_type=CLAIM_FACT, text="2024FY 净利润 10 亿元", evidence_ids=("CAL1",))
    graph = build_graph("run", claims=[numeric], calculations=[_calculation()], evidence_index=[])
    outcome = validate_graph(graph)
    assert not any(item.startswith("numeric_fact_without_binding") for item in outcome.errors)


def test_inference_without_derivation_and_opinion_without_assumption():
    inference = Claim(claim_id="C04", claim_type=CLAIM_INFERENCE, text="盈利质量下降", derived_from=())
    graph = build_graph("run", claims=[inference], evidence_index=[])
    assert any(item.startswith("inference_without_derivation:C04") for item in validate_graph(graph).errors)

    opinion = Claim(claim_id="C05", claim_type=CLAIM_OPINION, text="长期看好", assumption_ids=())
    graph = build_graph("run", claims=[opinion], evidence_index=[])
    assert any(item.startswith("opinion_without_assumption:C05") for item in validate_graph(graph).errors)


def test_opinion_without_dependency_metadata_is_a_warning():
    opinion = Claim(claim_id="C06", claim_type=CLAIM_OPINION, text="长期看好", assumption_ids=("a1",))
    graph = build_graph("run", claims=[opinion], evidence_index=[])
    assert any(item.startswith("opinion_without_dependency_metadata") for item in validate_graph(graph).warnings)


def test_dangling_claim_and_calculation_references():
    inference = Claim(claim_id="C07", claim_type=CLAIM_INFERENCE, text="盈利质量下降", derived_from=("GHOST",))
    graph = build_graph("run", claims=[inference], evidence_index=[])
    assert any(item.startswith("unknown_claim") for item in validate_graph(graph).errors)

    numeric = Claim(claim_id="C08", claim_type=CLAIM_FACT, text="10 亿元", evidence_ids=("E01",), calculation_ids=("CAL_GHOST",))
    graph = build_graph("run", claims=[numeric], evidence_index=[_evidence()])
    assert any(item.startswith("unknown_calculation") for item in validate_graph(graph).errors)


def test_calculation_rules():
    broken = Claim(claim_id="C09", claim_type=CLAIM_FACT, text="10 亿元", evidence_ids=("E01",), calculation_ids=("CAL1",))
    graph = build_graph("run", claims=[broken], calculations=[_calculation(status="pending")], evidence_index=[_evidence()])
    assert any(item.startswith("calculation_not_reproducible") for item in validate_graph(graph).errors)

    graph = build_graph("run", claims=[_text_fact()], calculations=[_calculation()], evidence_index=[_evidence()])
    assert any(item.startswith("calculation_unresolvable") for item in validate_graph(graph, registry=_Registry(fail=True)).errors)

    value_less = CalculationNode(
        calculation_id="CAL2", metric="ratio", formula="a / b", operation="divide", inputs=(),
        output={}, validation_status="ok",
    )
    graph = build_graph("run", claims=[_text_fact()], calculations=[value_less], evidence_index=[_evidence()])
    assert any(item.startswith("calculation_without_value") for item in validate_graph(graph, registry=_Registry()).errors)

    graph = build_graph("run", claims=[_text_fact()], calculations=[_calculation(value=0.5)], evidence_index=[_evidence()])
    outcome = validate_graph(graph, registry=_Registry(values={"CAL1": 0.9}))
    assert any(item.startswith("calculation_value_mismatch") for item in outcome.errors)


def test_category_of_no_registry_is_reported_as_skipped():
    graph = build_graph("run", claims=[_text_fact()], calculations=[_calculation()], evidence_index=[_evidence()])
    assert "no_registry_calculation_recheck_skipped" in validate_graph(graph).warnings


def test_unreachable_evidence_and_unlocatable_warning():
    unlocatable = EvidenceNode(
        evidence_id="E02", kind="fact", document_id=None, page=None, bbox=None,
        available_at=None, metric="m", value=1.0, unit="元", provider="test",
    )
    graph = build_graph("run", claims=[_text_fact(evidence_ids=("E02",))], evidence_index=[unlocatable])
    outcome = validate_graph(graph)
    assert any(item.startswith("unreachable_evidence:C01") for item in outcome.errors)
    assert any(item.startswith("unlocatable_evidence:E02") for item in outcome.warnings)


def test_dependency_cycle_is_an_error():
    """build_graph 会拒绝环；校验器的环检查防的是别处拼出来的图，所以这里直接注入。"""
    from dataclasses import replace

    a = Claim(claim_id="C10", claim_type=CLAIM_INFERENCE, text="a", derived_from=())
    b = Claim(claim_id="C11", claim_type=CLAIM_INFERENCE, text="b", derived_from=())
    graph = build_graph("run", claims=[a, b], evidence_index=[])
    graph.claims["C10"] = replace(graph.claims["C10"], derived_from=("C11",))
    graph.claims["C11"] = replace(graph.claims["C11"], derived_from=("C10",))
    assert any(item.startswith("dependency_cycle") for item in validate_graph(graph).errors)


def test_stale_thesis_status_is_an_error():
    from tests.test_cn_fragility import _thesis

    graph = build_graph(
        "run",
        claims=[_text_fact()],
        theses=[_thesis("T01", ("C01",))],
        evidence_index=[_evidence()],
    )
    thesis = graph.theses["T01"]
    thesis.status = "blocked"  # 与传播表推导出的状态不一致
    assert any(item.startswith("thesis_status_stale") for item in validate_graph(graph).errors)


def test_pending_claims_are_warned():
    from dataclasses import replace

    pending = Claim(claim_id="C12", claim_type=CLAIM_FACT, text="公司在增长", evidence_ids=("E01",))
    graph = build_graph("run", claims=[pending], evidence_index=[_evidence()])
    graph.claims["C12"] = replace(graph.claims["C12"], validation_status="pending")
    assert any(item.startswith("claim_left_pending:C12") for item in validate_graph(graph).warnings)


def test_corpus_aggregates_errors_and_counts():
    good = build_graph("run-a", claims=[_text_fact()], evidence_index=[_evidence()])
    bad = build_graph("run-b", claims=[_text_fact(evidence_ids=())], evidence_index=[])
    outcome = validate_graph_corpus([good, bad])
    assert outcome.valid is False
    assert any(item.startswith("run-b:") for item in outcome.errors)
    assert outcome.detection["graph_count"] == 2
    assert outcome.detection["clean_graphs"] >= 1
