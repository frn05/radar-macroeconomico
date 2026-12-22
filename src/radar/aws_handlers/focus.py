"""Lambda responsável pela ingestão das expectativas Focus."""

from datetime import datetime
from zoneinfo import ZoneInfo

from radar.clients.focus import FocusClient
from radar.database import connect
from radar.ingestion import ingest_focus


def handler(event: dict, context: object) -> dict:
    """Executa a ingestão Focus e retorna o run_id criado."""

    reference_date = datetime.now(
        ZoneInfo("America/Sao_Paulo")
    ).date()

    with connect() as conn:
        client = FocusClient()

        run_id = ingest_focus(
            conn=conn,
            client=client,
            today=reference_date,
        )

        if run_id is None:
            raise RuntimeError(
                "Falha na ingestão Focus. Publicação cancelada."
            )

    return {
        "source": "focus",
        "reference_date": reference_date.isoformat(),
        "run_ids": [str(run_id)],
        "indicators_processed": 5,
    }
