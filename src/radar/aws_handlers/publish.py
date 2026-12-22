"""Lambda responsável pela publicação staging -> analytics."""

from uuid import UUID

from radar.database import connect
from radar.publishing import publish_staged_runs

EXPECTED_RUNS = {
    "sgs": 7,
    "focus": 1,
}

EXPECTED_INDICATORS = 5


def handler(event: dict, context: object) -> dict:
    """Publica exclusivamente os oito runs recebidos do Step Functions."""

    ingestion_results = event.get("ingestion_results")

    if not isinstance(ingestion_results, list) or len(ingestion_results) != 2:
        raise ValueError(
            "Esperados exatamente dois resultados: SGS e Focus."
        )

    results_by_source = {}

    for result in ingestion_results:
        if not isinstance(result, dict):
            raise ValueError("Resultado de ingestão inválido.")

        source = result.get("source")

        if source not in EXPECTED_RUNS:
            raise ValueError(f"Fonte não reconhecida: {source}")

        if source in results_by_source:
            raise ValueError(f"Fonte duplicada: {source}")

        results_by_source[source] = result

    if set(results_by_source) != {"sgs", "focus"}:
        raise ValueError("As fontes SGS e Focus são obrigatórias.")

    run_ids = []

    for source, expected_count in EXPECTED_RUNS.items():
        result = results_by_source[source]
        source_run_ids = result.get("run_ids")

        if (
            not isinstance(source_run_ids, list)
            or len(source_run_ids) != expected_count
        ):
            raise ValueError(
                f"{source}: esperados {expected_count} run_ids."
            )

        if source == "sgs":
            if result.get("series_processed") != 7:
                raise ValueError(
                    "A ingestão SGS não confirmou as sete séries."
                )

        if source == "focus":
            if result.get("indicators_processed") != EXPECTED_INDICATORS:
                raise ValueError(
                    "A ingestão Focus não confirmou os cinco indicadores."
                )

        for value in source_run_ids:
            if not isinstance(value, str):
                raise ValueError(
                    f"run_id inválido recebido de {source}."
                )

            try:
                run_ids.append(UUID(value))
            except ValueError as exc:
                raise ValueError(
                    f"UUID inválido recebido de {source}: {value}"
                ) from exc

    if len(run_ids) != len(set(run_ids)):
        raise ValueError("A execução contém run_ids duplicados.")

    with connect() as conn:
        publication = publish_staged_runs(
            conn,
            run_ids=run_ids,
        )

    return {
        "status": "PUBLISHED",
        "runs_received": len(run_ids),
        "publication": publication,
    }
