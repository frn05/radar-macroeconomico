from radar.database import connect

QUERIES = {
    "Execuções por status (staging)": """
        SELECT status, COUNT(*)
        FROM staging.ingestion_run
        GROUP BY status
        ORDER BY status
    """,
    "Séries macroeconômicas": """
        SELECT codigo_serie, COUNT(*), MIN(data_ref), MAX(data_ref)
        FROM analytics.fato_indicador_macro
        GROUP BY codigo_serie
        ORDER BY codigo_serie
    """,
    "Expectativas Focus": """
        SELECT indicador, COUNT(*), MIN(data_pesquisa), MAX(data_pesquisa)
        FROM analytics.fato_expectativa_focus
        GROUP BY indicador
        ORDER BY indicador
    """,
    "Fatos anuais": """
        SELECT codigo_serie, ano, valor_anual, composition_method,
               months_included
        FROM analytics.fato_indicador_anual
        ORDER BY codigo_serie, ano
    """,
    "Auditoria de publicação": """
        SELECT source_name, status, COUNT(*),
               SUM(rows_read), SUM(rows_upserted)
        FROM analytics.fato_execucao_pipeline
        GROUP BY source_name, status
        ORDER BY source_name, status
    """,
}


def main():
    conn = connect()

    try:
        with conn.cursor() as cursor:
            for title, sql in QUERIES.items():
                print("\n" + "=" * 75)
                print(title)
                print("=" * 75)

                cursor.execute(sql)
                rows = cursor.fetchall()

                if not rows:
                    print("Nenhum registro encontrado.")
                    continue

                for row in rows:
                    print(row)

    finally:
        conn.close()


if __name__ == "__main__":
    main()
