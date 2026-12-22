"""Teste de integração do repositório com Aurora DSQL."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from radar.contracts.models import (
    RunMetadata,
    SGSObservation,
    canonical_sha256,
)
from radar.database import connect
from radar.repository import (
    create_ingestion_run,
    mark_run_staged,
    stage_sgs_observations,
)
from radar.retry import run_transaction


def main() -> None:
    run_id = uuid4()
    today = date.today()

    payload = {
        "codigo_serie": "12",
        "data_ref": today.isoformat(),
        "valor": "99.999999",
        "origem": "smoke_test_repository",
    }

    observation = SGSObservation(
        codigo_serie="12",
        data_ref=today,
        valor=Decimal("99.999999"),
        valor_origem="99.999999",
        source_hash=canonical_sha256(payload),
        extracted_at=datetime.now(UTC),
        source_payload=payload,
    )

    metadata = RunMetadata(
        run_id=run_id,
        source_name="sgs",
        source_series_id="12",
        window_start=today,
        window_end=today,
        lookback_days=1,
    )

    payload_hash = canonical_sha256(payload)

    print(f"Run ID de teste: {run_id}")
    print("\nIniciando teste do repositório...")

    with connect() as conn:
        try:
            print("\n1. Criando execução...")
            create_ingestion_run(conn, metadata)
            print("Criação da execução confirmada.")

            print("\n2. Persistindo observação SGS sintética...")
            inserted = stage_sgs_observations(
                conn,
                run_id,
                [observation],
                batch_size=1,
            )

            print(f"Registros inseridos: {inserted}")

            if inserted != 1:
                raise RuntimeError(
                    f"Esperado 1 registro inserido; recebido: {inserted}."
                )

            print("\n3. Finalizando execução...")
            mark_run_staged(
                conn,
                run_id,
                rows_extracted=1,
                rows_staged=inserted,
                rows_rejected=0,
                payload_hash=payload_hash,
            )
            print("Finalização confirmada.")

            print("\n4. Conferindo dados persistidos...")

            def read_test_data(connection):
                run = connection.execute(
                    """
                    SELECT status, rows_extracted, rows_validated,
                           rows_rejected, payload_hash
                    FROM staging.ingestion_run
                    WHERE run_id = %s
                    """,
                    (run_id,),
                ).fetchone()

                staged = connection.execute(
                    """
                    SELECT source_series_id, data_ref, valor, source_hash
                    FROM staging.sgs_observation
                    WHERE run_id = %s
                    """,
                    (run_id,),
                ).fetchall()

                return run, staged

            run, staged = run_transaction(conn, read_test_data)

            if run is None:
                raise RuntimeError("Execução não encontrada no banco.")

            if len(staged) != 1:
                raise RuntimeError(
                    f"Esperada 1 observação persistida; encontradas: {len(staged)}."
                )

            print(f"Status: {run[0]}")
            print(f"Linhas extraídas: {run[1]}")
            print(f"Linhas validadas: {run[2]}")
            print(f"Linhas rejeitadas: {run[3]}")
            print(f"Série: {staged[0][0]}")
            print(f"Data: {staged[0][1]}")
            print(f"Valor: {staged[0][2]}")

            print("\nIntegração do repositório confirmada.")

        finally:
            print("\n5. Limpando registros de teste...")

            def cleanup(connection):
                observation_delete = connection.execute(
                    """
                    DELETE FROM staging.sgs_observation
                    WHERE run_id = %s
                    """,
                    (run_id,),
                )

                run_delete = connection.execute(
                    """
                    DELETE FROM staging.ingestion_run
                    WHERE run_id = %s
                    """,
                    (run_id,),
                )

                return observation_delete.rowcount, run_delete.rowcount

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
                    f"Limpeza incompleta. Registros restantes: {remaining}"
                )

            print(f"Observações removidas: {deleted_observations}")
            print(f"Execuções removidas: {deleted_runs}")
            print("Limpeza confirmada.")

    print("\nSmoke test do repositório concluído com sucesso.")


if __name__ == "__main__":
    main()
