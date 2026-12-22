"""Orquestrador de ingestão completa SGS + Focus para Aurora DSQL."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import psycopg

from radar.clients.focus import FocusClient
from radar.clients.sgs import SGSClient
from radar.contracts.models import RunMetadata, canonical_sha256
from radar.database import connect
from radar.normalization import normalize_focus_rows, normalize_sgs_rows
from radar.publishing import publish_staged_runs
from radar.repository import (
    create_ingestion_run,
    mark_run_failed,
    mark_run_staged,
    stage_focus_observations,
    stage_sgs_observations,
)
from radar.retry import run_transaction

SGS_SERIES = (
    {"code": "12", "name": "CDI", "days": 30},
    {"code": "432", "name": "Meta Selic", "days": 30},
    {"code": "1", "name": "Dólar comercial - venda", "days": 30},
    {"code": "10813", "name": "Dólar comercial - compra", "days": 30},
    {"code": "433", "name": "IPCA", "days": 800},
    {"code": "189", "name": "IGP-M", "days": 800},
    {"code": "7326", "name": "PIB real", "days": 1100},
)

FOCUS_INDICATORS = (
    "IPCA",
    "IGP-M",
    "Selic",
    "Câmbio",
    "PIB Total",
)

FOCUS_LOOKBACK_DAYS = 90
FOCUS_BASE_CALCULO = 0
BATCH_SIZE = 500


def verify_sgs_run(
    conn: psycopg.Connection,
    run_id: UUID,
) -> tuple[tuple, tuple]:
    """Confere status, hash e quantidade persistida de uma execução SGS."""

    def operation(connection):
        run = connection.execute(
            """
            SELECT status, rows_extracted, rows_validated,
                   rows_rejected, payload_hash
            FROM staging.ingestion_run
            WHERE run_id = %s
            """,
            (run_id,),
        ).fetchone()

        stats = connection.execute(
            """
            SELECT COUNT(*), MIN(data_ref), MAX(data_ref)
            FROM staging.sgs_observation
            WHERE run_id = %s
            """,
            (run_id,),
        ).fetchone()

        return run, stats

    return run_transaction(conn, operation)


def verify_focus_run(
    conn: psycopg.Connection,
    run_id: UUID,
) -> tuple[tuple, tuple, list]:
    """Confere status, hash, quantidade e indicadores do Focus."""

    def operation(connection):
        run = connection.execute(
            """
            SELECT status, rows_extracted, rows_validated,
                   rows_rejected, payload_hash
            FROM staging.ingestion_run
            WHERE run_id = %s
            """,
            (run_id,),
        ).fetchone()

        stats = connection.execute(
            """
            SELECT
                COUNT(*),
                COUNT(DISTINCT indicador),
                MIN(data_pesquisa),
                MAX(data_pesquisa),
                MIN(data_referencia_ano),
                MAX(data_referencia_ano)
            FROM staging.focus_observation
            WHERE run_id = %s
            """,
            (run_id,),
        ).fetchone()

        grouped = connection.execute(
            """
            SELECT indicador, COUNT(*)
            FROM staging.focus_observation
            WHERE run_id = %s
            GROUP BY indicador
            ORDER BY indicador
            """,
            (run_id,),
        ).fetchall()

        return run, stats, grouped

    return run_transaction(conn, operation)


def record_failure(
    conn: psycopg.Connection,
    run_id: UUID,
    created: bool,
    source_name: str,
    exc: Exception,
) -> None:
    """Registra uma falha sem remover dados parciais do staging."""

    print(f"\nERRO em {source_name}: {exc}")

    if not created:
        return

    try:
        mark_run_failed(
            conn,
            run_id,
            f"{type(exc).__name__}: {exc}",
        )
        print(f"Execução {run_id} marcada como FAILED.")
    except Exception as mark_exc:
        print(
            f"ATENÇÃO: não foi possível registrar a falha "
            f"da execução {run_id}: {mark_exc}"
        )


def ingest_sgs_series(
    conn: psycopg.Connection,
    client: SGSClient,
    series: dict,
    today: date,
) -> UUID | None:
    """Extrai, normaliza, persiste e verifica uma série SGS."""

    code = series["code"]
    name = series["name"]
    days = series["days"]
    start = today - timedelta(days=days)
    run_id = uuid4()
    created = False

    print("\n" + "-" * 72)
    print(f"SGS | {code} | {name}")
    print(f"Janela: {start} até {today}")
    print(f"Run ID: {run_id}")

    try:
        metadata = RunMetadata(
            run_id=run_id,
            source_name="sgs",
            source_series_id=code,
            window_start=start,
            window_end=today,
            lookback_days=days,
            attempt=1,
        )

        create_ingestion_run(conn, metadata)
        created = True

        raw_rows = client.fetch(code, start, today)

        if not raw_rows:
            raise RuntimeError("A API SGS não retornou registros.")

        extracted_at = datetime.now(UTC)
        observations = normalize_sgs_rows(
            raw_rows,
            extracted_at=extracted_at,
        )

        if not observations:
            raise RuntimeError("Nenhuma observação válida após normalização.")

        if len(observations) != len(raw_rows):
            raise RuntimeError(
                "Quantidade normalizada diferente da quantidade extraída."
            )

        if any(row.codigo_serie != code for row in observations):
            raise RuntimeError("A resposta contém código de série inesperado.")

        payload_hash = canonical_sha256(raw_rows)

        print(f"Extraídos: {len(raw_rows)}")
        print(f"Normalizados: {len(observations)}")

        inserted = stage_sgs_observations(
            conn,
            run_id,
            observations,
            batch_size=BATCH_SIZE,
        )

        if inserted != len(observations):
            raise RuntimeError(
                f"Esperados {len(observations)} registros; "
                f"inseridos {inserted}."
            )

        mark_run_staged(
            conn,
            run_id,
            rows_extracted=len(raw_rows),
            rows_staged=inserted,
            rows_rejected=0,
            payload_hash=payload_hash,
        )

        run, stats = verify_sgs_run(conn, run_id)

        if run is None or run[0] != "STAGED":
            raise RuntimeError("Status STAGED não confirmado.")

        if run[1] != len(raw_rows) or run[2] != len(observations):
            raise RuntimeError("Contagens da execução divergentes.")

        if run[3] != 0 or run[4] != payload_hash:
            raise RuntimeError("Rejeições ou hash divergentes.")

        if stats[0] != len(observations):
            raise RuntimeError("Contagem persistida divergente.")

        print(f"Persistidos: {stats[0]}")
        print(f"Datas: {stats[1]} até {stats[2]}")
        print("Status: STAGED")

        return run_id

    except Exception as exc:
        record_failure(conn, run_id, created, f"SGS {code}", exc)
        return None


def ingest_focus(
    conn: psycopg.Connection,
    client: FocusClient,
    today: date,
) -> UUID | None:
    """Extrai, normaliza, persiste e verifica os cinco indicadores Focus."""

    start = today - timedelta(days=FOCUS_LOOKBACK_DAYS)
    run_id = uuid4()
    created = False

    print("\n" + "-" * 72)
    print("FOCUS | EXPECTATIVAS ANUAIS")
    print(f"Janela: {start} até {today}")
    print(f"Indicadores: {', '.join(FOCUS_INDICATORS)}")
    print(f"Run ID: {run_id}")

    try:
        metadata = RunMetadata(
            run_id=run_id,
            source_name="focus",
            source_series_id="ANUAL",
            window_start=start,
            window_end=today,
            lookback_days=FOCUS_LOOKBACK_DAYS,
            attempt=1,
        )

        create_ingestion_run(conn, metadata)
        created = True

        raw_rows = client.fetch_annual(
            start_date=start,
            indicators=FOCUS_INDICATORS,
            base_calculo=FOCUS_BASE_CALCULO,
        )

        if not raw_rows:
            raise RuntimeError("A API Focus não retornou registros.")

        extracted_at = datetime.now(UTC)
        observations = normalize_focus_rows(
            raw_rows,
            extracted_at=extracted_at,
        )

        if not observations:
            raise RuntimeError("Nenhuma observação válida após normalização.")

        if len(observations) != len(raw_rows):
            raise RuntimeError(
                "Quantidade normalizada diferente da quantidade extraída."
            )

        unexpected = {
            row.indicador
            for row in observations
            if row.indicador not in FOCUS_INDICATORS
        }

        if unexpected:
            raise RuntimeError(
                f"Indicadores inesperados: {sorted(unexpected)}"
            )

        found = {row.indicador for row in observations}
        missing = set(FOCUS_INDICATORS) - found

        if missing:
            raise RuntimeError(
                f"Indicadores ausentes na resposta: {sorted(missing)}"
            )

        payload_hash = canonical_sha256(raw_rows)

        print(f"Extraídos: {len(raw_rows)}")
        print(f"Normalizados: {len(observations)}")

        inserted = stage_focus_observations(
            conn,
            run_id,
            observations,
            batch_size=BATCH_SIZE,
        )

        if inserted != len(observations):
            raise RuntimeError(
                f"Esperados {len(observations)} registros; "
                f"inseridos {inserted}."
            )

        mark_run_staged(
            conn,
            run_id,
            rows_extracted=len(raw_rows),
            rows_staged=inserted,
            rows_rejected=0,
            payload_hash=payload_hash,
        )

        run, stats, grouped = verify_focus_run(conn, run_id)

        if run is None or run[0] != "STAGED":
            raise RuntimeError("Status STAGED não confirmado.")

        if run[1] != len(raw_rows) or run[2] != len(observations):
            raise RuntimeError("Contagens da execução divergentes.")

        if run[3] != 0 or run[4] != payload_hash:
            raise RuntimeError("Rejeições ou hash divergentes.")

        if stats[0] != len(observations):
            raise RuntimeError("Contagem persistida divergente.")

        if stats[1] != len(FOCUS_INDICATORS):
            raise RuntimeError("Quantidade de indicadores divergente.")

        print(f"Persistidos: {stats[0]}")
        print(f"Indicadores: {stats[1]}")
        print(f"Datas de pesquisa: {stats[2]} até {stats[3]}")
        print(f"Anos de referência: {stats[4]} até {stats[5]}")

        for indicator, count in grouped:
            print(f"  {indicator}: {count}")

        print("Status: STAGED")

        return run_id

    except Exception as exc:
        record_failure(conn, run_id, created, "Focus", exc)
        return None


def main() -> None:
    today = date.today()
    sgs_client = SGSClient()
    focus_client = FocusClient()

    successful_runs: list[UUID] = []
    failures: list[str] = []

    print("=" * 72)
    print("RADAR MACROECONÔMICO — INGESTÃO COMPLETA")
    print("=" * 72)
    print(f"Data de referência: {today}")
    print(f"Séries SGS: {len(SGS_SERIES)}")
    print(f"Indicadores Focus: {len(FOCUS_INDICATORS)}")

    with connect() as conn:
        for series in SGS_SERIES:
            run_id = ingest_sgs_series(
                conn,
                sgs_client,
                series,
                today,
            )

            if run_id is None:
                failures.append(f"SGS {series['code']} - {series['name']}")
            else:
                successful_runs.append(run_id)

        focus_run_id = ingest_focus(
            conn,
            focus_client,
            today,
        )

        if focus_run_id is None:
            failures.append("Focus anual")
        else:
            successful_runs.append(focus_run_id)

        publication = None

        if successful_runs:
            print("\n" + "=" * 72)
            print("PUBLICAÇÃO STAGING -> ANALYTICS")
            print("=" * 72)

            publication = publish_staged_runs(
                conn,
                run_ids=successful_runs,
            )

    print("\n" + "=" * 72)
    print("RESUMO DA EXECUÇÃO")
    print("=" * 72)
    print(f"Execuções bem-sucedidas: {len(successful_runs)}")
    print(f"Fontes com falha: {len(failures)}")

    if publication is not None:
        print("\nPublicação:")
        for name, count in publication.items():
            print(f"  {name}: {count}")

    if failures:
        print("\nFontes com falha:")
        for failure in failures:
            print(f"  - {failure}")

        raise SystemExit(
            "Ingestão concluída parcialmente. Consulte os registros FAILED."
        )

    print("\nINGESTÃO E PUBLICAÇÃO CONCLUÍDAS COM SUCESSO.")


if __name__ == "__main__":
    main()
