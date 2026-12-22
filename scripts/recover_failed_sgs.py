"""Recupera séries SGS que falharam em uma ingestão anterior."""

from datetime import date
from uuid import UUID

from radar.clients.sgs import SGSClient
from radar.database import connect
from radar.ingestion import ingest_sgs_series
from radar.publishing import publish_staged_runs

RECOVERY_SERIES = (
    {"code": "433", "name": "IPCA", "days": 800},
    {"code": "189", "name": "IGP-M", "days": 800},
    {"code": "7326", "name": "PIB real", "days": 1100},
)


def main() -> None:
    today = date.today()
    client = SGSClient()
    successful_runs: list[UUID] = []
    failures: list[str] = []

    print("=" * 72)
    print("RADAR MACROECONÔMICO — RECUPERAÇÃO SGS")
    print("=" * 72)
    print(f"Data de referência: {today}")

    conn = connect()

    try:
        for series in RECOVERY_SERIES:
            run_id = ingest_sgs_series(conn, client, series, today)

            if run_id is None:
                failures.append(
                    f"SGS {series['code']} - {series['name']}"
                )
            else:
                successful_runs.append(run_id)

        publication = None

        if successful_runs:
            print("\nPUBLICAÇÃO DAS SÉRIES RECUPERADAS")
            publication = publish_staged_runs(
                conn,
                run_ids=successful_runs,
            )

        print("\nRESUMO DA RECUPERAÇÃO")
        print(f"Execuções bem-sucedidas: {len(successful_runs)}")
        print(f"Fontes com falha: {len(failures)}")

        if publication is not None:
            for key, value in publication.items():
                print(f"  {key}: {value}")

        if failures:
            for failure in failures:
                print(f"ERRO: {failure}")
            raise SystemExit(1)

        print("Recuperação concluída com sucesso.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
