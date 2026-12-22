from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from typing import TypeVar
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from radar.contracts.models import FocusObservation, RunMetadata, SGSObservation
from radar.retry import run_transaction

ObservationT = TypeVar("ObservationT", SGSObservation, FocusObservation)

DEFAULT_BATCH_SIZE = 500
MAX_BATCH_SIZE = 1000
DEFAULT_MAX_BATCH_BYTES = 8 * 1024 * 1024

SGS_INSERT_SQL = """
    INSERT INTO staging.sgs_observation (
        run_id,
        source_series_id,
        data_ref,
        valor,
        valor_origem,
        source_hash,
        extracted_at,
        source_payload
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (run_id, source_series_id, data_ref) DO NOTHING
"""

FOCUS_INSERT_SQL = """
    INSERT INTO staging.focus_observation (
        run_id,
        indicador,
        data_pesquisa,
        data_referencia_ano,
        base_calculo,
        media,
        mediana,
        desvio_padrao,
        minimo,
        maximo,
        numero_respondentes,
        source_hash,
        extracted_at,
        source_payload
    )
    VALUES (
        %s, %s, %s, %s, %s, %s, %s,
        %s, %s, %s, %s, %s, %s, %s
    )
    ON CONFLICT (
        run_id,
        indicador,
        data_pesquisa,
        data_referencia_ano,
        base_calculo
    ) DO NOTHING
"""


def _validate_batch_options(
    batch_size: int,
    max_batch_bytes: int,
) -> None:
    if not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise ValueError(
            f"batch_size deve estar entre 1 e {MAX_BATCH_SIZE}."
        )

    if not 1 <= max_batch_bytes <= DEFAULT_MAX_BATCH_BYTES:
        raise ValueError(
            f"max_batch_bytes deve estar entre 1 e "
            f"{DEFAULT_MAX_BATCH_BYTES}."
        )


def _estimated_size[ObservationT: (SGSObservation, FocusObservation)](row: ObservationT) -> int:
    serialized = json.dumps(
        row.model_dump(mode="json"),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return len(serialized.encode("utf-8"))


def _iter_batches[ObservationT: (SGSObservation, FocusObservation)](
    rows: Sequence[ObservationT],
    *,
    batch_size: int,
    max_batch_bytes: int,
) -> Iterator[list[ObservationT]]:
    """Divide os registros respeitando limites de quantidade e tamanho."""
    batch: list[ObservationT] = []
    batch_bytes = 2

    for row in rows:
        row_bytes = _estimated_size(row)

        if row_bytes + 2 > max_batch_bytes:
            raise ValueError(
                "Um registro excede sozinho o limite de bytes do lote."
            )

        if batch and (
            len(batch) >= batch_size
            or batch_bytes + row_bytes + 1 > max_batch_bytes
        ):
            yield batch
            batch = []
            batch_bytes = 2

        batch.append(row)
        batch_bytes += row_bytes + 1

    if batch:
        yield batch


def create_ingestion_run(
    conn: psycopg.Connection,
    metadata: RunMetadata,
) -> None:
    """Registra o início de uma execução no staging."""
    sql = """
        INSERT INTO staging.ingestion_run (
            run_id,
            source_name,
            source_series_id,
            window_start,
            window_end,
            status,
            rows_extracted,
            rows_validated,
            rows_rejected,
            started_at,
            metadata
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """

    params = (
        metadata.run_id,
        metadata.source_name,
        metadata.source_series_id,
        metadata.window_start,
        metadata.window_end,
        "RUNNING",
        0,
        0,
        0,
        datetime.now(UTC),
        Jsonb({
            "lookback_days": metadata.lookback_days,
            "attempt": metadata.attempt,
        }),
    )

    def operation(connection: psycopg.Connection) -> None:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)

    run_transaction(conn, operation)


