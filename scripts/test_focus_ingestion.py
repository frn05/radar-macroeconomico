"""Ingestão integrada das expectativas anuais Focus no Aurora DSQL."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from radar.clients.focus import FocusClient
from radar.contracts.models import RunMetadata, canonical_sha256
from radar.database import connect
from radar.normalization import normalize_focus_rows
from radar.repository import (
    create_ingestion_run,
    mark_run_staged,
    stage_focus_observations,
)
from radar.retry import run_transaction

INDICATORS = (
    "IPCA",
    "IGP-M",
    "Selic",
    "Câmbio",
    "PIB Total",
)

BASE_CALCULO = 0
LOOKBACK_DAYS = 90


def extract_focus():
    today = date.today()
    start_date = today - timedelta(days=LOOKBACK_DAYS)

    print("=" * 72)
    print("EXTRAÇÃO INTEGRADA — FOCUS ANUAL")
    print("=" * 72)
    print(f"Período de pesquisa: {start_date} até {today}")
    print(f"Indicadores: {', '.join(INDICATORS)}")
    print(f"Base de cálculo: {BASE_CALCULO}")

    raw_rows = FocusClient().fetch_annual(
        start_date=start_date,
        indicators=INDICATORS,
        base_calculo=BASE_CALCULO,
    )

    if not raw_rows:
        raise RuntimeError("A API Focus não retornou registros.")

    extracted_at = datetime.now(UTC)

    observations = normalize_focus_rows(
        raw_rows,
        extracted_at=extracted_at,
    )

    if not observations:
        raise RuntimeError("Nenhum registro válido após normalização.")

    unexpected = {
        row.indicador
        for row in observations
        if row.indicador not in INDICATORS
    }

    if unexpected:
        raise RuntimeError(
            f"Indicadores inesperados na resposta: {unexpected}"
        )

    found = {row.indicador for row in observations}
    missing = set(INDICATORS) - found

    if missing:
        raise RuntimeError(
            f"A API não retornou todos os indicadores esperados: {missing}"
        )

    print(f"\nRegistros recebidos: {len(raw_rows)}")
    print(f"Registros normalizados: {len(observations)}")

    for indicator in INDICATORS:
        count = sum(
            row.indicador == indicator
            for row in observations
        )
        print(f"  {indicator}: {count}")

    return {
        "start": start_date,
        "end": today,
        "raw_rows": raw_rows,
        "observations": observations,
        "payload_hash": canonical_sha256(raw_rows),
    }


def persist_focus(data):
    run_id = uuid4()
    created = False

    metadata = RunMetadata(
        run_id=run_id,
        source_name="focus",
        source_series_id="ANUAL",
        window_start=data["start"],
        window_end=data["end"],
        lookback_days=LOOKBACK_DAYS,
    )

    print("\n" + "=" * 72)
    print("PERSISTÊNCIA NO AURORA DSQL")
    print("=" * 72)
    print(f"Run ID: {run_id}")

    with connect() as conn:
        try:
            print("\n1. Criando execução...")
            create_ingestion_run(conn, metadata)
            created = True
            print("Execução criada.")

            print("\n2. Persistindo observações Focus...")
            inserted = stage_focus_observations(
                conn,
                run_id,
                data["observations"],
                batch_size=500,
            )

            expected = len(data["observations"])

            print(f"Registros inseridos: {inserted}")

            if inserted != expected:
                raise RuntimeError(
                    f"Esperados {expected} registros; inseridos {inserted}."
                )

            print("\n3. Finalizando execução...")
            mark_run_staged(
                conn,
                run_id,
                rows_extracted=len(data["raw_rows"]),
                rows_staged=inserted,
                rows_rejected=0,
                payload_hash=data["payload_hash"],
            )

            print("\n4. Conferindo dados persistidos...")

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

            run, stats, grouped = run_transaction(conn, verify)

            if run is None or run[0] != "STAGED":
                raise RuntimeError("Status da execução não confirmado.")

            if stats[0] != expected:
                raise RuntimeError(
                    f"Contagem divergente: {stats[0]} / {expected}."
                )

            if stats[1] != len(INDICATORS):
                raise RuntimeError(
                    f"Esperados 5 indicadores; encontrados {stats[1]}."
                )

            if run[4] != data["payload_hash"]:
                raise RuntimeError("Hash da execução divergente.")

            print(f"Status: {run[0]}")
            print(f"Extraídos: {run[1]}")
            print(f"Validados: {run[2]}")
            print(f"Rejeitados: {run[3]}")
            print(f"Persistidos: {stats[0]}")
            print(f"Indicadores distintos: {stats[1]}")
            print(f"Data de pesquisa: {stats[2]} até {stats[3]}")
            print(f"Ano de referência: {stats[4]} até {stats[5]}")

            print("\nDistribuição por indicador:")
            for indicator, count in grouped:
                print(f"  {indicator}: {count}")

            print("\nINGESTÃO FOCUS CONFIRMADA.")

        finally:
            if created:
                print("\n5. Limpando dados de teste...")

                def cleanup(connection):
                    deleted_observations = connection.execute(
                        """
                        DELETE FROM staging.focus_observation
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
                             FROM staging.focus_observation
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


def main():
    data = extract_focus()
    persist_focus(data)

    print("\n" + "=" * 72)
    print("TESTE INTEGRADO FOCUS CONCLUÍDO COM SUCESSO")
    print("=" * 72)


if __name__ == "__main__":
    main()
