"""Deterministic audit of an Agent's prose answer — diagnostic, never a gate.

This reuses CARD-05's measured pieces rather than inventing a numeral checker:
the rule extractor lifts literals out of Chinese sentences, and
:func:`src.cn.checker.checker.check_report` decides right from wrong with no
model in the loop. Comparison tolerance is the half-ULP of the digits the author
actually wrote, so 「1688.38 亿元」 is not punished for rounding.

**Why it is diagnostic-only, measured on 27 real model answers**
(``output/workbench_tasks/agent_research_*.json``):

* A correct figure gets flagged. 宁德时代 2026H1 的答案写「5,217.32 亿元」, which is
  ``2025FY + 2026H1 − 2025H1 = 521,732,161,000`` — a valid TTM. v3.12 gives the fact
  base its window rows (``derived_window_facts`` — TTM and single quarter, same engine
  and same input rule as the research gate) and gives the claim its window
  (``DraftClaim.period_basis``), so a sentence that names a rolling year or a quarter
  is judged against rows of that window only. Figures derived any other way — a
  two-year sum, a ratio, a quarter-on-quarter change — still read exactly like a
  fabrication.
* Figures inside Markdown tables are never extracted: the extractor needs a metric
  synonym, a number, and a unit word in the same sentence. Measured: 0 claims from
  five reports including real snapshots carrying 346–807 disclosures.
* When a sentence names a period in compact form (``2026H1``), the period does not
  resolve, the comparison loses its constraint, and ``expected`` falls back to an
  arbitrary disclosure — 1994FY in one measured case.

So the envelope reports findings *and* what it could not see, and the caller must
not treat a nonzero ``error_findings`` as a verdict. The window filter is what keeps
this widening safe: v3.10 measured that feeding a TTM row in under the same
``(metric, period)`` key — with no basis on either side — let a *fabricated* number
pass, which is strictly worse than the false positive above.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional

from ..domain import FinancialStatement
from ..normalization.metrics import is_known_metric
from ..periods import FinancialPeriodEngine, supports_period_engine
from .checker import check_report
from .facts import FactIndex, ReferenceIndex
from .rule_extractor import extract_claims_rules
from .sentences import DraftSentence, split_sentences

#: The one status this module may ever report for its own verdict.
AUDIT_STATUS = "diagnostic_only"

#: Cap on stored findings: an answer can produce hundreds of warnings, and a task
#: record is a persisted artifact, not a log sink.
MAX_STORED_FINDINGS = 20

#: Every numeric literal in the text, for coverage accounting only. Deliberately
#: coarse: it counts what a reader could mistake for a financial figure, which is
#: not the same as what the extractor was able to turn into a claim.
_LITERAL_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


@dataclass(frozen=True)
class SnapshotFact:
    """A value the snapshot can vouch for, shaped for :class:`FactIndex`'s surface.

    ``normalized_fact_id`` is CARD-02's name for the evidence id; without it the
    index drops the row rather than guessing an identifier.

    ``period_basis`` carries the *derived window* (``TTM`` or ``SINGLE_QUARTER``) when
    the row is not an as-filed disclosure. :class:`FactIndex` will then only let a
    sentence that asks for that window match it — the guard v3.10 measured as missing.
    """

    metric: str
    normalized_fact_id: str
    value: float
    period_key: str
    document_id: str
    source_unit: str
    available_at: str
    version: str = "AS_REPORTED"
    scope: str = "consolidated"
    page: int = 0
    source_table: str = "snapshot"
    statement_type: str = "snapshot"
    period_basis: Optional[str] = None


def facts_from_snapshot(
    payload: Mapping[str, Any], *, research_as_of: Optional[str] = None,
) -> list[SnapshotFact]:
    """Build the disclosure set a snapshot can vouch for, cutoff included.

    Statements whose ``available_at`` postdates the cutoff are excluded — a value
    unpublished at the research moment cannot excuse or condemn the answer. Metrics
    outside the standard lexicon are skipped, because the checker would report them
    as ``unverifiable`` either way and an unverifiable row adds noise, not evidence.
    """
    snapshot_id = str(payload.get("snapshot_id") or "")
    symbol = str(payload.get("symbol") or "").replace(".", "_")
    cutoff = str(research_as_of or payload.get("research_as_of") or "")
    data = payload.get("data") or {}
    facts: list[SnapshotFact] = []

    for statement in data.get("statements") or []:
        available_at = str(statement.get("available_at") or "")
        if cutoff and available_at and available_at > cutoff:
            continue
        period = str(statement.get("fiscal_period") or "")
        if not period:
            continue
        for metric, value in (statement.get("values") or {}).items():
            if value is None or not is_known_metric(metric):
                continue
            facts.append(SnapshotFact(
                metric=metric,
                normalized_fact_id=f"fact_{symbol}_{metric}_{period}",
                value=float(value), period_key=period, document_id=snapshot_id,
                source_unit=str(statement.get("unit") or "CNY"),
                available_at=available_at,
            ))

    for bar in data.get("bars") or []:
        close = bar.get("close")
        if close is None or str(bar.get("adjustment") or "RAW") != "RAW":
            continue
        trade_date = str(bar.get("trade_date") or "")
        if cutoff and trade_date and trade_date > cutoff[:10]:
            continue
        facts.append(SnapshotFact(
            metric="close",
            normalized_fact_id=f"fact_{symbol}_close_{trade_date}_RAW",
            value=float(close), period_key=trade_date, document_id=snapshot_id,
            source_unit="CNY/share", available_at=f"{trade_date}T15:00:00+08:00",
            source_table="market_bar", statement_type="market_bar",
        ))

    return facts


def _row_available_at(
    sources: list[str], indexed: Mapping[str, FinancialStatement]
) -> str:
    """A derived row is knowable no earlier than its newest input."""
    return max(
        (str(getattr(indexed[item], "available_at", "") or "")
         for item in sources if item in indexed),
        default="",
    )


def derived_window_facts(
    payload: Mapping[str, Any], *, research_as_of: Optional[str] = None,
) -> tuple[list[SnapshotFact], list[str], dict[str, Any]]:
    """Every window row the disclosed statements support — TTM and single quarter.

    This is the same engine the tool and the research gate call
    (:class:`src.cn.periods.FinancialPeriodEngine`), over the same input rule the
    gate uses — income statements only, cutoff applied, last row wins per period —
    so a derived number means one thing on both sides of the boundary. The gate mints
    only the *latest* row because that is what its tool exposes; the audit knows every
    period the engine can produce, because its question is "could the filings produce
    this figure", not "did this run surface it". An answer may cite 2024第三季度 as
    legitimately as the current quarter, and a base that kept only the newest one would
    report the older, correct figure as something it cannot see.

    IDs follow :meth:`src.cn.evidence.EvidenceLedger.add_derived_periods` exactly: a
    one-source row (an FY is its own TTM, a 一季报 is its own Q1) reuses the disclosed
    ``fact_…`` id, since the ledger mints no calculation for it; anything differenced
    is ``calc_ttm_{metric}_{period}`` or ``calc_sq_{metric}_{period}``. A single
    quarter is keyed by its own tag (``2025Q2``), which no filing carries — that is
    precisely why a sentence naming a quarter can only be answered here, and never by
    an as-filed row. No identifier is invented in this module.

    All of it is affordable, measured rather than assumed: across the 145 local
    snapshots the worst case is 422 window values beside the 381 disclosed values of the
    same snapshot (111 TTM periods and 100 quarter periods), and the slowest single call
    costs 3.7 ms — once per answer, which is not what keeps this off the hot path.
    (An earlier cut of this module budgeted quarters to the newest period on the belief
    that every period of every metric would be ~4,000 rows. Measured, an income payload
    carries at most 4 metrics, not 40, so the budget only turned correct older-quarter
    figures into unverifiable ones and was removed.
    ``scripts/measure_prose_derived_phrasing.py`` prints these figures per run, and the
    envelope's composition is what would show the real scale if a provider ever widened
    those payloads.)

    Returns ``(facts, warnings, composition)``. A warning is a declared reason, never a
    guess: an income row this module cannot materialise is dropped with
    ``derived_row_unusable``. ``composition`` says how many window values entered the
    base and how they split between the two windows, so "the base has no row for that
    quarter" is a visible fact rather than a silent one.
    """
    snapshot_id = str(payload.get("snapshot_id") or "")
    symbol = str(payload.get("symbol") or "").replace(".", "_")
    cutoff = str(research_as_of or payload.get("research_as_of") or "")
    warnings: list[str] = []

    indexed: dict[str, FinancialStatement] = {}
    for raw in (payload.get("data") or {}).get("statements") or []:
        if not isinstance(raw, Mapping) or raw.get("statement_type") != "income":
            continue
        period = str(raw.get("fiscal_period") or "")
        available_at = str(raw.get("available_at") or "")
        if cutoff and available_at and available_at > cutoff:
            continue
        # Filtered by the predicate rather than by catching the engine's refusal, per
        # ``supports_period_engine``'s own contract: only cumulative filings are
        # inputs. Keying by the tag also makes the engine's duplicate-record error
        # unreachable — one row per period, last wins.
        if not supports_period_engine(period):
            continue
        try:
            indexed[period] = FinancialStatement(**raw)
        except TypeError as exc:
            warnings.append(f"derived_row_unusable:{period}:{exc}")

    statements = indexed.values()
    ttm_rows = FinancialPeriodEngine.derive_ttm(statements, "income")
    quarter_rows = FinancialPeriodEngine.derive_single_quarters(statements, "income")
    rows = [*ttm_rows, *quarter_rows]

    facts: list[SnapshotFact] = []
    for row in rows:
        sources = [str(item) for item in row.source_periods]
        anchor = indexed.get(sources[0]) if sources else None
        tag = "ttm" if row.period_basis == "TTM" else "sq"
        for metric, value in (row.values or {}).items():
            if value is None or not is_known_metric(metric):
                continue
            facts.append(SnapshotFact(
                metric=metric,
                normalized_fact_id=(
                    f"fact_{symbol}_{metric}_{sources[0]}" if len(sources) == 1
                    else f"calc_{tag}_{metric}_{row.fiscal_period}"
                ),
                value=float(value),
                period_key=row.fiscal_period,
                document_id=snapshot_id,
                source_unit=str(getattr(anchor, "unit", "") or "CNY"),
                available_at=_row_available_at(sources, indexed),
                source_table=f"derived_{tag}",
                statement_type="income",
                period_basis=row.period_basis,
            ))
    return facts, warnings, {
        "window_values": len(facts),
        "ttm_periods": len(ttm_rows),
        "ttm_values": sum(1 for item in facts if item.period_basis == "TTM"),
        "quarter_periods": len(quarter_rows),
        "quarter_values": sum(
            1 for item in facts if item.period_basis == "SINGLE_QUARTER"
        ),
    }


def audit_answer(
    answer: str,
    *,
    snapshot_payload: Mapping[str, Any],
    research_as_of: Optional[str] = None,
) -> dict[str, Any]:
    """Audit one answer against its snapshot's disclosures. Never raises.

    A failure to audit is reported as ``audit_failed`` with the reason. It is never
    a pass: an exception here must not be able to bless the text it failed to read.
    """
    text = str(answer or "")
    base = {
        "status": AUDIT_STATUS,
        "blocking": False,
        "model_free": True,
        "engine": "src.cn.checker（确定性判定，非模型裁判）",
        "numeric_literals_in_answer": len(_LITERAL_RE.findall(text)),
    }

    try:
        derived, derived_warnings, window_composition = derived_window_facts(
            snapshot_payload, research_as_of=research_as_of
        )
        disclosed = facts_from_snapshot(snapshot_payload, research_as_of=research_as_of)
        facts = disclosed + derived
        caveats = [
            "派生值只认引擎推得出的窗口：事实库会带上 TTM 与单季两类行，句子里写明"
            "「TTM／过去十二个月」或点名「第二季度」的正确数字不再被当成错数；但其他派生量"
            "（多期合计、比率、环比）与编造值读数仍然相同，所以本审计不能当判决用。",
            "表格行未被审计：抽取器要求指标名、数字与单位词同现，Markdown 表格内的数字不生成 claim。",
            "紧凑期间（如 2026H1）解析不出期间时，比较失去期间约束，expected 可能回退到无关披露行。",
        ]
        if not any(row.period_basis == "TTM" for row in derived):
            caveats.append(
                "本次快照推不出任何 TTM 行（利润表行缺失或其期间标签无法解析）；"
                "此时写有 TTM 的句子一律读作「无法核验」，不是「已核验」。"
            )
        if not any(row.period_basis == "SINGLE_QUARTER" for row in derived):
            caveats.append(
                "本次快照推不出任何单季行（至少要有同一年的两份累计报表才能差分）；"
                "点名第几季度的句子同样读作「无法核验」。"
            )
        base = {
            **base,
            "fact_base_size": len(facts),
            "disclosed_values_in_base": len(disclosed),
            "derived_values_in_base": len(derived),
            "window_composition": window_composition,
            "derivation_warnings": derived_warnings[:6],
            "caveats": caveats,
        }
        sentences = [
            DraftSentence(
                sentence_id=f"s{index}", document_id=str(snapshot_payload.get("snapshot_id") or ""),
                text=sentence, index=index,
            )
            for index, sentence in enumerate(split_sentences(text))
        ]
        outcome = extract_claims_rules(sentences)
        references = ReferenceIndex.build(facts, (str(snapshot_payload.get("snapshot_id") or ""),))
        findings = check_report(
            outcome.claims, facts,
            as_of=str(research_as_of or snapshot_payload.get("research_as_of") or "") or None,
            index=FactIndex(facts), references=references,
        )
    except Exception as exc:  # declared, not swallowed: the caller sees audit_failed
        return {**base, "status": "audit_failed", "error_type": type(exc).__name__,
                "error": str(exc)[:400]}

    stored = [
        {
            "check_type": item.check_type, "severity": item.severity,
            "original": item.original, "expected": item.expected,
            "evidence_ids": list(item.evidence_ids)[:6],
        }
        for item in findings[:MAX_STORED_FINDINGS]
    ]
    return {
        **base,
        "sentences": len(sentences),
        "claims_extracted": len(outcome.claims),
        "claims_unextracted": len(outcome.unextracted),
        "sentences_without_figure": len(outcome.no_claim),
        "findings_total": len(findings),
        "error_findings": sum(1 for item in findings if item.severity == "error"),
        "warning_findings": sum(1 for item in findings if item.severity != "error"),
        "findings_truncated": len(findings) > len(stored),
        "findings": stored,
    }
