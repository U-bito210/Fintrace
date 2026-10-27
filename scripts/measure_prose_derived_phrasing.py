#!/usr/bin/env python3
"""Measure how the deterministic claim extractor reads derived-period prose.

Why this exists: ``answer_audit`` compares prose figures against *disclosed*
statement values, so a correct TTM figure is indistinguishable from a fabricated
one.  Feeding derived rows into that fact base is only safe if the extractor can
tell a TTM sentence from an as-filed one — otherwise the same ``(metric, period)``
pair carries two different numbers and an audit match stops meaning anything (a
false pass, which is worse than the current false positive).

The script answers three questions on repo-only content, no network and no
``data/`` directory:

1. Which Chinese phrasings yield a claim at all, and with what metric/period?
2. Against disclosed facts only, what does the checker conclude?
3. If a derived row were keyed under the same metric and period, what changes?

Usage::

    python scripts/measure_prose_derived_phrasing.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from src.cn.checker.answer_audit import SnapshotFact, facts_from_snapshot  # noqa: E402
from src.cn.checker.checker import check_report  # noqa: E402
from src.cn.checker.facts import FactIndex, ReferenceIndex  # noqa: E402
from src.cn.checker.rule_extractor import extract_claims_rules  # noqa: E402
from src.cn.checker.sentences import DraftSentence, split_sentences  # noqa: E402
from src.cn.periods import latest_derived_rows  # noqa: E402

# Hand-checkable cumulative income filings (revenue / net_profit, CNY 元).
INCOME = {
    "2024Q1": (250_000_000_000.0, 100_000_000_000.0),
    "2024H1": (600_000_000_000.0, 240_000_000_000.0),
    "20249M": (700_000_000_000.0, 300_000_000_000.0),
    "2024FY": (1_000_000_000_000.0, 400_000_000_000.0),
    "2025Q1": (300_000_000_000.0, 120_000_000_000.0),
    "2025H1": (650_000_000_000.0, 260_000_000_000.0),
    "20259M": (1_200_000_000_000.0, 500_000_000_000.0),
}
CUTOFF = "2026-01-01T00:00:00+08:00"
SYMBOL = "600519.SH"

#: The phrasings a model actually writes. 12 of 27 saved answers mention TTM and
#: 14 mention 同比 (measured 2026-10-26 over ``output/workbench_tasks``).
SENTENCES = [
    "2025年前三季度营业收入为12,000.00亿元。",
    "2025年前三季度TTM营业收入为15,000.00亿元。",
    "滚动年度营业收入为15,000.00亿元。",
    "截至2025年9月30日，营业收入过去十二个月合计15,000.00亿元。",
    "2025年前三季度营业收入同比增长23.46%。",
    "单季度第三季度营业收入为5,500.00亿元。",
]


def _statement_rows():
    from src.cn.domain import FinancialStatement

    return [
        FinancialStatement(
            statement_type="income", fiscal_period=period,
            period_basis=f"{period}_CUMULATIVE",
            published_at="2025-10-31T00:00:00+08:00",
            available_at="2025-10-31T00:00:00+08:00",
            currency="CNY", unit="CNY",
            values={"revenue": revenue, "net_profit": profit},
        )
        for period, (revenue, profit) in INCOME.items()
    ]


def _payload():
    return {
        "snapshot_id": "600519.SH_measured_v1",
        "symbol": SYMBOL,
        "research_as_of": CUTOFF,
        "data": {
            "statements": [
                {
                    "statement_type": "income", "fiscal_period": period,
                    "period_basis": f"{period}_CUMULATIVE",
                    "published_at": "2025-10-31T00:00:00+08:00",
                    "available_at": "2025-10-31T00:00:00+08:00",
                    "currency": "CNY", "unit": "CNY",
                    "values": {"revenue": revenue, "net_profit": profit},
                }
                for period, (revenue, profit) in INCOME.items()
            ],
            "bars": [],
        },
    }


def _sentences(text: str):
    snapshot_id = "600519.SH_measured_v1"
    return [
        DraftSentence(sentence_id=f"s{index}", document_id=snapshot_id,
                      text=sentence, index=index)
        for index, sentence in enumerate(split_sentences(text))
    ]


def _classify(claim, facts, *, as_of=CUTOFF):
    findings = check_report(
        [claim], facts, as_of=as_of,
        index=FactIndex(facts),
        references=ReferenceIndex.build(facts, ("600519.SH_measured_v1",)),
    )
    return [f"{item.check_type}/{item.severity}" for item in findings] or ["no_finding"]


#: Phrasings the corpus is scanned for; the counts justify why this probe exists.
PHRASINGS = ("TTM", "同比", "环比", "滚动", "过去十二个月", "单季")


def _corpus_counts(pattern: str) -> None:
    """Count how often saved answers use each derived-period phrasing.

    ``output/`` is git-ignored, so a fresh clone has no corpus: the script says so
    instead of printing zero as if it were a measurement.
    """
    files = sorted(Path(pattern).glob("agent_research_*.json"))
    if not files:
        print(f"\n语料：{pattern} 下没有任务文件（output/ 不进 Git），跳过频率统计。")
        return
    answers = 0
    counts = {phrase: 0 for phrase in PHRASINGS}
    for path in files:
        try:
            answer = json.loads(path.read_text(encoding="utf-8")).get("answer") or ""
        except (OSError, json.JSONDecodeError):
            continue
        if not answer.strip():
            continue
        answers += 1
        for phrase in PHRASINGS:
            if phrase in answer:
                counts[phrase] += 1
    print(f"\n语料：{answers} 份有答案的任务 —— "
          + "，".join(f"{phrase} {counts[phrase]} 份" for phrase in PHRASINGS))


def main() -> int:
    payload = _payload()
    disclosed = facts_from_snapshot(payload, research_as_of=CUTOFF)
    rows, warnings = latest_derived_rows(_statement_rows())
    print(f"disclosed facts={len(disclosed)}  derivation warnings={warnings}")
    for key, row in rows.items():
        if row is None:
            print(f"  {key}: <none>")
            continue
        print(f"  {key}: period={row.fiscal_period} revenue={row.values.get('revenue'):,.0f}")

    print("\n句子 → claim → 判定（只用披露值）")
    print("-" * 78)
    rows_by_sentence = {}
    for sentence in SENTENCES:
        claims = extract_claims_rules(_sentences(sentence)).claims
        if not claims:
            print(f"  [无 claim] {sentence}")
            continue
        for claim in claims:
            verdict = _classify(claim, disclosed)
            described = (
                f"metric={claim.metric} period={claim.period} "
                f"value={claim.value} growth={claim.growth}"
            )
            print(f"  {described:<58} -> {', '.join(verdict)}\n      «{sentence}»")
            rows_by_sentence[sentence] = claim

    print("\n对照：把 TTM 行按同名同期间塞进事实库会发生什么")
    print("-" * 78)
    ttm_row = rows["ttm"]
    derived = [
        SnapshotFact(
            metric="revenue", normalized_fact_id="fact_MEASURED_ttm_revenue_20259M",
            value=ttm_row.values["revenue"], period_key=ttm_row.fiscal_period,
            document_id="measure", source_unit="CNY", available_at=CUTOFF,
        )
    ] if ttm_row else []
    same_period = [f for f in disclosed if f.period_key == "20259M" and f.metric == "revenue"]
    print(f"  披露 20259M/revenue = {[f.value for f in same_period]}；TTM 20259M/revenue = "
          f"{[f.value for f in derived]}")
    probe = SENTENCES[1]
    claim = rows_by_sentence.get(probe)
    if claim is None:
        print("  （该句在当前规则下不生成 claim，无法对照）")
    else:
        only = _classify(claim, disclosed)
        both = _classify(claim, disclosed + derived)
        print(f"  仅披露值   -> {', '.join(only)}")
        print(f"  披露+TTM  -> {', '.join(both)}   ← 同一 (指标, 期间) 出现第二个候选值后，"
              f"判定就哑了")
    print("\n语料频率（为上面这组探针提供理由）")
    _corpus_counts("output/workbench_tasks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
