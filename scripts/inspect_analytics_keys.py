"""Inspeciona chaves, índices e restrições do schema analytics."""

from radar.database import connect


def main():
    with connect() as conn:
        print("=" * 75)
        print("CHAVES PRIMÁRIAS E ÚNICAS")
        print("=" * 75)

        constraints = conn.execute(
            """
            SELECT
                tc.table_name,
                tc.constraint_name,
                tc.constraint_type,
                string_agg(kcu.column_name, ', ' ORDER BY kcu.ordinal_position)
            FROM information_schema.table_constraints tc
            LEFT JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.table_schema = kcu.table_schema
                AND tc.table_name = kcu.table_name
            WHERE tc.table_schema = 'analytics'
              AND tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE')
            GROUP BY
                tc.table_name,
                tc.constraint_name,
                tc.constraint_type
            ORDER BY tc.table_name, tc.constraint_type
            """
        ).fetchall()

        for row in constraints:
            print(
                f"{row[0]}.{row[1]} | {row[2]} | "
                f"({row[3] or 'sem colunas'})"
            )

        print("\n" + "=" * 75)
        print("ÍNDICES")
        print("=" * 75)

        indexes = conn.execute(
            """
            SELECT tablename, indexname, indexdef
            FROM pg_indexes
            WHERE schemaname = 'analytics'
            ORDER BY tablename, indexname
            """
        ).fetchall()

        for table, name, definition in indexes:
            print(f"\n{table}.{name}")
            print(f"  {definition}")

        print("\n" + "=" * 75)
        print("RESTRIÇÕES CHECK")
        print("=" * 75)

        checks = conn.execute(
            """
            SELECT
                tc.table_name,
                tc.constraint_name,
                cc.check_clause
            FROM information_schema.table_constraints tc
            JOIN information_schema.check_constraints cc
              ON tc.constraint_name = cc.constraint_name
             AND tc.constraint_schema = cc.constraint_schema
            WHERE tc.table_schema = 'analytics'
              AND tc.constraint_type = 'CHECK'
            ORDER BY tc.table_name
            """
        ).fetchall()

        for row in checks:
            print(f"{row[0]}.{row[1]}: {row[2]}")

        if not checks:
            print("Nenhuma restrição CHECK encontrada.")


if __name__ == "__main__":
    main()
