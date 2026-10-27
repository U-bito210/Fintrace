"""Evidence ledger for traceable A-share facts and deterministic calculations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Literal, Optional, Tuple

from .domain import FinancialStatement, MarketBar


EvidenceKind = Literal["fact", "calculation"]
Operation = Literal["add", "subtract", "multiply", "divide"]


class EvidenceError(ValueError):
    """An evidence entry is incomplete, duplicated, or internally inconsistent."""


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    kind: EvidenceKind
    symbol: str
    metric: str
    value: float
    currency: str
    unit: str
    fiscal_period: Optional[str]
    period_basis: Optional[str]
    published_at: Optional[str]
    available_at: Optional[str]
    provider: str
    field_path: Optional[str]
    source_url: Optional[str] = None
    input_ids: Tuple[str, ...] = ()
    operation: Optional[Operation] = None


@dataclass(frozen=True)
class LedgerValidation:
    valid: bool
    errors: List[str] = field(default_factory=list)


class EvidenceLedger:
    """Stores every reportable financial fact and the calculation paths between them."""

    def __init__(self, *, snapshot_id: str):
        self.snapshot_id = snapshot_id
        self._records: Dict[str, EvidenceRecord] = {}

    def add_fact(
        self,
        *,
        evidence_id: str,
        symbol: str,
        metric: str,
        value: float,
        currency: str,
        unit: str,
        fiscal_period: Optional[str],
        period_basis: Optional[str],
        published_at: Optional[str],
        available_at: Optional[str],
        provider: str,
        field_path: str,
        source_url: Optional[str] = None,
    ) -> EvidenceRecord:
        return self._add(
            EvidenceRecord(
                evidence_id=evidence_id, kind="fact", symbol=symbol, metric=metric,
                value=float(value), currency=currency, unit=unit, fiscal_period=fiscal_period,
                period_basis=period_basis, published_at=published_at, available_at=available_at,
                provider=provider, field_path=field_path, source_url=source_url,
            )
        )

    def add_calculation(
        self,
        *,
        evidence_id: str,
        symbol: str,
        metric: str,
        value: float,
        currency: str,
        unit: str,
        operation: Operation,
        input_ids: Iterable[str],
        fiscal_period: Optional[str] = None,
        period_basis: Optional[str] = None,
    ) -> EvidenceRecord:
        inputs = tuple(input_ids)
        if len(inputs) < 2:
            raise EvidenceError("A calculation requires at least two evidence inputs.")
        for input_id in inputs:
            if input_id not in self._records:
                raise EvidenceError(f"Calculation input does not exist: {input_id}")
        return self._add(
            EvidenceRecord(
                evidence_id=evidence_id, kind="calculation", symbol=symbol, metric=metric,
                value=float(value), currency=currency, unit=unit, fiscal_period=fiscal_period,
                period_basis=period_basis, published_at=None, available_at=None,
                provider="fintrace_calculator", field_path=None, input_ids=inputs, operation=operation,
            )
        )

    def _add(self, record: EvidenceRecord) -> EvidenceRecord:
        if record.evidence_id in self._records:
            raise EvidenceError(f"Duplicate evidence ID: {record.evidence_id}")
        self._records[record.evidence_id] = record
        return record

    def get(self, evidence_id: str) -> EvidenceRecord:
        return self._records[evidence_id]

    def records(self) -> List[EvidenceRecord]:
        return list(self._records.values())

    def add_statement_facts(self, *, symbol: str, statement: FinancialStatement, provider: str) -> List[EvidenceRecord]:
        # Skip statements whose fiscal_period is not a supported engine tag.
        # Such rows have unparseable ``YYYYUNKNOWN`` placeholders that would
        # produce colliding evidence IDs and break deduplication.
        if not __import__("src.cn.periods", fromlist=["supports_period_engine"]).supports_period_engine(
            getattr(statement, "fiscal_period", None)
        ):
            return []
        created = []
        for metric, value in statement.values.items():
            if value is None:
                continue
            evidence_id = f"fact_{symbol.replace('.', '_')}_{metric}_{statement.fiscal_period}"
            created.append(self.add_fact(
                evidence_id=evidence_id, symbol=symbol, metric=metric, value=value,
                currency=statement.currency, unit=statement.unit, fiscal_period=statement.fiscal_period,
                period_basis=statement.period_basis, published_at=statement.published_at,
                available_at=statement.available_at, provider=provider,
                field_path=f"statements.{statement.statement_type}.{statement.fiscal_period}.{metric}",
                source_url=statement.source_url,
            ))
        return created

    def add_derived_periods(
        self,
        *,
        symbol: str,
        rows: Iterable[Any],
        currency: str = "CNY",
        unit: str = "CNY",
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        """Mint re-derivable calculation records for engine-derived period rows.

        ``rows`` are ``DerivedPeriod`` objects, duck-typed so this module never
        imports the period engine. Each row's ``source_periods`` names the
        disclosed statements the engine combined, so every value can be
        recomputed from ``fact_…`` records already present in this ledger:

        * one source period — an FY row is its own TTM; the disclosed fact *is*
          the value, so no calculation record is minted.
        * two source periods — ``subtract``: a single quarter is the cumulative
          filing minus the prior one.
        * three source periods — TTM = current + previous FY − previous same.
          The ledger's ``subtract`` is first-minus-rest, so the leading addition
          has to be materialised as its own subtotal first.

        IDs match ``src/cn/report.py:100-112`` exactly, so one quantity has one
        evidence ID whichever path produced it. A value whose inputs are missing
        is skipped with a declared reason; it is never guessed.
        """
        created: List[Dict[str, Any]] = []
        warnings: List[str] = []
        flat = str(symbol).replace(".", "_")
        for row in rows:
            sources = tuple(row.source_periods)
            basis_tag = "ttm" if row.period_basis == "TTM" else "sq"
            for metric, value in row.values.items():
                if value is None:
                    continue
                fact_ids = [f"fact_{flat}_{metric}_{period}" for period in sources]
                missing = [item for item in fact_ids if item not in self._records]
                if missing:
                    warnings.append(f"derived_skipped:{metric}:{row.fiscal_period}")
                    continue
                if len(fact_ids) == 1:
                    created.append({
                        "metric": metric, "value": float(value),
                        "fiscal_period": row.fiscal_period, "period_basis": row.period_basis,
                        "calculation_id": None, "value_evidence_id": fact_ids[0],
                        "input_ids": [fact_ids[0]], "source_periods": list(sources),
                    })
                    continue
                calculation_id = f"calc_{basis_tag}_{metric}_{row.fiscal_period}"
                input_ids = list(fact_ids)
                if len(fact_ids) == 3:
                    subtotal_id = f"calc_{basis_tag}_{metric}_subtotal_{row.fiscal_period}"
                    subtotal = self._records[fact_ids[0]].value + self._records[fact_ids[1]].value
                    self._ensure_derived_calculation(
                        evidence_id=subtotal_id, symbol=symbol, metric=f"{metric}_{basis_tag}_subtotal",
                        value=subtotal, currency=currency, unit=unit, operation="add",
                        input_ids=fact_ids[:2], fiscal_period=row.fiscal_period,
                        period_basis=row.period_basis, warnings=warnings,
                    )
                    input_ids = [subtotal_id, fact_ids[2]]
                self._ensure_derived_calculation(
                    evidence_id=calculation_id, symbol=symbol, metric=f"{metric}_{basis_tag}",
                    value=float(value), currency=currency, unit=unit,
                    operation="subtract", input_ids=input_ids,
                    fiscal_period=row.fiscal_period, period_basis=row.period_basis,
                    warnings=warnings,
                )
                created.append({
                    "metric": metric, "value": float(value),
                    "fiscal_period": row.fiscal_period, "period_basis": row.period_basis,
                    "calculation_id": calculation_id, "value_evidence_id": calculation_id,
                    "input_ids": input_ids, "source_periods": list(sources),
                })
        return created, warnings

    def add_growth_calculations(
        self,
        *,
        symbol: str,
        rows: Iterable[Any],
        currency: str = "CNY",
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        """Mint the two records behind a year-over-year ratio.

        ``rows`` come from :func:`src.cn.periods.latest_growth_rows`; each carries
        ``source_periods = (current, previous)`` and a fraction per metric. The chain
        is deliberately two records deep — ``subtract`` then ``divide`` — because the
        ledger validates a calculation by recomputing it, and ``divide`` has to point
        at an input that exists:

        * ``calc_delta_{tag}_{metric}_{period}`` — current minus previous.
        * ``calc_{tag}_{metric}_{period}`` — that delta over the previous value, in
          ``ratio`` units. A percent is only ever a display number, since a stored
          percent would need a multiplication by 100 and no evidence record holds
          ``100``.

        A row whose inputs are not in the ledger is skipped with a declared reason.
        """
        created: List[Dict[str, Any]] = []
        warnings: List[str] = []
        flat = str(symbol).replace(".", "_")
        for row in rows:
            if row.period_basis != "YOY":
                # Only as-filed comparisons are minted: a TTM-over-TTM ratio would
                # have to divide by another calculation, not by a disclosed fact.
                warnings.append(f"growth_basis_unsupported:{row.period_basis}")
                continue
            current_period, previous_period = row.source_periods[0], row.source_periods[1]
            tag = "yoy"
            for metric, fraction in row.values.items():
                if fraction is None:
                    continue
                current_id = f"fact_{flat}_{metric}_{current_period}"
                previous_id = f"fact_{flat}_{metric}_{previous_period}"
                if current_id not in self._records or previous_id not in self._records:
                    warnings.append(f"derived_skipped:{metric}:{row.fiscal_period}")
                    continue
                if not self._records[previous_id].value:
                    warnings.append(f"growth_zero_base:{metric}:{row.fiscal_period}")
                    continue
                delta_id = f"calc_delta_{tag}_{metric}_{row.fiscal_period}"
                delta = (self._records[current_id].value - self._records[previous_id].value)
                self._ensure_derived_calculation(
                    evidence_id=delta_id, symbol=symbol, metric=f"{metric}_{tag}_delta",
                    value=delta, currency=currency, unit="CNY", operation="subtract",
                    input_ids=[current_id, previous_id], fiscal_period=row.fiscal_period,
                    period_basis=row.period_basis, warnings=warnings,
                )
                ratio_id = f"calc_{tag}_{metric}_{row.fiscal_period}"
                self._ensure_derived_calculation(
                    evidence_id=ratio_id, symbol=symbol, metric=f"{metric}_{tag}",
                    value=float(fraction), currency=currency, unit="ratio", operation="divide",
                    input_ids=[delta_id, previous_id], fiscal_period=row.fiscal_period,
                    period_basis=row.period_basis, warnings=warnings,
                )
                created.append({
                    "metric": metric, "growth": float(fraction),
                    "growth_percent": round(float(fraction) * 100.0, 4),
                    "fiscal_period": row.fiscal_period, "period_basis": row.period_basis,
                    "calculation_id": ratio_id, "delta_id": delta_id,
                    "input_ids": [delta_id, previous_id],
                    "source_periods": [current_period, previous_period],
                })
        return created, warnings

    def _ensure_derived_calculation(
        self, *, evidence_id: str, symbol: str, metric: str, value: float,
        currency: str, unit: str, operation: Operation, input_ids: Iterable[str],
        fiscal_period: Optional[str], period_basis: Optional[str], warnings: List[str],
    ) -> None:
        """Add the record, or reuse an identical one already in the ledger.

        A same-ID-different-value collision is reported, not overwritten: two
        derivations of one quantity must agree, and silently replacing the first
        would hide the disagreement.
        """
        existing = self._records.get(evidence_id)
        if existing is not None:
            if abs(existing.value - value) <= 1e-9 * max(1.0, abs(value)):
                return
            warnings.append(f"derived_conflict:{evidence_id}")
            return
        self.add_calculation(
            evidence_id=evidence_id, symbol=str(symbol), metric=metric, value=value,
            currency=currency, unit=unit, operation=operation, input_ids=input_ids,
            fiscal_period=fiscal_period, period_basis=period_basis,
        )

    def add_market_bar_facts(self, *, symbol: str, bar: MarketBar, provider: str) -> List[EvidenceRecord]:
        if bar.adjustment != "RAW":
            raise EvidenceError("Only RAW prices may enter valuation evidence.")
        return [self.add_fact(
            evidence_id=f"fact_{symbol.replace('.', '_')}_close_{bar.trade_date}_RAW",
            symbol=symbol, metric="close", value=bar.close, currency="CNY", unit="CNY/share",
            fiscal_period=None, period_basis="RAW", published_at=bar.trade_date + "T15:00:00+08:00",
            available_at=bar.trade_date + "T15:00:00+08:00", provider=provider,
            field_path=f"bars.{bar.trade_date}.close",
        )]

    def validate(self, *, research_as_of: str, tolerance: float = 1e-9) -> LedgerValidation:
        errors: List[str] = []
        for record in self._records.values():
            if record.kind == "fact" and record.available_at and record.available_at > research_as_of:
                errors.append(f"future_fact:{record.evidence_id}")
            if record.kind == "calculation":
                try:
                    expected = self._recalculate(record)
                except EvidenceError as exc:
                    errors.append(f"invalid_calculation:{record.evidence_id}:{exc}")
                    continue
                # Financial values can be on the order of trillions.  Use a
                # relative tolerance so harmless IEEE-754 rounding does not
                # turn an otherwise identical multiplication into a false
                # validation failure.
                if abs(expected - record.value) > tolerance * max(1.0, abs(expected)):
                    errors.append(f"calculation_mismatch:{record.evidence_id}")
        return LedgerValidation(valid=not errors, errors=errors)

    def _recalculate(self, record: EvidenceRecord) -> float:
        values = [self._records[input_id].value for input_id in record.input_ids]
        if record.operation == "add":
            return sum(values)
        if record.operation == "subtract":
            return values[0] - sum(values[1:])
        if record.operation == "multiply":
            result = 1.0
            for value in values:
                result *= value
            return result
        if record.operation == "divide":
            result = values[0]
            for value in values[1:]:
                if value == 0:
                    raise EvidenceError("division_by_zero")
                result /= value
            return result
        raise EvidenceError("missing_or_unknown_operation")

    def to_dict(self) -> Dict[str, object]:
        return {"snapshot_id": self.snapshot_id, "records": [asdict(record) for record in self.records()]}
