#!/usr/bin/env python3
"""Measure how the deterministic claim extractor reads derived-period prose.

Why this exists: ``answer_audit`` compares prose figures against statement values,
so the fact base has to know what a derived figure *is* before it can judge one.
v3.10 measured the trap: feeding the engine's TTM row in under the same
``(metric, period)`` pair makes an audit match stop meaning anything — a fabricated
number passes, which is worse than the false positive it cures.  v3.12 fixed it by
carrying the window on both sides (``DraftClaim.period_basis`` and
``SnapshotFact.period_basis``); v3.13 widens the same rule to single quarters, which
no filing reports as a statement row.

The script answers six questions. The first three run on repo-only content — no
network, no ``data/``; the last two replay saved answers and local snapshots and
skip themselves with a stated line when those directories are absent (neither is in
Git):

1. Which Chinese phrasings yield a claim at all, and with what metric/period/window?
2. Against disclosed facts only, what does the checker conclude?
3. What changes when the window rows join the base *with* their window — and what
   changes if they are keyed without one (the v3.10 trap, kept as a live control)?
4. Same on real answers: how many ``numeric_error`` readings the window layer removes,
   and whether each became a verified figure or merely an unverifiable one.
5. How often does the corpus use each phrasing at all?
6. How big and how slow is the window layer on real snapshots — the measurement the
   "keep every derived period, budget nothing" decision rests on.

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
    derived_window_facts,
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
    "2025年第三季度营业收入为5,500.00亿元。",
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


def _no_window_rows(*_args, **_kwargs):
    """The pre-v3.12 window layer, shaped the way ``audit_answer`` unpacks it.

    Returning a bare ``([], [])`` here would raise inside the audit and surface as
    ``audit_failed`` — a control that measures a crash instead of a state.
    """
    return [], [], {
        "window_values": 0, "ttm_periods": 0, "ttm_values": 0,
        "quarter_periods": 0, "quarter_values": 0,
    }


def _audit_without_windows(answer: str, payload: dict, as_of: str) -> dict:
    """Re-run the audit the way it behaved before the window layer: no window rows in
    the base, and no window on any claim.

    Both halves have to be switched off together to be a real before-state — the
    ``period_basis_for_claim`` patch covers the quarter tag *and* the wording table,
    which is exactly the v3.13 state one step back. Both are restored in ``finally``:
    a measurement harness must not be able to leave the process patched.
    """
    saved = (
        answer_audit.derived_window_facts,
        rule_extractor.period_basis_for_claim,
        extractor.period_basis_for_claim,
    )
    try:
        answer_audit.derived_window_facts = _no_window_rows
        rule_extractor.period_basis_for_claim = lambda text, period=None: None
        extractor.period_basis_for_claim = lambda text, period=None: None
        result = answer_audit.audit_answer(
            answer, snapshot_payload=payload, research_as_of=as_of
        )
        # A control has to prove it controlled something: if any claim still carries a
        # window under the patch, this arm is measuring a partly-patched state and the
        # before/after delta means nothing. Counted here rather than assumed.
        drafted = [
            DraftSentence(sentence_id=f"s{index}",
                          document_id=str(payload.get("snapshot_id") or ""),
                          text=item, index=index)
            for index, item in enumerate(split_sentences(answer))
        ]
        leaked = sum(
            1 for claim in extract_claims_rules(drafted).claims
            if claim.period_basis is not None
        )
        return {**result, "control_bases_leaked": leaked}
    finally:
        (answer_audit.derived_window_facts,
         rule_extractor.period_basis_for_claim,
         extractor.period_basis_for_claim) = saved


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
    control_leaks = 0
    claim_total = claim_ttm = claim_quarter = claim_open = 0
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
        control_leaks += before.get("control_bases_leaked", 0)
        drafted = [
            DraftSentence(sentence_id=f"s{index}", document_id=snapshot_id,
                          text=item, index=index)
            for index, item in enumerate(split_sentences(answer))
        ]
        for claim in extract_claims_rules(drafted).claims:
            claim_total += 1
            if claim.period_basis == "TTM":
                claim_ttm += 1
            elif claim.period_basis == "SINGLE_QUARTER":
                claim_quarter += 1
            else:
                claim_open += 1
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
    print(f"\n真实语料前后对照（glob 到 {len(tasks)} 份任务记录；可重放 {audited} 份；"
          f"快照缺失 {skipped_missing} 份；findings 被截断 {truncated} 份）")
    print("-" * 78)
    print("  注意：`output/workbench_tasks/` 会被测试运行写入新记录，所以这一栏的**绝对值**")
    print("  不可跨次复现（本机实测在 24/16 与 26/17 之间摆过）。可引用的是结构：曾判")
    print("  `numeric_error` 的组合里有多少转为「数值判定通过」，以及有多少仍判错。")
    print(f"  这些答案里的 claim：{claim_total} 条 —— 带 TTM 口径 {claim_ttm}，"
          f"带单季口径 {claim_quarter}，不声明口径 {claim_open}。"
          "口径层的读数变化只能来自这几条，别把合计差当成单季的效果。")
    print(f"  关闭侧自查：patch 之后仍带口径的 claim {control_leaks} 条"
          "（必须为 0，否则这一栏测的是半补丁状态，前后差没有含义）")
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


def _scale_over_snapshots() -> None:
    """量窗口层在真实快照上的规模与耗时：它凭什么不做预算。

    这一节是 ``derived_window_facts`` 那句「全部期间都进库」的依据。曾经的版本把单季
    只留最新一期，理由是「全量会有 ~4,000 行」——那个数是估的。实测下来本机快照的利润表
    payload 只带 4 个指标，最坏情况的窗口值数与耗时都远低于估计，预算于是只会把**正确**
    的旧季度读数变成「无法核验」。这里把实测留在仓库里，文档才引得了它。
    """
    directory = Path(SNAPSHOT_DIR)
    if not directory.is_dir():
        print(f"\n窗口层规模：{SNAPSHOT_DIR} 不存在（data/ 不进 Git），跳过。")
        return

    import time

    rows = []
    statement_rows = quarter_keyed_rows = 0
    widest_metrics = 0
    for path in sorted(directory.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        income_metrics: set = set()
        for item in (payload.get("data") or {}).get("statements") or []:
            period = str(item.get("fiscal_period") or "")
            statement_rows += 1
            if period[4:] in ("Q2", "Q3", "Q4"):
                quarter_keyed_rows += 1
            if item.get("statement_type") == "income":
                income_metrics.update((item.get("values") or {}).keys())
        widest_metrics = max(widest_metrics, len(income_metrics))
        disclosed = facts_from_snapshot(payload)
        start = time.perf_counter()
        _facts, warnings, composition = derived_window_facts(payload)
        elapsed_ms = (time.perf_counter() - start) * 1000
        rows.append({
            "snapshot": str(payload.get("snapshot_id") or path.stem),
            "disclosed": len(disclosed),
            "window_values": composition["window_values"],
            "ttm_periods": composition["ttm_periods"],
            "quarter_periods": composition["quarter_periods"],
            "ms": round(elapsed_ms, 2),
            "warnings": len(warnings),
        })

    if not rows:
        print(f"\n窗口层规模：{SNAPSHOT_DIR} 没有可读快照，跳过。")
        return
    worst_values = max(rows, key=lambda item: item["window_values"])
    slowest = max(rows, key=lambda item: item["ms"])
    widest_quarters = max(rows, key=lambda item: item["quarter_periods"])
    widest_disclosed = max(rows, key=lambda item: item["disclosed"])
    print(f"\n窗口层规模（{len(rows)} 份本地快照，逐份调用 derived_window_facts）")
    print("-" * 78)
    print(f"  窗口值数最多：{worst_values['snapshot']} = {worst_values['window_values']} 个"
          f"（TTM {worst_values['ttm_periods']} 期 + 单季 {worst_values['quarter_periods']} 期），"
          f"同一快照披露值 {worst_values['disclosed']} 个")
    print(f"  利润表最多带几个指标：{widest_metrics} 个"
          "—— 「单季全量会有 ~4,000 行」就是按 40 个指标估的，实测不是")
    print(f"  披露值最多：{widest_disclosed['snapshot']} = {widest_disclosed['disclosed']} 个，"
          f"其窗口值 {widest_disclosed['window_values']} 个")
    print(f"  单季期间最多：{widest_quarters['snapshot']} = {widest_quarters['quarter_periods']} 期")
    print(f"  单次调用最慢：{slowest['snapshot']} = {slowest['ms']} ms"
          f"（这个 pass 每份答案只跑一次）")
    print(f"  推导告警合计：{sum(item['warnings'] for item in rows)} 条")
    print(f"  报表行期间标签：{statement_rows} 行里 Q2/Q3/Q4 键 {quarter_keyed_rows} 行"
          "—— 单季只作为差分结果存在，这条是 QUARTER_WINDOW_TAGS 的事实依据")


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

    print("\n对照：窗口行（TTM 与单季）进事实库的三种做法")
    print("-" * 78)
    ttm_row = rows["ttm"]
    shipped, ship_warnings, ship_composition = derived_window_facts(payload, research_as_of=CUTOFF)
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
    print(f"  带口径的窗口值数={len(shipped)}（"
          f"TTM {ship_composition['ttm_periods']} 期 / 单季 {ship_composition['quarter_periods']} 期），"
          f"warnings={ship_warnings}")
    bases = (
        ("仅披露值", disclosed),
        ("披露+带口径窗口（v3.12/v3.13）", disclosed + shipped),
        ("披露+不带口径 TTM（v3.10 陷阱）", disclosed + unsafe),
    )
    probes = (
        ("TTM 句（正确的派生值 15,000 亿）", SENTENCES[1]),
        ("无口径句借用同一个 15,000 亿", PROBE_AS_FILED_BORROW),
        ("单季句（正确差分 5,500 亿）", SENTENCES[5]),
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
    print("    读法三（单季句 5,500 亿）：这一期没有任何报表印它，只有差分行能回答。"
          "单季标签可表示之前，它被判成期间错配（句子落到 2025FY，数字对上年度披露）；"
          "现在带口径那一栏数值判定通过，而「仅披露值」那一栏读到的是无法核验，不是错数。")
    print("\n语料频率（为上面这组探针提供理由）")
    _corpus_counts("output/workbench_tasks")
    print("\n真实答案前后对照")
    _corpus_audit()
    _scale_over_snapshots()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
