"""Verificação somente de leitura da conexão Aurora DSQL."""

from radar.database import connect

EXPECTED_TABLES = {
    ("staging", "ingestion_run"),
    ("staging", "sgs_observation"),
    ("staging", "focus_observation"),
    ("analytics", "dim_serie"),
    ("analytics", "dim_calendario"),
    ("analytics", "fato_indicador_macro"),
    ("analytics", "fato_expectativa_focus"),
    ("analytics", "fato_indicador_anual"),
    ("analytics", "fato_execucao_pipeline"),
}


def main() -> None:
    print("Conectando ao Aurora DSQL...")

    with connect() as conn:
        print("Conexão IAM estabelecida.")

        version = conn.execute(
            "SELECT version()"
        ).fetchone()

        print(f"\nServidor: {version[0]}")

        tables = conn.execute(
            """
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_schema IN ('staging', 'analytics')
              AND table_type = 'BASE TABLE'
            ORDER BY table_schema, table_name
            """
        ).fetchall()

        found_tables = {(schema, table) for schema, table in tables}

        print("\nTABELAS ENCONTRADAS:")
        for schema, table in tables:
            print(f"  {schema}.{table}")

        missing = EXPECTED_TABLES - found_tables
        unexpected = found_tables - EXPECTED_TABLES

        print(f"\nTotal encontrado: {len(found_tables)}")
        print(f"Total esperado: {len(EXPECTED_TABLES)}")

        if missing:
            print("\nTABELAS AUSENTES:")
            for schema, table in sorted(missing):
                print(f"  {schema}.{table}")

        if unexpected:
            print("\nTABELAS ADICIONAIS:")
            for schema, table in sorted(unexpected):
                print(f"  {schema}.{table}")

        columns = conn.execute(
            """
            SELECT table_schema, table_name, column_name, data_type
            FROM information_schema.columns
            WHERE
                (table_schema = 'staging'
                 AND table_name IN (
                    'ingestion_run',
                    'sgs_observation',
                    'focus_observation'
                 ))
            ORDER BY table_schema, table_name, ordinal_position
            """
        ).fetchall()

        print("\nCOLUNAS DAS TABELAS DE INGESTÃO:")
        current_table = None

        for schema, table, column, data_type in columns:
            table_name = f"{schema}.{table}"

            if table_name != current_table:
                print(f"\n{table_name}")
                current_table = table_name

            print(f"  {column}: {data_type}")

        if missing:
            raise SystemExit(
                "\nFalha: existem tabelas esperadas ausentes."
            )

        print("\nVerificação de leitura concluída com sucesso.")


if __name__ == "__main__":
    main()
