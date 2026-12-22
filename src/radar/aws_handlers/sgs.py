"""Lambda responsável pela ingestão das séries SGS."""

from datetime import datetime
from zoneinfo import ZoneInfo

from radar.clients.sgs import SGSClient
from radar.database import connect
from radar.ingestion import SGS_SERIES, ingest_sgs_series


def handler(event: dict, context: object) -> dict:
    """Executa as sete séries SGS e retorna os run_ids criados."""

    reference_date = datetime.now(
        ZoneInfo("America/Sao_Paulo")
    ).date()

    run_ids = []

    with connect() as conn:
        client = SGSClient()

        for series in SGS_SERIES:
            run_id = ingest_sgs_series(
                conn=conn,
                client=client,
                series=series,
                today=reference_date,
            )

            if run_id is None:
                raise RuntimeError(
                    f"Falha na ingestão SGS: {series['code']} - "
                    f"{series['name']}. Publicação cancelada."
                )

            run_ids.append(str(run_id))

    return {
        "source": "sgs",
        "reference_date": reference_date.isoformat(),
        "run_ids": run_ids,
        "series_processed": len(run_ids),
    }
