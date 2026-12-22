from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from radar.contracts.models import (
    FocusObservation,
    SGSObservation,
    canonical_sha256,
    validate_unique_focus_keys,
    validate_unique_sgs_keys,
)


def _parse_date(value: Any, field: str) -> date:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Data inválida no campo {field}: {value!r}") from exc


def _parse_decimal(value: Any, field: str) -> Decimal | None:
    if value is None:
        return None

    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Valor numérico inválido no campo {field}: {value!r}") from exc


def _parse_int(value: Any, field: str) -> int:
    try:
        return int(str(value))
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Valor inteiro inválido no campo {field}: {value!r}") from exc


def normalize_sgs_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    extracted_at: datetime | None = None,
) -> list[SGSObservation]:
    """Transforma registros normalizados do SGS em contratos validados."""
    timestamp = extracted_at or datetime.now(UTC)
    normalized: list[SGSObservation] = []

    for index, row in enumerate(rows):
        try:
            payload = row.get("source_payload") or dict(row)
            if not isinstance(payload, dict):
                raise ValueError("source_payload precisa ser um objeto")

            source_hash = canonical_sha256(payload)

            observation = SGSObservation(
                codigo_serie=str(row["codigo_serie"]),
                data_ref=_parse_date(row["data_ref"], "data_ref"),
                valor=_parse_decimal(row["valor"], "valor"),
                valor_origem=(
                    None
                    if row.get("valor_origem") is None
                    else str(row["valor_origem"])
                ),
                source_hash=source_hash,
                extracted_at=timestamp,
                source_payload=payload,
            )
            normalized.append(observation)

        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Erro ao normalizar registro SGS posição {index}: {exc}") from exc

    validate_unique_sgs_keys(normalized)
    return normalized


def normalize_focus_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    extracted_at: datetime | None = None,
) -> list[FocusObservation]:
    """Transforma registros brutos da API Focus em contratos validados."""
    timestamp = extracted_at or datetime.now(UTC)
    normalized: list[FocusObservation] = []

    numeric_fields = {
        "media": "Media",
        "mediana": "Mediana",
        "desvio_padrao": "DesvioPadrao",
        "minimo": "Minimo",
        "maximo": "Maximo",
    }

    for index, row in enumerate(rows):
        try:
            payload = dict(row)
            source_hash = canonical_sha256(payload)

            values: dict[str, Any] = {
                "indicador": str(row["Indicador"]),
                "data_pesquisa": _parse_date(row["Data"], "Data"),
                "data_referencia_ano": _parse_int(
                    row["DataReferencia"], "DataReferencia"
                ),
                "base_calculo": _parse_int(row["baseCalculo"], "baseCalculo"),
                "numero_respondentes": (
                    None
                    if row.get("numeroRespondentes") is None
                    else _parse_int(
                        row["numeroRespondentes"], "numeroRespondentes"
                    )
                ),
                "source_hash": source_hash,
                "extracted_at": timestamp,
                "source_payload": payload,
            }

            for contract_field, api_field in numeric_fields.items():
                values[contract_field] = _parse_decimal(
                    row.get(api_field), api_field
                )

            normalized.append(FocusObservation(**values))

        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"Erro ao normalizar registro Focus posição {index}: {exc}"
            ) from exc

    validate_unique_focus_keys(normalized)
    return normalized
