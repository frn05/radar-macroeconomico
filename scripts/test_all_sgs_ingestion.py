"""Teste integrado de ingestão das sete séries SGS no Aurora DSQL."""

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

SERIES = [
    {"code": "12", "name": "CDI", "days": 30},
    {"code": "432", "name": "Meta Selic", "days": 30},
    {"code": "1", "name": "Dólar venda", "days": 30},
    {"code": "10813", "name": "Dólar compra", "days": 30},
    {"code": "433", "name": "IPCA", "days": 180},
    {"code": "189", "name": "IGP-M", "days": 180},
    {"code": "7326", "name": "PIB real", "days": 730},
]


def extract_all():
    client = SGSClient()
    today = date.today()
    extracted_at = datetime.now(UTC)
    results = []

    print("=" * 72)
    print("EXTRAÇÃO INTEGRADA — SETE SÉRIES SGS")
    print("=" * 72)

    for series in SERIES:
        code = series["code"]
        start = today - timedelta(days=series["days"])

        print(f"\n[{code}] {series['name']}")
        print(f"Janela: {start} até {today}")

        raw_rows = client.fetch(code, start, today)

        if not raw_rows:
            raise RuntimeError(
                f"Nenhum registro retornado para {series['name']} ({code})."
            )

        observations = normalize_sgs_rows(
            raw_rows,
            extracted_at=extracted_at,
        )

        if not observations:
            raise RuntimeError(
                f"Nenhum registro válido após normalização: {series['name']}."
            )

        if any(row.codigo_serie != code for row in observations):
            raise RuntimeError(
                f"Código de série inesperado na resposta de {series['name']}."
            )

        results.append({
            "code": code,
            "name": series["name"],
            "days": series["days"],
            "start": start,
            "end": today,
            "raw_rows": raw_rows,
            "observations": observations,
            "payload_hash": canonical_sha256(raw_rows),
        })

        print(f"  Extraídos: {len(raw_rows)}")
        print(f"  Normalizados: {len(observations)}")

    return results


def persist_all(results):
    run_ids = []

    print("\n" + "=" * 72)
    print("PERSISTÊNCIA NO AURORA DSQL")
    print("=" * 72)

    with connect() as conn:
        try:
            for item in results:
                run_id = uuid4()
                code = item["code"]
                observations = item["observations"]

                metadata = RunMetadata(
                    run_id=run_id,
                    source_name="sgs",
                    source_series_id=code,
                    window_start=item["start"],
                    window_end=item["end"],
                    lookback_days=item["days"],
                )

                print(f"\n[{code}] {item['name']}")
                print(f"  Run ID: {run_id}")

                create_ingestion_run(conn, metadata)
                run_ids.append(run_id)

                inserted = stage_sgs_observations(
                    conn,
                    run_id,
                    observations,
                    batch_size=500,
                )

                if inserted != len(observations):
                    raise RuntimeError(
                        f"{item['name']}: inseridos {inserted}, "
                        f"esperados {len(observations)}."
                    )

                mark_run_staged(
                    conn,
                    run_id,
                    rows_extracted=len(item["raw_rows"]),
                    rows_staged=inserted,
                    rows_rejected=0,
                    payload_hash=item["payload_hash"],
                )

                def verify(connection, current_run_id=run_id):
                    run = connection.execute(
                        """
                        SELECT status, rows_extracted, rows_validated,
                               rows_rejected, payload_hash
                        FROM staging.ingestion_run
                        WHERE run_id = %s
                        """,
                        (current_run_id,),
                    ).fetchone()

                    stats = connection.execute(
                        """
                        SELECT COUNT(*), MIN(data_ref), MAX(data_ref)
                        FROM staging.sgs_observation
                        WHERE run_id = %s
                        """,
                        (current_run_id,),
                    ).fetchone()

                    return run, stats

                run, stats = run_transaction(conn, verify)

                if run is None or run[0] != "STAGED":
                    raise RuntimeError(
                        f"{item['name']}: status não confirmado."
                    )

                if stats[0] != len(observations):
                    raise RuntimeError(
                        f"{item['name']}: divergência na contagem persistida."
                    )

                if run[4] != item["payload_hash"]:
                    raise RuntimeError(
                        f"{item['name']}: hash divergente."
                    )

                print(f"  Inseridos: {inserted}")
                print(f"  Status: {run[0]}")
                print(f"  Datas persistidas: {stats[1]} até {stats[2]}")

            print("\nTodas as sete séries foram persistidas e verificadas.")

        finally:
            if run_ids:
                print("\n" + "=" * 72)
                print("LIMPEZA DOS DADOS DE TESTE")
                print("=" * 72)

                def cleanup(connection):
                    deleted_observations = 0
                    deleted_runs = 0

                    for run_id in run_ids:
                        deleted_observations += connection.execute(
                            """
                            DELETE FROM staging.sgs_observation
                            WHERE run_id = %s
                            """,
                            (run_id,),
                        ).rowcount

                        deleted_runs += connection.execute(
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
                    remaining = []

                    for run_id in run_ids:
                        row = connection.execute(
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

                        remaining.append(row)

                    return remaining

                remaining = run_transaction(conn, verify_cleanup)

                if any(row != (0, 0) for row in remaining):
                    raise RuntimeError(
                        f"Limpeza incompleta. Registros restantes: {remaining}"
                    )

                print(f"Observações removidas: {deleted_observations}")
                print(f"Execuções removidas: {deleted_runs}")
                print("Limpeza confirmada.")


def main():
    results = extract_all()

    total_raw = sum(len(item["raw_rows"]) for item in results)
    total_normalized = sum(
        len(item["observations"]) for item in results
    )

    print("\nRESUMO DA EXTRAÇÃO")
    print(f"Séries: {len(results)}")
    print(f"Registros extraídos: {total_raw}")
    print(f"Registros normalizados: {total_normalized}")

    persist_all(results)

    print("\n" + "=" * 72)
    print("TESTE INTEGRADO SGS CONCLUÍDO COM SUCESSO")
    print("=" * 72)


if __name__ == "__main__":
    main()
