"""Inspeciona as estruturas analíticas do Aurora DSQL."""

from radar.database import connect

TABLES = [
    "dim_serie",
    "dim_calendario",
    "fato_indicador_macro",
    "fato_expectativa_focus",
    "fato_indicador_anual",
    "fato_execucao_pipeline",
]


def main():
    with connect() as conn:
        for table in TABLES:
            print("\n" + "=" * 70)
            print(f"ANALYTICS.{table}")
            print("=" * 70)

            rows = conn.execute(
                """
                SELECT
                    column_name,
                    data_type,
                    is_nullable,
                    column_default
                FROM information_schema.columns
                WHERE table_schema = 'analytics'
                  AND table_name = %s
                ORDER BY ordinal_position
                """,
                (table,),
            ).fetchall()

            for name, data_type, nullable, default in rows:
                print(
                    f"{name:<30} {data_type:<25} "
                    f"nullable={nullable:<3} default={default}"
                )

            if not rows:
                print("Nenhuma coluna encontrada.")


if __name__ == "__main__":
    main()