def _insert_batches[ObservationT: (SGSObservation, FocusObservation)](
    conn: psycopg.Connection,
    rows: Sequence[ObservationT],
    *,
    sql: str,
    mapper: Callable[[ObservationT], tuple],
    batch_size: int,
    max_batch_bytes: int,
) -> int:
    _validate_batch_options(batch_size, max_batch_bytes)

    inserted_attempts = 0

    for batch in _iter_batches(
        rows,
        batch_size=batch_size,
        max_batch_bytes=max_batch_bytes,
    ):
        params = [mapper(row) for row in batch]

        def operation(
            connection: psycopg.Connection,
            batch_params: list[tuple] = params,
        ) -> int:
            with connection.cursor() as cursor:
                cursor.executemany(sql, batch_params)
                affected = cursor.rowcount

                if affected < 0:
                    raise RuntimeError(
                        "O driver não informou a quantidade de linhas afetadas."
                    )

                return affected

        inserted_attempts += run_transaction(conn, operation)

    return inserted_attempts


def stage_sgs_observations(
    conn: psycopg.Connection,
    run_id: UUID,
    rows: Sequence[SGSObservation],
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_batch_bytes: int = DEFAULT_MAX_BATCH_BYTES,
) -> int:
    """Persiste observações SGS em lotes transacionais independentes."""

    def mapper(row: SGSObservation) -> tuple:
        return (
            run_id,
            row.codigo_serie,
            row.data_ref,
            row.valor,
            row.valor_origem,
            row.source_hash,
            row.extracted_at,
            Jsonb(row.source_payload)
            if row.source_payload is not None
            else None,
        )

    return _insert_batches(
        conn,
        rows,
        sql=SGS_INSERT_SQL,
        mapper=mapper,
        batch_size=batch_size,
        max_batch_bytes=max_batch_bytes,
    )


def stage_focus_observations(
    conn: psycopg.Connection,
    run_id: UUID,
    rows: Sequence[FocusObservation],
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_batch_bytes: int = DEFAULT_MAX_BATCH_BYTES,
) -> int:
    """Persiste expectativas Focus em lotes transacionais independentes."""

    def mapper(row: FocusObservation) -> tuple:
        return (
            run_id,
            row.indicador,
            row.data_pesquisa,
            row.data_referencia_ano,
            row.base_calculo,
            row.media,
            row.mediana,
            row.desvio_padrao,
            row.minimo,
            row.maximo,
            row.numero_respondentes,
            row.source_hash,
            row.extracted_at,
            Jsonb(row.source_payload)
            if row.source_payload is not None
            else None,
        )

    return _insert_batches(
        conn,
        rows,
        sql=FOCUS_INSERT_SQL,
        mapper=mapper,
        batch_size=batch_size,
        max_batch_bytes=max_batch_bytes,
    )


def mark_run_staged(
    conn: psycopg.Connection,
    run_id: UUID,
    *,
    rows_extracted: int,
    rows_staged: int,
    rows_rejected: int,
    payload_hash: str,
) -> None:
    """Finaliza a execução após a persistência do staging."""
    if min(rows_extracted, rows_staged, rows_rejected) < 0:
        raise ValueError("As quantidades de registros não podem ser negativas.")

    if rows_staged + rows_rejected > rows_extracted:
        raise ValueError(
            "A soma de rows_staged e rows_rejected não pode "
            "superar rows_extracted."
        )

    if len(payload_hash) != 64 or any(
        char not in "0123456789abcdefABCDEF"
        for char in payload_hash
    ):
        raise ValueError("payload_hash deve ser SHA-256 hexadecimal.")

    sql = """
        UPDATE staging.ingestion_run
        SET
            status = %s,
            rows_extracted = %s,
            rows_validated = %s,
            rows_rejected = %s,
            payload_hash = %s,
            completed_at = %s
        WHERE run_id = %s
    """

    params = (
        "STAGED" if rows_staged > 0 else "EMPTY",
        rows_extracted,
        rows_staged,
        rows_rejected,
        payload_hash.lower(),
        datetime.now(UTC),
        run_id,
    )

    def operation(connection: psycopg.Connection) -> None:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)

    run_transaction(conn, operation)


def mark_run_failed(
    conn: psycopg.Connection,
    run_id: UUID,
    error_message: str,
) -> None:
    """Registra a falha de uma execução."""
    sql = """
        UPDATE staging.ingestion_run
        SET
            status = %s,
            error_message = %s,
            completed_at = %s
        WHERE run_id = %s
    """

    params = (
        "FAILED",
        error_message[:2000],
        datetime.now(UTC),
        run_id,
    )

    def operation(connection: psycopg.Connection) -> None:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)

    run_transaction(conn, operation)
