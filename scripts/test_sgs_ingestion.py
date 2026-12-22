"""Ingestão real controlada do SGS 12 (CDI) no Aurora DSQL."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from radar.clients.sgs import SGSClient
from radar.contracts.models import RunMetadata, canonical_sha256
from radar.database import connect
from radar.normalization import normalize_sgs_rows
from radar.repository import (
    create_ingestion_run,
    mark_run_staged,
    stage_sgs_observations,
)
from radar.retry import run_transaction

SERIES_CODE = "12"
LOOKBACK_DAYS = 30


def main() -> None:
    today = date.today()
    start_date = today - timedelta(days=LOOKBACK_DAYS)
    run_id = uuid4()

    print("=" * 60)
    print("INGESTÃO CONTROLADA — SGS 12 (CDI)")
    print("=" * 60)
    print(f"Run ID: {run_id}")
    print(f"Período: {start_date} até {today}")

    # 1. Extração real da API do Banco Central.
    print("\n1. Consultando API SGS...")
    raw_rows = SGSClient().fetch(
        SERIES_CODE,
        start_date,
        today,
    )

    print(f"Registros recebidos: {len(raw_rows)}")

    if not raw_rows:
        raise RuntimeError(
            "A API não retornou registros. Nenhuma execução foi criada."
        )

    # 2. Normalização e validação dos contratos.
    print("\n2. Normalizando registros...")
    extracted_at = datetime.now(UTC)

    observations = normalize_sgs_rows(
        raw_rows,
        extracted_at=extracted_at,
    )

    print(f"Registros normalizados: {len(observations)}")

    if not observations:
        raise RuntimeError("Nenhum registro válido após normalização.")

    if any(row.codigo_serie != SERIES_CODE for row in observations):
        raise RuntimeError("Foi encontrada uma série diferente da esperada.")

    payload_hash = canonical_sha256(raw_rows)

    metadata = RunMetadata(
        run_id=run_id,
        source_name="sgs",
        source_series_id=SERIES_CODE,
        window_start=start_date,
        window_end=today,
        lookback_days=LOOKBACK_DAYS,
    )

    created = False

    # 3. Persistência no Aurora DSQL.
    with connect() as conn:
        try:
            print("\n3. Criando execução...")
            create_ingestion_run(conn, metadata)
            created = True
            print("Execução criada.")

            print("\n4. Persistindo observações...")
            inserted = stage_sgs_observations(
                conn,
                run_id,
                observations,
                batch_size=500,
            )

            print(f"Registros inseridos: {inserted}")

            if inserted != len(observations):
                raise RuntimeError(
                    "Quantidade inserida diferente da quantidade "
                    f"normalizada: {inserted} / {len(observations)}."
                )

            print("\n5. Finalizando execução...")
            mark_run_staged(
                conn,
                run_id,
                rows_extracted=len(raw_rows),
                rows_staged=inserted,
                rows_rejected=0,
                payload_hash=payload_hash,
            )
            print("Execução finalizada.")

            # 4. Conferência independente no banco.
            print("\n6. Conferindo dados persistidos...")

            def verify(connection):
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
                        MIN(data_ref),
                        MAX(data_ref),
                        MIN(valor),
                        MAX(valor)
                    FROM staging.sgs_observation
                    WHERE run_id = %s
                    """,
                    (run_id,),
                ).fetchone()

                return run, stats

            run, stats = run_transaction(conn, verify)

            if run is None:
                raise RuntimeError("Execução não encontrada no banco.")

            if stats[0] != len(observations):
                raise RuntimeError(
                    f"Quantidade persistida divergente: {stats[0]}."
                )

            if run[0] != "STAGED":
                raise RuntimeError(f"Status inesperado: {run[0]}.")

            if run[4] != payload_hash:
                raise RuntimeError("Hash da execução divergente.")

            print(f"Status: {run[0]}")
            print(f"Extraídos: {run[1]}")
            print(f"Validados: {run[2]}")
            print(f"Rejeitados: {run[3]}")
            print(f"Persistidos: {stats[0]}")
            print(f"Data inicial: {stats[1]}")
            print(f"Data final: {stats[2]}")
            print(f"Menor valor: {stats[3]}")
            print(f"Maior valor: {stats[4]}")

            print("\nINGESTÃO REAL CONFIRMADA.")

        finally:
            if created:
                print("\n7. Limpando dados de teste...")

                def cleanup(connection):
                    deleted_observations = connection.execute(
                        """
                        DELETE FROM staging.sgs_observation
                        WHERE run_id = %s
                        """,
                        (run_id,),
                    ).rowcount

                    deleted_runs = connection.execute(
                        """
                        DELETE FROM staging.ingestion_run
                        WHERE run_id = %s
                        """,
                        (run_id,),
                    ).rowcount

                    return deleted_observations, deleted_runs

                deleted_observations, deleted_runs = run_transaction(
                    conn,
                    cleanup,
                )

                def verify_cleanup(connection):
                    return connection.execute(
                        """
                        SELECT
                            (SELECT COUNT(*)
                             FROM staging.sgs_observation
                             WHERE run_id = %s),
                            (SELECT COUNT(*)
                             FROM staging.ingestion_run
                             WHERE run_id = %s)
                        """,
                        (run_id, run_id),
                    ).fetchone()

                remaining = run_transaction(conn, verify_cleanup)

                if remaining != (0, 0):
                    raise RuntimeError(
                        f"Limpeza incompleta: {remaining}."
                    )

                print(f"Observações removidas: {deleted_observations}")
                print(f"Execuções removidas: {deleted_runs}")
                print("Limpeza confirmada.")

    print("\nTeste de ingestão SGS concluído com sucesso.")


if __name__ == "__main__":
    main()
