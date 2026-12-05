"""Deterministic A-share financial-period conversion.

Income-statement and cash-flow values in H1/9M/FY reports are usually
year-to-date cumulative amounts.  This module derives single quarters and TTM
only when every required input period is present; it never invents a number.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Iterable, List, Literal, Optional, Tuple

from .domain import FinancialStatement


#: Tags a *filing* reports: A-share flow statements are cumulative or annual, and
#: those are the only rows the engine may be handed.
_CUMULATIVE_KINDS = ("Q1", "H1", "9M", "FY")
#: Tags this module can produce *and* order: ``derive_single_quarters`` emits
#: ``YYYYQ2``/``Q3``/``Q4``, so a derived row's own tag is representable even though
#: no filing carries it.
#: ``YYYYQ1`` — the first quarter, which is both a single quarter and what a 一季报
#: discloses as a standalone cumulative statement. Ordered first so the ordinary
#: within-year sequence stays monotonic without a special case.
_PERIOD_KINDS = ("Q1", "Q2", "Q3", "Q4", "H1", "9M", "FY")
_REPRESENTABLE = re.compile(
    r"^(?P<year>\d{4})(?P<kind>" + "|".join(_PERIOD_KINDS) + r")$"
)
_INPUT = re.compile(
    r"^(?P<year>\d{4})(?P<kind>" + "|".join(_CUMULATIVE_KINDS) + r")$"
)
_FLOW_TYPES = {"income", "cashflow"}


def supports_period_engine(fiscal_period: str | None) -> bool:
    """Return ``True`` iff the tag is a *statement input* the engine may be handed.

    Only cumulative filings count (Q1/H1/9M/FY): a single quarter is something this
    module **produces**, never something a filing discloses, so feeding ``"2025Q2"``
    in as an input row would let a derived value become a derivation input and
    difference it a second time.

    Snapshots occasionally carry a placeholder like ``"2026UNKNOWN"`` when a
    provider omitted ``end_type`` for a recent IPO filing; the engine itself
    rejects those with :class:`PeriodEngineError`.  Callers that materialise
    snapshots should filter through this predicate instead of catching the
    exception downstream — dropping the noisy row keeps TTM derivations
    deterministic and the page renderable.
    """
    return bool(fiscal_period) and bool(_INPUT.fullmatch(str(fiscal_period)))


def is_period_tag(fiscal_period: object) -> bool:
    """Whether a tag is representable here at all, input **or derived**.

    The distinction matters because ``derive_single_quarters`` hands back ``2025Q2``
    and every consumer that orders or keys those rows needs the wider vocabulary:
    without it ``period_sort_key`` fell through to ``(0, 0, text)`` for a derived tag,
    i.e. earlier than any real fiscal year — the shape v3.9 measured when sorting by
    ``fiscal_period`` pinned the "newest" quarter to Q1. :func:`newest_row` is not
    exposed to it (it orders by the filings a row consumed), but a prose audit that
    cannot name the period cannot judge a sentence about it either. Do not use this
    where a *filing* row is required — that is :func:`supports_period_engine`.
    """
    return bool(_REPRESENTABLE.fullmatch(str(fiscal_period or "").strip()))


def period_sort_key(fiscal_period: object) -> Tuple[int, int, str]:
    """Order supported periods chronologically within each fiscal year."""
    text = str(fiscal_period or "")
    for index, kind in enumerate(_PERIOD_KINDS):
        if text.endswith(kind):
            year = text[: -len(kind)]
            if year.isdigit():
                return int(year), index, text
    return 0, 0, text


class PeriodEngineError(ValueError):
    """Input periods are unsuitable for a deterministic conversion."""


@dataclass(frozen=True)
class DerivedPeriod:
    statement_type: Literal["income", "cashflow"]
    fiscal_period: str
    period_basis: str
    values: Dict[str, Optional[float]]
    source_periods: Tuple[str, ...]


def _parse_period(fiscal_period: str) -> Tuple[int, str]:
    """Parse a *statement input* tag. Derived rows are built, never parsed back in."""
    match = _INPUT.fullmatch(fiscal_period)
    if not match:
        raise PeriodEngineError(f"Unsupported fiscal period '{fiscal_period}'.")
    return int(match.group("year")), match.group("kind")


def _subtract(left: Dict[str, Optional[float]], right: Dict[str, Optional[float]]) -> Dict[str, Optional[float]]:
    return {
        key: (None if left.get(key) is None or right.get(key) is None else left[key] - right[key])
        for key in sorted(set(left) | set(right))
    }


def _add_subtract(
    current: Dict[str, Optional[float]],
    previous_fy: Dict[str, Optional[float]],
    previous_same_period: Dict[str, Optional[float]],
) -> Dict[str, Optional[float]]:
    return {
        key: (
            None
            if current.get(key) is None or previous_fy.get(key) is None or previous_same_period.get(key) is None
            else current[key] + previous_fy[key] - previous_same_period[key]
        )
        for key in sorted(set(current) | set(previous_fy) | set(previous_same_period))
    }


class FinancialPeriodEngine:
    """Converts cumulative A-share flow statements into comparable periods."""

    @staticmethod
    def _index(records: Iterable[FinancialStatement], statement_type: str) -> Dict[Tuple[int, str], FinancialStatement]:
        indexed: Dict[Tuple[int, str], FinancialStatement] = {}
        for record in records:
            if record.statement_type != statement_type:
                continue
            year, kind = _parse_period(record.fiscal_period)
            if (year, kind) in indexed:
                raise PeriodEngineError(f"Duplicate {statement_type} record for {record.fiscal_period}.")
            indexed[(year, kind)] = record
        return indexed

    @classmethod
    def derive_single_quarters(
        cls, records: Iterable[FinancialStatement], statement_type: Literal["income", "cashflow"]
    ) -> List[DerivedPeriod]:
        if statement_type not in _FLOW_TYPES:
            raise PeriodEngineError("Balance-sheet records are stock values and cannot be differenced.")
        indexed = cls._index(records, statement_type)
        results: List[DerivedPeriod] = []
        for year in sorted({year for year, _ in indexed}):
            q1 = indexed.get((year, "Q1"))
            h1 = indexed.get((year, "H1"))
            nine_month = indexed.get((year, "9M"))
            fy = indexed.get((year, "FY"))
            if q1:
                results.append(DerivedPeriod(statement_type, f"{year}Q1", "SINGLE_QUARTER", q1.values, (q1.fiscal_period,)))
            if h1 and q1:
                results.append(DerivedPeriod(statement_type, f"{year}Q2", "SINGLE_QUARTER", _subtract(h1.values, q1.values), (h1.fiscal_period, q1.fiscal_period)))
            if nine_month and h1:
                results.append(DerivedPeriod(statement_type, f"{year}Q3", "SINGLE_QUARTER", _subtract(nine_month.values, h1.values), (nine_month.fiscal_period, h1.fiscal_period)))
            if fy and nine_month:
                results.append(DerivedPeriod(statement_type, f"{year}Q4", "SINGLE_QUARTER", _subtract(fy.values, nine_month.values), (fy.fiscal_period, nine_month.fiscal_period)))
        return results

    @classmethod
    def derive_ttm(
        cls, records: Iterable[FinancialStatement], statement_type: Literal["income", "cashflow"]
    ) -> List[DerivedPeriod]:
        if statement_type not in _FLOW_TYPES:
            raise PeriodEngineError("Balance-sheet records have no TTM conversion.")
        indexed = cls._index(records, statement_type)
        results: List[DerivedPeriod] = []
        for (year, kind), current in sorted(indexed.items()):
            if kind == "FY":
                results.append(DerivedPeriod(statement_type, f"{year}FY", "TTM", current.values, (current.fiscal_period,)))
                continue
            previous_fy = indexed.get((year - 1, "FY"))
            previous_same = indexed.get((year - 1, kind))
            if previous_fy and previous_same:
                results.append(
                    DerivedPeriod(
                        statement_type,
                        f"{year}{kind}",
                        "TTM",
                        _add_subtract(current.values, previous_fy.values, previous_same.values),
                        (current.fiscal_period, previous_fy.fiscal_period, previous_same.fiscal_period),
                    )
                )
        return results


def newest_row(rows: List[DerivedPeriod]) -> Optional[DerivedPeriod]:
    """Newest row by the newest filing it consumed, not by its own tag.

    ``period_sort_key`` used to understand as-filed tags (Q1/H1/9M/FY) only: a derived
    Q2/Q3/Q4 label came back as ``(0, 0, …)`` and would never win, so sorting on
    ``fiscal_period`` silently pinned the newest quarter to Q1 (measured in v3.9).
    The tag vocabulary has since been widened — and this rule stays, because a derived
    row is only as current as its **newest input**, which is a property of the filings
    it consumed, not of the label on it.
    """
    if not rows:
        return None
    return max(rows, key=lambda row: max(period_sort_key(item) for item in row.source_periods))


def latest_derived_rows(
    statements: Iterable[FinancialStatement],
) -> Tuple[Dict[str, Optional[DerivedPeriod]], List[str]]:
    """The latest TTM and the latest single quarter of the income statement.

    Shared by ``get_cn_financials`` and the research gate so that one quantity has
    one definition, and therefore one evidence ID, on both sides of the boundary.
    Income only: balance-sheet rows are stock values and the engine refuses to
    difference them. Rows whose period tag this module cannot parse are filtered
    out instead of being allowed to raise, matching
    :func:`supports_period_engine`'s documented contract.
    """
    income = [
        item for item in statements
        if item.statement_type == "income" and supports_period_engine(item.fiscal_period)
    ]
    rows: Dict[str, Optional[DerivedPeriod]] = {
        "ttm": newest_row(FinancialPeriodEngine.derive_ttm(income, "income")),
        "single_quarter": newest_row(
            FinancialPeriodEngine.derive_single_quarters(income, "income")
        ),
    }
    warnings = [f"derivation_missing:{key}" for key, row in rows.items() if row is None]
    return rows, warnings


def _growth_row(
    statement_type: str, current: FinancialStatement, previous: FinancialStatement, basis: str
) -> Tuple[Optional[DerivedPeriod], List[str]]:
    """``(current − previous) / previous`` per metric, as a fraction — never a percent.

    Written as a subtraction over the divisor on purpose: that is exactly the shape
    the ledger recomputes (a ``subtract`` record divided by the prior fact), so the
    stored ratio and the re-derived ratio are the same float rather than differing
    in the last bits. A percent stays a display concern: storing one would need a
    multiplication by 100, and no evidence record holds ``100``.
    """
    values: Dict[str, Optional[float]] = {}
    warnings: List[str] = []
    for key in sorted(set(current.values or {}) | set(previous.values or {})):
        now = (current.values or {}).get(key)
        before = (previous.values or {}).get(key)
        if now is None or before is None:
            continue
        if not before:
            warnings.append(f"growth_zero_base:{key}:{current.fiscal_period}")
            continue
        values[key] = (now - before) / before
    if not values:
        return None, warnings
    return (
        DerivedPeriod(statement_type, current.fiscal_period, basis, values,
                      (current.fiscal_period, previous.fiscal_period)),
        warnings,
    )


def latest_growth_rows(
    statements: Iterable[FinancialStatement],
) -> Tuple[List[DerivedPeriod], List[str]]:
    """The newest year-over-year comparison the filings can actually support.

    ``YOY`` is an as-filed cumulative period against the same period last year — the
    「前三季度同比增长」 a model would otherwise divide by hand. This is the shared
    definition the tool and the research gate both use, so one ratio has one
    evidence ID on both sides.

    Deliberately **not** here: TTM-over-TTM growth. Its operands are TTM
    *calculations*, not disclosed facts, so minting it means feeding one calculation
    into another — that plumbing does not exist yet, and a ratio built on a guess
    about the operand IDs would validate against the wrong numbers. A missing
    predecessor yields no row; a zero predecessor is dropped with a declared reason
    rather than divided by.
    """
    income = [
        item for item in statements
        if item.statement_type == "income" and supports_period_engine(item.fiscal_period)
    ]
    try:
        indexed = FinancialPeriodEngine._index(income, "income")
    except PeriodEngineError as exc:
        return [], [f"growth_unavailable:{exc}"]

    for current in sorted(income, key=lambda item: period_sort_key(item.fiscal_period), reverse=True):
        year, kind = _parse_period(current.fiscal_period)
        previous = indexed.get((year - 1, kind))
        if previous is None:
            continue
        row, warnings = _growth_row("income", current, previous, "YOY")
        if row is None and not warnings:
            warnings.append("growth_missing:yoy")
        return ([row] if row is not None else []), warnings

    return [], ["growth_missing:yoy"]
