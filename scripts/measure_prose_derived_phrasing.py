#!/usr/bin/env python3
"""Measure how the deterministic claim extractor reads derived-period prose.

Why this exists: ``answer_audit`` compares prose figures against statement values,
so the fact base has to know what a TTM figure *is* before it can judge one.  v3.10
measured the trap: feeding the engine's TTM row in under the same ``(metric, period)``
pair makes an audit match stop meaning anything — a fabricated number passes, which
is worse than the false positive it cures.  v3.12 fixed it by carrying the window on
both sides (``DraftClaim.period_basis`` and ``SnapshotFact.period_basis``).

The script answers four questions on repo-only content, no network and no
``data/`` directory:

1. Which Chinese phrasings yield a claim at all, and with what metric/period/window?
2. Against disclosed facts only, what does the checker conclude?
3. What changes when the TTM row joins the base *with* its window — and what changes
   if it is keyed without one (the v3.10 trap, kept here as a live control)?
4. How often does the corpus use each phrasing at all?

Usage::

    python scripts/measure_prose_derived_phrasing.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from src.cn.checker import answer_audit, extractor, rule_extractor  # noqa: E402
from src.cn.checker.answer_audit import (  # noqa: E402
    AUDIT_STATUS,
    SnapshotFact,
    derived_ttm_facts,
    facts_from_snapshot,
)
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


#: The control sentence for the widening: 15,000 亿元 *is* the correct TTM here
#: (1,200 + 1,000 − 700), but this wording names no window, so it claims the
#: as-filed nine-month figure — and the as-filed nine-month figure is 12,000 亿元.
PROBE_AS_FILED_BORROW = "2025年前三季度营业收入为15,000.00亿元。"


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


#: Where a real run keeps its material. Neither directory is in Git, so the corpus
#: section below declares a skip on a fresh clone rather than printing zeros.
TASK_DIR = "output/workbench_tasks"
SNAPSHOT_DIR = "data/snapshots/cn"


def _audit_without_windows(answer: str, payload: dict, as_of: str) -> dict:
    """Re-run the audit the way v3.10 behaved: no window rows, no window on claims.

    Both halves have to be switched off together to be a real before-state, and both
    are restored in ``finally`` — a measurement harness must not be able to leave the
    process patched.
    """
    saved = (
        answer_audit.derived_ttm_facts,
        rule_extractor.period_basis_in_text,
        extractor.period_basis_in_text,
    )
    try:
        answer_audit.derived_ttm_facts = lambda *a, **k: ([], [])
        rule_extractor.period_basis_in_text = lambda text: None
        extractor.period_basis_in_text = lambda text: None
        return answer_audit.audit_answer(
            answer, snapshot_payload=payload, research_as_of=as_of
        )
    finally:
        (answer_audit.derived_ttm_facts,
         rule_extractor.period_basis_in_text,
         extractor.period_basis_in_text) = saved


def _corpus_audit() -> None:
    """量窗口层在真实答案上的净效果：哪些 ``numeric_error`` 消失了，怎么消失的。

    一条消失的错误有两种完全不相同的含义 —— 句子被**核验通过**了（原本是正确的派生
    值被误判），或者只是变成**无法核验**（不再猜，但也没证明）。把两者混成一个「误报
    减少 N 条」就是过度声称，所以这里分开计数，并把仍未消失的错误也报出来。
    """
    tasks = sorted(Path(TASK_DIR).glob("agent_research_*.json"))
    if not tasks:
        print(f"\n真实语料：{TASK_DIR} 不存在（output/ 不进 Git），跳过前后对照。")
        return
    audited = skipped_missing = truncated = 0
    before_total = after_total = 0
    # Keyed by (snapshot, figure): ``Finding.original`` is the figure as written, and
    # the same figure can be a correct TTM in one answer and a fabrication in another.
    before_map: dict = {}
    after_map: dict = {}
    after_leftover: dict = {}
    for path in tasks:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        snapshot_id = str(record.get("snapshot_id") or "")
        answer = str(record.get("answer") or "")
        if record.get("status") != "succeeded" or not snapshot_id or not answer.strip():
            continue
        blob = Path(SNAPSHOT_DIR) / f"{snapshot_id}.json"
        if not blob.exists():
            skipped_missing += 1
            continue
        try:
            payload = json.loads(blob.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            skipped_missing += 1
            continue
        as_of = str(record.get("research_as_of") or "")
        after = answer_audit.audit_answer(answer, snapshot_payload=payload, research_as_of=as_of)
        before = _audit_without_windows(answer, payload, as_of)
        if before["status"] != AUDIT_STATUS or after["status"] != AUDIT_STATUS:
            continue
        audited += 1
        truncated += 1 if after.get("findings_truncated") else 0
        before_total += before["error_findings"]
        after_total += after["error_findings"]
        for item in before["findings"]:
            if item["check_type"] == "numeric_error":
                before_map[(snapshot_id, item["original"])] = item["expected"]
        for item in after["findings"]:
            after_leftover.setdefault((snapshot_id, item["original"]), []).append(
                f"{item['check_type']}:{item['expected']}"
            )
            if item["check_type"] == "numeric_error":
                after_map[(snapshot_id, item["original"])] = item["expected"]
    gone = [key for key in before_map if key not in after_map]
    remained = len(before_map) - len(gone)
    # Every stored finding for one figure carries its own check_type, so a sentence
    # whose numeric error is gone can still be sitting on a period/scope/unit error —
    # that is not a vindication. Classify from the check types, not from the count.
    verdicts = {"verified": 0, "unverifiable": 0, "still_wrong_just_differently": 0}
    samples = []
    for key in gone:
        snapshot_id, figure = key
        kinds = {row.split(":", 1)[0] for row in after_leftover.get(key, [])}
        if not kinds:
            verdicts["verified"] += 1
            kind = "核验通过（无任何 finding）"
        elif kinds <= {"missing_citation"}:
            verdicts["verified"] += 1
            kind = "数值判定通过，仅剩「未给来源」提示"
        elif "numeric_error" in kinds or "period_error" in kinds or "unit_error" in kinds \
                or "scope_error" in kinds or "revision_superseded" in kinds:
            verdicts["still_wrong_just_differently"] += 1
            kind = f"仍判错，只是换了类别：{'/'.join(sorted(kinds))}"
        else:
            verdicts["unverifiable"] += 1
            kind = f"转为无法核验/其他：{'/'.join(sorted(kinds))}"
        if len(samples) < 6:
            samples.append((snapshot_id, figure, kind))
    print(f"\n真实语料前后对照（{audited} 份可重放的答案；快照缺失 {skipped_missing} 份；"
          f"findings 被截断 {truncated} 份）")
    print("-" * 78)
    print(f"  error_findings 合计：窗口层关闭 {before_total} → 打开 {after_total}")
    print(f"  曾判 numeric_error 的 (快照, 数字) 组合：{len(before_map)}；"
          f"打开窗口层后不再判 numeric_error {len(gone)} 个，仍判 {remained} 个")
    print(f"  不再判 numeric_error 的 {len(gone)} 个的去向：数值判定通过 {verdicts['verified']} / "
          f"转为无法核验或其他提示 {verdicts['unverifiable']} / "
          f"换了类别仍判错 {verdicts['still_wrong_just_differently']}")
    print("  注意：只有「数值判定通过」是误报被消除；「无法核验」没有证明那个数字；"
          "「仍判错」说明窗口层没有把错误数字放过去。")
    for snapshot_id, figure, kind in samples:
        print(f"    例：{snapshot_id} 的 {figure} → {kind}")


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
    for sentence in SENTENCES:
        claims = extract_claims_rules(_sentences(sentence)).claims
        if not claims:
            print(f"  [无 claim] {sentence}")
            continue
        for claim in claims:
            verdict = _classify(claim, disclosed)
            described = (
                f"metric={claim.metric} period={claim.period} basis={claim.period_basis} "
                f"value={claim.value} growth={claim.growth}"
            )
            print(f"  {described:<78} -> {', '.join(verdict)}\n      «{sentence}»")

    print("\n对照：TTM 行进事实库的三种做法")
    print("-" * 78)
    ttm_row = rows["ttm"]
    shipped, ship_warnings = derived_ttm_facts(payload, research_as_of=CUTOFF)
    unsafe = [
        SnapshotFact(
            metric="revenue", normalized_fact_id="fact_MEASURED_ttm_revenue_20259M",
            value=ttm_row.values["revenue"], period_key=ttm_row.fiscal_period,
            document_id="measure", source_unit="CNY", available_at=CUTOFF,
        )
    ] if ttm_row else []
    same_period = [f for f in disclosed if f.period_key == "20259M" and f.metric == "revenue"]
    print(f"  披露 20259M/revenue = {[f.value for f in same_period]}；TTM 20259M/revenue = "
          f"{[ttm_row.values['revenue']] if ttm_row else []}")
    print(f"  带口径的 TTM 行数={len(shipped)}（derived_ttm_facts 全量），warnings={ship_warnings}")
    bases = (
        ("仅披露值", disclosed),
        ("披露+带口径 TTM（v3.12）", disclosed + shipped),
        ("披露+不带口径 TTM（v3.10 陷阱）", disclosed + unsafe),
    )
    probes = (
        ("TTM 句（正确的派生值 15,000 亿）", SENTENCES[1]),
        ("无口径句借用同一个 15,000 亿", PROBE_AS_FILED_BORROW),
    )
    for label, base in bases:
        for title, sentence in probes:
            claims = extract_claims_rules(_sentences(sentence)).claims
            if not claims:
                print(f"    {label:<34} {title:<28} -> 无 claim")
                continue
            verdict = _classify(claims[0], base)
            print(f"    {label:<34} {title:<28} -> {', '.join(verdict)}")
    print("    读法一（正确的 TTM 句）：仅披露值那一栏是「无法核验」。这就是 v3.12 的第二个变化："
          "claim 带上口径后，事实库没有该口径的行**不再被拿来判错**（v3.10 记录的是 numeric_error，"
          "即拿年度披露去否掉一个 TTM 数字）；带口径的 TTM 行进库后，数值判定通过，只剩引用缺失的 warning。")
    print("    读法二（无口径句借用同一个 15,000 亿）：带口径那一栏仍是 numeric_error；"
          "不带口径那一栏只剩 warning —— 判定哑了，这就是 v3.10 测出的假通过。")
    print("\n语料频率（为上面这组探针提供理由）")
    _corpus_counts("output/workbench_tasks")
    print("\n真实答案前后对照")
    _corpus_audit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
