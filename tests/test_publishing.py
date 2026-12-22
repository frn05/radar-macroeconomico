from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from radar.publishing import (
    _annual_hash,
    _calculate_annual,
    _deduplicate,
)


def make_sgs_row(
    code="433",
    reference_date=date(2025, 1, 1),
    value=Decimal("0.50"),
    source_hash="hash",
    extracted_at=None,
    run_id=None,
):
    return (
        code,
        reference_date,
        value,
        source_hash,
        extracted_at or datetime.now(UTC),
        run_id or uuid4(),
    )


def test_annual_ipca_uses_geometric_compound():
    rows = [
        make_sgs_row(
            reference_date=date(2025, month, 1),
            value=Decimal("1.00"),
            source_hash=f"hash-{month}",
        )
        for month in range(1, 13)
    ]

    result = _calculate_annual(rows)

    assert len(result) == 1
    assert result[0][0] == "433"
    assert result[0][1] == 2025
    assert result[0][3] == "geometric_monthly_compound"
    assert result[0][4] == 12

    expected = (Decimal("1.01") ** 12 - 1) * 100
    assert abs(result[0][2] - expected) < Decimal("0.000001")


def test_annual_igpm_uses_geometric_compound():
    rows = [
        make_sgs_row(
            code="189",
            reference_date=date(2025, month, 1),
            value=Decimal("0.80"),
            source_hash=f"igpm-{month}",
        )
        for month in range(1, 13)
    ]

    result = _calculate_annual(rows)

    assert len(result) == 1
    assert result[0][0] == "189"
    assert result[0][3] == "geometric_monthly_compound"
    assert result[0][4] == 12

    expected = (Decimal("1.008") ** 12 - 1) * 100
    assert abs(result[0][2] - expected) < Decimal("0.000001")


def test_incomplete_year_is_not_published():
    rows = [
        make_sgs_row(
            reference_date=date(2025, month, 1),
            value=Decimal("0.50"),
            source_hash=f"hash-{month}",
        )
        for month in range(1, 12)
    ]

    assert _calculate_annual(rows) == []


def test_year_with_duplicate_month_uses_latest_observation():
    rows = [
        make_sgs_row(
            reference_date=date(2025, month, 1),
            value=Decimal("0.50"),
            source_hash=f"hash-{month}",
        )
        for month in range(1, 13)
    ]

    rows.append(
        make_sgs_row(
            reference_date=date(2025, 6, 1),
            value=Decimal("1.00"),
            source_hash="june-latest",
            extracted_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )

    result = _calculate_annual(rows)

    assert len(result) == 1
    assert result[0][4] == 12
    assert result[0][6] == _annual_hash(
        [
            *[f"hash-{month}" for month in range(1, 13) if month != 6],
            "june-latest",
        ]
    )


def test_pib_uses_source_reported_annual_value():
    run_id = uuid4()
    rows = [
        make_sgs_row(
            code="7326",
            reference_date=date(2025, 1, 1),
            value=Decimal("2.30"),
            source_hash="pib-hash",
            run_id=run_id,
        )
    ]

    result = _calculate_annual(rows)

    assert len(result) == 1
    assert result[0][0] == "7326"
    assert result[0][1] == 2025
    assert result[0][2] == Decimal("2.30")
    assert result[0][3] == "source_reported"
    assert result[0][4] == 1
    assert result[0][6] == "pib-hash"
    assert result[0][7] == run_id


def test_annual_hash_is_order_independent():
    first = _annual_hash(["abc", "def", "ghi"])
    second = _annual_hash(["ghi", "abc", "def"])

    assert first == second


def test_deduplicate_keeps_latest_observation():
    old = datetime(2025, 1, 1, tzinfo=UTC)
    new = datetime(2025, 1, 2, tzinfo=UTC)

    rows = [
        ("433", date(2025, 1, 1), Decimal("0.50"), "old", old, uuid4()),
        ("433", date(2025, 1, 1), Decimal("0.60"), "new", new, uuid4()),
    ]

    result = _deduplicate(rows, (0, 1), 4)

    assert len(result) == 1
    assert result[0][2] == Decimal("0.60")
    assert result[0][3] == "new"


def test_deduplicate_preserves_different_keys():
    rows = [
        ("433", date(2025, 1, 1), Decimal("0.50"), "a",
         datetime(2025, 1, 1, tzinfo=UTC), uuid4()),
        ("433", date(2025, 2, 1), Decimal("0.60"), "b",
         datetime(2025, 1, 1, tzinfo=UTC), uuid4()),
    ]

    result = _deduplicate(rows, (0, 1), 4)

    assert len(result) == 2
