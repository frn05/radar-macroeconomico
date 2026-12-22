"""Teste de idempotência do staging SGS no Aurora DSQL."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from radar.contracts.models import RunMetadata, SGSObservation, canonical_sha256
from radar.database import connect
from radar.repository import create_ingestion_run, stage_sgs_observations
from radar.retry import run_transaction


def main() -> None:
    run_id = uuid4()
    today = date.today()

    payload = {
        "codigo_serie": "12",
        "data_ref": today.isoformat(),
        "valor": "98.765432",
        "origem": "idempotency_test",
    }

    observation = SGSObservation(
        codigo_serie="12",
        data_ref=today,
        valor=Decimal("98.765432"),
        valor_origem="98.765432",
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

    created = False

    print(f"Run ID: {run_id}")

    with connect() as conn:
        try:
            print("\n1. Criando execução...")
            create_ingestion_run(conn, metadata)
            created = True
            print("Execução criada.")

            print("\n2. Primeira inserção...")
            first_count = stage_sgs_observations(
                conn,
                run_id,
                [observation],
                batch_size=1,
            )
            print(f"Registros inseridos: {first_count}")

            print("\n3. Segunda inserção da mesma observação...")
            second_count = stage_sgs_observations(
                conn,
                run_id,
                [observation],
                batch_size=1,
            )
            print(f"Registros inseridos: {second_count}")

            print("\n4. Conferindo quantidade no banco...")

            def count_observations(connection):
                return connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM staging.sgs_observation
                    WHERE run_id = %s
                      AND source_series_id = '12'
                      AND data_ref = %s
                    """,
                    (run_id, today),
                ).fetchone()[0]

            total = run_transaction(conn, count_observations)
            print(f"Registros encontrados: {total}")

            if first_count != 1:
                raise RuntimeError(
                    f"Primeira inserção deveria retornar 1; retornou {first_count}."
                )

            if second_count != 0:
                raise RuntimeError(
                    f"Segunda inserção deveria retornar 0; retornou {second_count}."
                )

            if total != 1:
                raise RuntimeError(
                    f"Deveria existir exatamente 1 registro; encontrados {total}."
                )

            print("\nIDEMPOTÊNCIA CONFIRMADA.")

        finally:
            if created:
                print("\n5. Limpando registros de teste...")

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
                        f"Limpeza incompleta: {remaining}"
                    )

                print(f"Observações removidas: {deleted_observations}")
                print(f"Execuções removidas: {deleted_runs}")
                print("Limpeza confirmada.")

    print("\nTeste de idempotência concluído com sucesso.")


if __name__ == "__main__":
    main()
