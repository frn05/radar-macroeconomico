"""Publicação idempotente dos dados de staging para analytics."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from radar.retry import run_transaction

BATCH_SIZE = 500

SERIES = {
    "12": {
        "fonte": "BCB_SGS",
        "nome": "CDI",
        "periodicidade": "DIARIA",
        "unidade": "% a.d.",
        "categoria": "JUROS",
    },
    "432": {
        "fonte": "BCB_SGS",
        "nome": "Meta Selic",
        "periodicidade": "DIARIA",
        "unidade": "% a.a.",
        "categoria": "JUROS",
    },
    "1": {
        "fonte": "BCB_SGS",
        "nome": "Dólar comercial - venda",
        "periodicidade": "DIARIA",
        "unidade": "BRL/USD",
        "categoria": "CAMBIO",
    },
    "10813": {
        "fonte": "BCB_SGS",
        "nome": "Dólar comercial - compra",
        "periodicidade": "DIARIA",
        "unidade": "BRL/USD",
        "categoria": "CAMBIO",
    },
    "433": {
        "fonte": "BCB_SGS",
        "nome": "IPCA",
        "periodicidade": "MENSAL",
        "unidade": "%",
        "categoria": "INFLACAO",
    },
    "189": {
        "fonte": "BCB_SGS",
        "nome": "IGP-M",
        "periodicidade": "MENSAL",
        "unidade": "%",
        "categoria": "INFLACAO",
    },
    "7326": {
        "fonte": "BCB_SGS",
        "nome": "PIB real",
        "periodicidade": "ANUAL",
        "unidade": "%",
        "categoria": "ATIVIDADE_ECONOMICA",
    },
}


def _chunks(items: list[Any], size: int = BATCH_SIZE):
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _execute_batches(
    conn: psycopg.Connection,
    sql: str,
    rows: list[tuple],
) -> int:
    """Executa lotes em transações independentes, com retry OCC."""
    affected = 0

    for batch in _chunks(rows):
        def operation(session, current_batch=batch):
            with session.cursor() as cursor:
                cursor.executemany(sql, current_batch)
                return max(cursor.rowcount, 0)

        affected += run_transaction(conn, operation)

    return affected


def _load_runs(
    conn: psycopg.Connection,
    run_ids: list[UUID] | None = None,
) -> list[tuple]:
    if run_ids:
        return conn.execute(
            """
            SELECT run_id, source_name, source_series_id,
                   status, rows_extracted, started_at, completed_at
            FROM staging.ingestion_run
            WHERE run_id = ANY(%s)
              AND status IN ('STAGED', 'EMPTY')
            ORDER BY started_at
            """,
            (run_ids,),
        ).fetchall()

    return conn.execute(
        """
        SELECT run_id, source_name, source_series_id,
               status, rows_extracted, started_at, completed_at
        FROM staging.ingestion_run
        WHERE status IN ('STAGED', 'EMPTY')
        ORDER BY started_at
        """
    ).fetchall()


def _publish_series(conn: psycopg.Connection) -> int:
    now = datetime.now(UTC)

    rows = [
        (
            code,
            item["fonte"],
            item["nome"],
            item["periodicidade"],
            item["unidade"],
            item["categoria"],
            True,
            Jsonb({"codigo_sgs": code}),
            now,
        )
        for code, item in SERIES.items()
    ]

    sql = """
        INSERT INTO analytics.dim_serie (
            codigo_serie, fonte, nome, periodicidade, unidade,
            categoria, is_active, metadata, updated_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (codigo_serie) DO UPDATE SET
            fonte = EXCLUDED.fonte,
            nome = EXCLUDED.nome,
            periodicidade = EXCLUDED.periodicidade,
            unidade = EXCLUDED.unidade,
            categoria = EXCLUDED.categoria,
            is_active = EXCLUDED.is_active,
            metadata = EXCLUDED.metadata,
            updated_at = EXCLUDED.updated_at
    """
    return _execute_batches(conn, sql, rows)


def _publish_calendar(
    conn: psycopg.Connection,
    dates: set[date],
) -> int:
    rows = []

    for value in sorted(dates):
        weekday = value.isoweekday()
        rows.append(
            (
                value,
                value.year,
                (value.month - 1) // 3 + 1,
                value.month,
                weekday,
                weekday <= 5,
            )
        )

    sql = """
        INSERT INTO analytics.dim_calendario (
            data_ref, ano, trimestre, mes, dia_semana,
            is_dia_util_aprox
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (data_ref) DO UPDATE SET
            ano = EXCLUDED.ano,
            trimestre = EXCLUDED.trimestre,
            mes = EXCLUDED.mes,
            dia_semana = EXCLUDED.dia_semana,
            is_dia_util_aprox = EXCLUDED.is_dia_util_aprox
    """
    return _execute_batches(conn, sql, rows)


def _load_sgs(
    conn: psycopg.Connection,
    run_ids: list[UUID],
) -> list[tuple]:
    if not run_ids:
        return []

    return conn.execute(
        """
        SELECT
            source_series_id, data_ref, valor, source_hash,
            extracted_at, run_id
        FROM staging.sgs_observation
        WHERE run_id = ANY(%s)
        ORDER BY extracted_at
        """,
        (run_ids,),
    ).fetchall()


def _load_focus(
    conn: psycopg.Connection,
    run_ids: list[UUID],
) -> list[tuple]:
    if not run_ids:
        return []

    return conn.execute(
        """
        SELECT
            indicador, data_pesquisa, data_referencia_ano,
            base_calculo, media, mediana, desvio_padrao,
            minimo, maximo, numero_respondentes,
            source_hash, extracted_at, run_id
        FROM staging.focus_observation
        WHERE run_id = ANY(%s)
        ORDER BY extracted_at
        """,
        (run_ids,),
    ).fetchall()


def _deduplicate(
    rows: list[tuple],
    key_indexes: tuple[int, ...],
    timestamp_index: int,
) -> list[tuple]:
    """Mantém a versão mais recente de cada chave natural."""
    latest = {}

    for row in rows:
        key = tuple(row[index] for index in key_indexes)
        current = latest.get(key)

        if current is None or row[timestamp_index] >= current[timestamp_index]:
            latest[key] = row

    return list(latest.values())


def _publish_macro(
    conn: psycopg.Connection,
    rows: list[tuple],
) -> int:
    deduplicated = _deduplicate(rows, (0, 1), 4)
    now = datetime.now(UTC)

    values = [
        (code, data_ref, value, extracted_at or now, source_hash, run_id)
        for code, data_ref, value, source_hash, extracted_at, run_id
        in deduplicated
    ]

    sql = """
        INSERT INTO analytics.fato_indicador_macro (
            codigo_serie, data_ref, valor, ingested_at,
            source_hash, run_id
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (codigo_serie, data_ref) DO UPDATE SET
            valor = EXCLUDED.valor,
            ingested_at = EXCLUDED.ingested_at,
            source_hash = EXCLUDED.source_hash,
            run_id = EXCLUDED.run_id
    """
    return _execute_batches(conn, sql, values)


def _publish_focus(
    conn: psycopg.Connection,
    rows: list[tuple],
) -> int:
    deduplicated = _deduplicate(rows, (0, 1, 2, 3), 11)
    now = datetime.now(UTC)

    values = [
        (
            indicador, data_pesquisa, ano, base,
            media, mediana, desvio, minimo, maximo, respondents,
            extracted_at or now, source_hash, run_id,
        )
        for (
            indicador, data_pesquisa, ano, base,
            media, mediana, desvio, minimo, maximo, respondents,
            source_hash, extracted_at, run_id,
        ) in deduplicated
    ]

    sql = """
        INSERT INTO analytics.fato_expectativa_focus (
            indicador, data_pesquisa, data_referencia_ano,
            base_calculo, media, mediana, desvio_padrao,
            minimo, maximo, numero_respondentes,
            ingested_at, source_hash, run_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s)
        ON CONFLICT (
            indicador, data_pesquisa, data_referencia_ano, base_calculo
        ) DO UPDATE SET
            media = EXCLUDED.media,
            mediana = EXCLUDED.mediana,
            desvio_padrao = EXCLUDED.desvio_padrao,
            minimo = EXCLUDED.minimo,
            maximo = EXCLUDED.maximo,
            numero_respondentes = EXCLUDED.numero_respondentes,
            ingested_at = EXCLUDED.ingested_at,
            source_hash = EXCLUDED.source_hash,
            run_id = EXCLUDED.run_id
    """
    return _execute_batches(conn, sql, values)


def _annual_hash(hashes: list[str]) -> str:
    payload = "|".join(sorted(hashes))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _calculate_annual(
    sgs_rows: list[tuple],
) -> list[tuple]:
    """Calcula IPCA/IGP-M completos e preserva o PIB anual da fonte."""
    grouped: dict[tuple[str, int], list[tuple]] = defaultdict(list)

    for row in sgs_rows:
        code, reference_date = row[0], row[1]
        if code in {"433", "189"}:
            grouped[(code, reference_date.year)].append(row)

    results = []
    now = datetime.now(UTC)

    for (code, year), observations in grouped.items():
        by_month = {row[1].month: row for row in observations}

        if len(by_month) != 12 or set(by_month) != set(range(1, 13)):
            continue

        factor = Decimal("1")
        for month in range(1, 13):
            monthly_rate = Decimal(str(by_month[month][2]))
            factor *= Decimal("1") + monthly_rate / Decimal("100")

        annual_rate = (factor - Decimal("1")) * Decimal("100")
        ordered = [by_month[month] for month in range(1, 13)]
        latest = max(ordered, key=lambda row: row[4] or now)

        results.append(
            (
                code,
                year,
                annual_rate,
                "geometric_monthly_compound",
                12,
                now,
                _annual_hash([row[3] for row in ordered]),
                latest[5],
            )
        )

    # PIB real: valor anual publicado diretamente pelo SGS.
    pib_rows = [row for row in sgs_rows if row[0] == "7326"]
    pib_latest = _deduplicate(pib_rows, (0, 1), 4)

    for row in pib_latest:
        results.append(
            (
                row[0],
                row[1].year,
                row[2],
                "source_reported",
                1,
                now,
                row[3],
                row[5],
            )
        )

    return results


def _publish_annual(
    conn: psycopg.Connection,
    rows: list[tuple],
) -> int:
    sql = """
        INSERT INTO analytics.fato_indicador_anual (
            codigo_serie, ano, valor_anual, composition_method,
            months_included, calculated_at, source_hash, run_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (codigo_serie, ano) DO UPDATE SET
            valor_anual = EXCLUDED.valor_anual,
            composition_method = EXCLUDED.composition_method,
            months_included = EXCLUDED.months_included,
            calculated_at = EXCLUDED.calculated_at,
            source_hash = EXCLUDED.source_hash,
            run_id = EXCLUDED.run_id
    """
    return _execute_batches(conn, sql, rows)


def _publish_audit(
    conn: psycopg.Connection,
    runs: list[tuple],
    rows_by_run: dict[UUID, int],
) -> int:
    now = datetime.now(UTC)
    values = []

    for (
        run_id, source_name, _series_id, _status,
        rows_extracted, started_at, completed_at,
    ) in runs:
        end = completed_at or now
        duration_ms = max(
            int((end - started_at).total_seconds() * 1000), 0
        )
        values.append(
            (
                run_id,
                source_name,
                (
                    "PUBLISHED" if rows_by_run.get(run_id, 0)
                    else ("SUPERSEDED" if rows_extracted > 0 else "EMPTY")
                ),
                rows_extracted,
                rows_by_run.get(run_id, 0),
                duration_ms,
                None,
                end,
            )
        )

    sql = """
        INSERT INTO analytics.fato_execucao_pipeline (
            run_id, source_name, status, rows_read,
            rows_upserted, duration_ms, error_message, executed_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (run_id) DO UPDATE SET
            source_name = EXCLUDED.source_name,
            status = EXCLUDED.status,
            rows_read = EXCLUDED.rows_read,
            rows_upserted = EXCLUDED.rows_upserted,
            duration_ms = EXCLUDED.duration_ms,
            error_message = EXCLUDED.error_message,
            executed_at = EXCLUDED.executed_at
    """
    return _execute_batches(conn, sql, values)


def publish_staged_runs(
    conn: psycopg.Connection,
    run_ids: list[UUID] | None = None,
) -> dict[str, int]:
    """Publica execuções STAGED/EMPTY do staging para analytics."""
    runs = _load_runs(conn, run_ids)

    if not runs:
        return {
            "runs": 0,
            "series": 0,
            "calendar": 0,
            "macro": 0,
            "focus": 0,
            "annual": 0,
            "audit": 0,
        }

    selected_ids = [row[0] for row in runs]
    sgs_rows = _load_sgs(conn, selected_ids)
    focus_rows = _load_focus(conn, selected_ids)

    # Encerra a transação de leitura antes das transações de escrita.
    conn.commit()

    dates = {row[1] for row in sgs_rows}
    dates.update(row[1] for row in focus_rows)

    # Evita datas duplicadas e preserva a versão mais recente.
    sgs_dedup = _deduplicate(sgs_rows, (0, 1), 4)
    focus_dedup = _deduplicate(focus_rows, (0, 1, 2, 3), 11)

    macro_count = _publish_macro(conn, sgs_dedup)
    focus_count = _publish_focus(conn, focus_dedup)
    series_count = _publish_series(conn)
    calendar_count = _publish_calendar(conn, dates)

    annual_rows = _calculate_annual(sgs_dedup)
    annual_count = _publish_annual(conn, annual_rows)

    # A auditoria registra a quantidade de fatos publicados por execução.
    rows_by_run: dict[UUID, int] = defaultdict(int)
    for row in sgs_dedup:
        rows_by_run[row[5]] += 1
    for row in focus_dedup:
        rows_by_run[row[12]] += 1

    for row in annual_rows:
        rows_by_run[row[7]] += 1

    audit_count = _publish_audit(conn, runs, rows_by_run)

    conn.commit()

    return {
        "runs": len(runs),
        "series": series_count,
        "calendar": calendar_count,
        "macro": macro_count,
        "focus": focus_count,
        "annual": annual_count,
        "audit": audit_count,
    }
