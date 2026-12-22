"""Smoke test de escrita e limpeza no Aurora DSQL."""

from datetime import UTC, datetime
from uuid import uuid4

from radar.database import connect
from radar.retry import run_transaction


def main() -> None:
    run_id = uuid4()
    started_at = datetime.now(UTC)

    print(f"Run ID de teste: {run_id}")
    print("\nIniciando teste de persistência...")

    with connect() as conn:
        inserted = False

        try:
            def insert_run(connection):
                cursor = connection.execute(
                    """
                    INSERT INTO staging.ingestion_run (
                        run_id,
                        source_name,
                        source_series_id,
                        status,
                        started_at
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING run_id
                    """,
                    (
                        run_id,
                        "smoke_test",
                        "smoke_test",
                        "TEST",
                        started_at,
                    ),
                )
                return cursor.fetchone()

            result = run_transaction(conn, insert_run)

            if result is None or result[0] != run_id:
                raise RuntimeError("O INSERT não retornou o run_id esperado.")

            inserted = True
            print("INSERT confirmado.")

            def read_run(connection):
                return connection.execute(
                    """
                    SELECT
                        run_id,
                        source_name,
                        source_series_id,
                        status,
                        rows_extracted,
                        rows_validated,
                        rows_rejected
                    FROM staging.ingestion_run
                    WHERE run_id = %s
                    """,
                    (run_id,),
                ).fetchone()

            row = run_transaction(conn, read_run)

            if row is None:
                raise RuntimeError("Registro não encontrado após o INSERT.")

            if row[0] != run_id or row[1] != "smoke_test":
                raise RuntimeError("Os dados persistidos não correspondem ao teste.")

            print("\nRegistro persistido:")
            print(f"  run_id: {row[0]}")
            print(f"  source_name: {row[1]}")
            print(f"  source_series_id: {row[2]}")
            print(f"  status: {row[3]}")
            print(f"  rows_extracted: {row[4]}")
            print(f"  rows_validated: {row[5]}")
            print(f"  rows_rejected: {row[6]}")

        finally:
            if inserted:
                print("\nRemovendo registro de teste...")

                def delete_run(connection):
                    cursor = connection.execute(
                        """
                        DELETE FROM staging.ingestion_run
                        WHERE run_id = %s
                          AND source_name = 'smoke_test'
                          AND source_series_id = 'smoke_test'
                        """,
                        (run_id,),
                    )
                    return cursor.rowcount

                deleted = run_transaction(conn, delete_run)

                if deleted != 1:
                    raise RuntimeError(
                        f"Esperada a exclusão de 1 registro; resultado: {deleted}."
                    )

                print("DELETE confirmado.")

                def verify_cleanup(connection):
                    return connection.execute(
                        """
                        SELECT 1
                        FROM staging.ingestion_run
                        WHERE run_id = %s
                        """,
                        (run_id,),
                    ).fetchone()

                remaining = run_transaction(conn, verify_cleanup)

                if remaining is not None:
                    raise RuntimeError("O registro de teste ainda existe.")

                print("Limpeza confirmada.")

    print("\nSmoke test concluído com sucesso.")


if __name__ == "__main__":
    main()
