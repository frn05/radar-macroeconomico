from datetime import date
from decimal import Decimal

import pytest

from radar.normalization import normalize_focus_rows, normalize_sgs_rows


def test_normalizes_focus_real_api_format():
    raw = {
        "Indicador": "IPCA",
        "IndicadorDetalhe": None,
        "Data": "2026-12-10",
        "DataReferencia": "2026",
        "Media": 5.1767,
        "Mediana": 5.1925,
        "DesvioPadrao": 0.1339,
        "Minimo": 4.7481,
        "Maximo": 5.5064,
        "numeroRespondentes": 144,
        "baseCalculo": 0,
    }

    rows = normalize_focus_rows([raw])

    assert len(rows) == 1
    assert rows[0].indicador == "IPCA"
    assert rows[0].data_pesquisa == date(2026, 12, 10)
    assert rows[0].data_referencia_ano == 2026
    assert rows[0].base_calculo == 0
    assert rows[0].media == Decimal("5.176700")
    assert rows[0].mediana == Decimal("5.192500")
    assert rows[0].desvio_padrao == Decimal("0.133900")
    assert rows[0].minimo == Decimal("4.748100")
    assert rows[0].maximo == Decimal("5.506400")
    assert rows[0].numero_respondentes == 144
    assert rows[0].source_payload == raw
    assert len(rows[0].source_hash) == 64


def test_focus_preserves_null_statistics():
    raw = {
        "Indicador": "IPCA",
        "Data": "2026-12-10",
        "DataReferencia": "2027",
        "Media": None,
        "Mediana": None,
        "DesvioPadrao": None,
        "Minimo": None,
        "Maximo": None,
        "numeroRespondentes": None,
        "baseCalculo": 0,
    }

    row = normalize_focus_rows([raw])[0]

    assert row.media is None
    assert row.mediana is None
    assert row.desvio_padrao is None
    assert row.numero_respondentes is None


def test_focus_hash_changes_when_source_payload_changes():
    first = {
        "Indicador": "IPCA",
        "Data": "2026-12-10",
        "DataReferencia": "2027",
        "Media": 4.5,
        "baseCalculo": 0,
    }
    second = first | {"Media": 4.6}

    row_a = normalize_focus_rows([first])[0]
    row_b = normalize_focus_rows([second])[0]

    assert row_a.source_hash != row_b.source_hash


def test_focus_rejects_duplicate_keys():
    raw = {
        "Indicador": "IPCA",
        "Data": "2026-12-10",
        "DataReferencia": "2027",
        "baseCalculo": 0,
    }

    with pytest.raises(ValueError, match="duplicadas"):
        normalize_focus_rows([raw, raw])


def test_normalizes_sgs_rows():
    raw_payload = {
        "CodigoSerie": 432,
        "Data": "2026-12-17",
        "Valor": 14.90,
    }

    row = {
        "codigo_serie": "432",
        "data_ref": date(2026, 12, 17),
        "valor": Decimal("14.9"),
        "valor_origem": "14.90",
        "source_payload": raw_payload,
    }

    result = normalize_sgs_rows([row])

    assert len(result) == 1
    assert result[0].codigo_serie == "432"
    assert result[0].data_ref == date(2026, 12, 17)
    assert result[0].valor == Decimal("14.900000")
    assert result[0].source_payload == raw_payload
    assert len(result[0].source_hash) == 64


def test_sgs_rejects_duplicate_keys():
    raw = {
        "codigo_serie": "432",
        "data_ref": date(2026, 12, 17),
        "valor": Decimal("14.9"),
    }

    with pytest.raises(ValueError, match="duplicadas"):
        normalize_sgs_rows([raw, raw])


def test_focus_rejects_invalid_reference_year():
    raw = {
        "Indicador": "IPCA",
        "Data": "2026-12-10",
        "DataReferencia": "ano inválido",
        "baseCalculo": 0,
    }

    with pytest.raises(ValueError, match="DataReferencia"):
        normalize_focus_rows([raw])
