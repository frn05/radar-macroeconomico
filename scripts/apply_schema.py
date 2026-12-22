
"""Aplica sql/schema.sql no Aurora DSQL, um comando por transação."""

import sys
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[1] / "sql" / "schema.sql"


def statements(sql: str) -> list[str]:
    """Divide o schema em comandos SQL separados por ponto e vírgula."""
    code = "\n".join(line.split("--")[0] for line in sql.splitlines())
    return [part.strip() for part in code.split(";") if part.strip()]


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("uso: python scripts/apply_schema.py <endpoint-do-cluster>")

    host = sys.argv[1]

    # Descobre a região diretamente pelo endpoint do Aurora DSQL.
    try:
        region = host.split(".dsql.")[1].split(".")[0]
    except IndexError:
        sys.exit("Não foi possível identificar a região pelo endpoint informado.")

    import boto3
    import psycopg

    print(f"Endpoint: {host}")
    print(f"Região identificada: {region}")
    print("Gerando token de autenticação...")

    client = boto3.client("dsql", region_name=region)

    token = client.generate_db_connect_admin_auth_token(
        Hostname=host,
        Region=region,
    )

    print("Conectando ao Aurora DSQL...")

    with psycopg.connect(
        host=host,
        port=5432,
        dbname="postgres",
        user="admin",
        password=token,
        sslmode="require",
        autocommit=True,
    ) as conn:
        sql_statements = statements(SCHEMA.read_text(encoding="utf-8"))

        for number, statement in enumerate(sql_statements, 1):
            print(f"{number:>2}. {statement.splitlines()[0]}")
            conn.execute(statement)

    print(f"\nSchema aplicado com sucesso em {region}.")
    print("Índices ASYNC podem continuar sendo construídos em segundo plano.")
    print("Verifique o progresso em sys.jobs.")


if __name__ == "__main__":
    main()
