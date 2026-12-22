
"""Valida a estrutura do Aurora DSQL."""

import sys

import boto3
import psycopg


def main():
    if len(sys.argv) != 2:
        sys.exit("Uso: python scripts/validate_schema.py <endpoint>")

    host = sys.argv[1]
    region = host.split(".dsql.")[1].split(".")[0]

    client = boto3.client("dsql", region_name=region)

    token = client.generate_db_connect_admin_auth_token(
        Hostname=host,
        Region=region,
    )

    with psycopg.connect(
        host=host,
        port=5432,
        dbname="postgres",
        user="admin",
        password=token,
        sslmode="require",
        autocommit=True,
    ) as conn:

        print("\nTABELAS:")
        rows = conn.execute("""
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_schema IN ('staging', 'analytics')
              AND table_type = 'BASE TABLE'
            ORDER BY table_schema, table_name
        """).fetchall()

        for schema, table in rows:
            print(f"{schema}.{table}")

        print(f"\nTotal de tabelas: {len(rows)}")

        print("\nJOBS DE ÍNDICES:")
        try:
            jobs = conn.execute(
                "SELECT * FROM sys.jobs"
            ).fetchall()

            for job in jobs:
                print(job)

        except Exception as exc:
            print(f"Não foi possível consultar sys.jobs: {exc}")


if __name__ == "__main__":
    main()
