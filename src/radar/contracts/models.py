from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator


def _fit_numeric_18_6(number: Decimal) -> Decimal:
    """Ajusta ao NUMERIC(18,6): arredonda a escala e rejeita o que não cabe."""
    if not number.is_finite() or abs(number) >= Decimal("1e12"):
        raise ValueError("número não cabe em NUMERIC(18,6)")
    rounded = number.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    if abs(rounded) >= Decimal("1e12"):
        raise ValueError("número não cabe em NUMERIC(18,6)")
    return rounded


Numeric = Annotated[Decimal, AfterValidator(_fit_numeric_18_6)]


class StrictContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SGSObservation(StrictContract):
    codigo_serie: str = Field(min_length=1, max_length=20)
    data_ref: date
    valor: Numeric
    valor_origem: str | None = None
    source_hash: str = Field(min_length=64, max_length=64)
    extracted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source_payload: dict[str, Any] | None = None

    @field_validator("source_hash")
    @classmethod
    def valid_hash(cls, value: str) -> str:
        value = value.lower()
        if any(c not in "0123456789abcdef" for c in value):
            raise ValueError("source_hash deve ser SHA-256 hexadecimal")
        return value


class FocusObservation(StrictContract):
    indicador: str = Field(min_length=1, max_length=80)
    data_pesquisa: date
    data_referencia_ano: int = Field(ge=1990, le=2200)
    base_calculo: int = Field(ge=0, le=10)
    media: Numeric | None = None
    mediana: Numeric | None = None
    desvio_padrao: Numeric | None = Field(default=None, ge=0)
    minimo: Numeric | None = None
    maximo: Numeric | None = None
    numero_respondentes: int | None = Field(default=None, ge=0)
    source_hash: str = Field(min_length=64, max_length=64)
    extracted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source_payload: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_range(self):
        if (
            self.minimo is not None
            and self.maximo is not None
            and self.minimo > self.maximo
        ):
            raise ValueError("minimo não pode superar maximo")
        return self


class RunMetadata(StrictContract):
    run_id: UUID
    source_name: Literal["sgs", "focus"]
    source_series_id: str = Field(min_length=1, max_length=80)
    window_start: date
    window_end: date
    lookback_days: int = Field(ge=1, le=1100)
    attempt: int = Field(default=1, ge=1, le=10)

    @model_validator(mode="after")
    def validate_window(self):
        if self.window_start > self.window_end:
            raise ValueError("window_start não pode ser posterior a window_end")
        return self


class ExtractionManifest(StrictContract):
    """Objeto pequeno para trafegar no Step Functions; nunca contém linhas."""
    run_id: UUID
    source_name: Literal["sgs", "focus"]
    source_series_id: str
    window_start: date
    window_end: date
    rows_extracted: int = Field(ge=0)
    rows_staged: int = Field(ge=0)
    payload_sha256: str = Field(min_length=64, max_length=64)
    status: Literal["STAGED", "EMPTY", "FAILED"]
    staging_table: Literal["staging.sgs_observation", "staging.focus_observation"]

    @model_validator(mode="after")
    def staged_consistency(self):
        if self.status == "STAGED" and self.rows_staged == 0:
            raise ValueError("STAGED exige ao menos uma linha staged")
        if self.status == "EMPTY" and self.rows_staged != 0:
            raise ValueError("EMPTY exige rows_staged=0")
        return self


class QualityReport(StrictContract):
    run_id: UUID
    status: Literal["OK", "REJECTED"]
    rows_checked: int = Field(ge=0)
    duplicate_keys: int = Field(ge=0)
    null_keys: int = Field(ge=0)
    outlier_rows: int = Field(ge=0)
    stale_rows: int = Field(ge=0)
    errors: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def ok_requires_no_problems(self):
        problems = (self.duplicate_keys, self.null_keys, self.outlier_rows, self.stale_rows)
        if self.status == "OK" and (any(problems) or self.errors):
            raise ValueError("status OK não admite problemas")
        return self


def canonical_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")
    return sha256(encoded).hexdigest()


def validate_unique_sgs_keys(rows: list[SGSObservation]) -> None:
    keys = [(row.codigo_serie, row.data_ref) for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("Lote SGS contém chaves duplicadas (codigo_serie, data_ref)")


def validate_unique_focus_keys(rows: list[FocusObservation]) -> None:
    keys = [
        (r.indicador, r.data_pesquisa, r.data_referencia_ano, r.base_calculo)
        for r in rows
    ]
    if len(keys) != len(set(keys)):
        raise ValueError("Lote Focus contém chaves duplicadas")
