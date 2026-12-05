"""Duplicate-row handling in the Tushare normalizer.

Tushare returns the same ``(end_date, report_type)`` more than once for quarterly
balance sheets, and the later duplicate can be *less* complete than the earlier
one.  The rule under test: the later row wins on every field it states, and only
fields it omits are inherited — a duplicate must never erase a value.
"""

from __future__ import annotations

from src.cn.providers.tushare_normalizer import normalize_statements


def _balance_row(**overrides):
    row = {
        "end_date": "20260930",
        "report_type": "1",
        "comp_type": "1",
        "end_type": "3",
        "f_ann_date": "20261031",
        "ann_date": "20261031",
        "total_assets": 300_000_000_000.0,
        "total_liab": 90_000_000_000.0,
        "total_hldr_eqy_exc_min_int": 200_000_000_000.0,
        "total_share": 1_250_081_601.0,
    }
    row.update(overrides)
    return row


def _one_balance(rows):
    statements = normalize_statements({"balance": rows})
    assert len(statements) == 1
    return statements[0]


def test_a_duplicate_row_that_omits_a_field_does_not_erase_it():
    """The 600519 2026Q3 case: the second row states no ``total_share``."""
    complete = _balance_row()
    sparse = _balance_row(total_share=None)

    statement = _one_balance([complete, sparse])

    assert statement.values["total_shares"] == 1_250_081_601.0


def test_a_duplicate_row_that_states_a_value_still_overrides():
    restated = _balance_row(total_share=1_252_270_215.0)

    statement = _one_balance([_balance_row(), restated])

    assert statement.values["total_shares"] == 1_252_270_215.0


def test_a_later_disclosure_is_cut_off_before_it_can_override():
    """Cutoff applies first: a restatement unknown at ``research_as_of`` is dropped."""
    known = _balance_row()
    later = _balance_row(total_share=999.0, f_ann_date="20261115", ann_date="20261115")

    statements = normalize_statements(
        {"balance": [known, later]}, research_as_of="2026-10-31T23:59:59+08:00"
    )

    assert len(statements) == 1
    assert statements[0].values["total_shares"] == 1_250_081_601.0
