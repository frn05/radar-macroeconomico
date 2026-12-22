from radar.database import connect


def main() -> None:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT
                column_name,
                data_type,
                is_nullable,
                column_default
            FROM information_schema.columns
            WHERE table_schema = 'staging'
              AND table_name = 'ingestion_run'
            ORDER BY ordinal_position
            """
        ).fetchall()

        print("ESTRUTURA DE staging.ingestion_run\n")

        for name, data_type, nullable, default in rows:
            print(
                f"{name:<22} "
                f"{data_type:<25} "
                f"nullable={nullable:<3} "
                f"default={default}"
            )


if __name__ == "__main__":
    main()
