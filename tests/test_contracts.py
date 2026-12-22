from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from radar.contracts.models import (
    ExtractionManifest,
    FocusObservation,
    QualityReport,
    RunMetadata,
    SGSObservation,
    validate_unique_focus_keys,
    validate_unique_sgs_keys,
)

HASH = "a" * 64
UUID = "00000000-0000-0000-0000-000000000001"


def sgs(value="10.5"):
    return SGSObservation(
        codigo_serie="432", data_ref=date(2026, 12, 1), valor=value, source_hash=HASH
    )


def focus(**extra):
    return FocusObservation(
        indicador="IPCA", data_pesquisa=date(2026, 12, 14), data_referencia_ano=2027,
        base_calculo=0, source_hash=HASH, **extra,
    )


def report(**extra):
    base = dict(run_id=UUID, status="OK", rows_checked=1, duplicate_keys=0,
                null_keys=0, outlier_rows=0, stale_rows=0)
    return QualityReport(**(base | extra))


def test_duplicate_keys_rejected():
    with pytest.raises(ValueError, match="duplicadas"):
        validate_unique_sgs_keys([sgs(), sgs()])
    with pytest.raises(ValueError, match="duplicadas"):
        validate_unique_focus_keys([focus(), focus()])


def test_focus_min_above_max_rejected():
    with pytest.raises(ValidationError):
        focus(minimo=5, maximo=2)


def test_value_is_rounded_to_column_scale():
    assert sgs("0.12345678").valor == Decimal("0.123457")


@pytest.mark.parametrize("value", ["1000000000000", "-1000000000000", "NaN"])
def test_value_that_does_not_fit_column_rejected(value):
    with pytest.raises(ValidationError):
        sgs(value)


@pytest.mark.parametrize(
    "bad",
    [{"duplicate_keys": 1}, {"null_keys": 1}, {"outlier_rows": 1},
     {"stale_rows": 1}, {"errors": ["x"]}],
)
def test_report_cannot_be_ok_with_problems(bad):
    with pytest.raises(ValidationError):
        report(**bad)


def test_run_id_must_be_uuid():
    with pytest.raises(ValidationError):
        RunMetadata(run_id="-" * 36, source_name="sgs", source_series_id="1",
                    window_start=date(2026, 1, 1), window_end=date(2026, 1, 2),
                    lookback_days=30)


def test_manifest_does_not_accept_rows():
    with pytest.raises(ValidationError):
        ExtractionManifest(
            run_id=UUID, source_name="sgs", source_series_id="432",
            window_start=date(2026, 12, 1), window_end=date(2026, 12, 2),
            rows_extracted=1, rows_staged=1, payload_sha256=HASH, status="STAGED",
            staging_table="staging.sgs_observation", rows=[1],
        )
