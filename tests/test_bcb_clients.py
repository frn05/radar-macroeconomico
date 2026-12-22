from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest

from radar.clients.focus import FocusClient
from radar.clients.sgs import SGSClient


def test_sgs_normalizes_odata_date_and_decimal():
    client = SGSClient()

    raw = [
        {
            "CodigoSerie": 432,
            "Data": "2026-12-17",
            "DataFim": None,
            "Valor": 14.90,
        }
    ]

    with patch.object(client, "fetch_raw", return_value=raw):
        rows = client.fetch(
            432,
            date(2026, 12, 1),
            date(2026, 12, 17),
        )

    assert len(rows) == 1
    assert rows[0]["codigo_serie"] == "432"
    assert rows[0]["data_ref"] == date(2026, 12, 17)
    assert rows[0]["valor"] == Decimal("14.9")
    assert rows[0]["source_payload"] == raw[0]


def test_sgs_rejects_duplicate_dates():
    client = SGSClient()

    raw = [
        {"CodigoSerie": 12, "Data": "2026-12-17", "Valor": 1.0},
        {"CodigoSerie": 12, "Data": "2026-12-17", "Valor": 2.0},
    ]

    with patch.object(client, "fetch_raw", return_value=raw):
        with pytest.raises(ValueError, match="data duplicada"):
            client.fetch(
                12,
                date(2026, 12, 1),
                date(2026, 12, 17),
            )


def test_sgs_rejects_invalid_date_range():
    client = SGSClient()

    with pytest.raises(ValueError, match="data inicial"):
        client.fetch_raw(
            12,
            date(2026, 12, 18),
            date(2026, 12, 17),
        )


def test_sgs_page_size_is_bounded():
    with pytest.raises(ValueError, match="page_size"):
        SGSClient(page_size=50000)


def test_focus_requires_indicator():
    with pytest.raises(ValueError, match="indicador"):
        FocusClient().fetch_annual(
            start_date=date(2026, 1, 1),
            indicators=(),
        )


def test_focus_page_size_is_bounded():
    with pytest.raises(ValueError, match="page_size"):
        FocusClient(page_size=50000)


def test_focus_builds_expected_filter():
    record = {
        "Indicador": "IPCA",
        "Data": "2026-12-17",
        "DataReferencia": "2027",
        "baseCalculo": 0,
    }

    with patch(
        "radar.clients.focus.get_json",
        return_value={"value": [record]},
    ) as mocked:
        rows = FocusClient(page_size=500).fetch_annual(
            start_date=date(2026, 9, 18),
        )

    assert len(rows) == 1

    params = mocked.call_args.kwargs["params"]
    filter_value = params["$filter"]

    assert "Data ge '2026-09-18'" in filter_value
    assert "baseCalculo eq 0" in filter_value
    assert "Indicador eq 'IPCA'" in filter_value
    assert "Indicador eq 'IGP-M'" in filter_value
    assert "Indicador eq 'Selic'" in filter_value
    assert "Indicador eq 'Câmbio'" in filter_value
    assert "Indicador eq 'PIB Total'" in filter_value


def test_focus_deduplicates_records():
    record = {
        "Indicador": "IPCA",
        "Data": "2026-12-17",
        "DataReferencia": "2027",
        "baseCalculo": 0,
    }

    with patch(
        "radar.clients.focus.get_json",
        return_value={"value": [record, record]},
    ):
        rows = FocusClient().fetch_annual(
            start_date=date(2026, 9, 18),
        )

    assert len(rows) == 1
