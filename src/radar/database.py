from __future__ import annotations

import os
import re
from dataclasses import dataclass

import boto3
import psycopg

_ENDPOINT_PATTERN = re.compile(
    r"\.dsql\.([a-z0-9-]+)\.",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DSQLConfig:
    host: str
    region: str
    port: int = 5432
    dbname: str = "postgres"
    user: str = "admin"
    connect_timeout: int = 15

    @classmethod
    def from_env(cls) -> DSQLConfig:
        host = os.getenv("RADAR_DSQL_HOST", "").strip()

        if not host:
            raise ValueError(
                "Defina a variável de ambiente RADAR_DSQL_HOST."
            )

        match = _ENDPOINT_PATTERN.search(host)

        if not match:
            raise ValueError(
                "Endpoint Aurora DSQL inválido. "
                "Esperado um endereço contendo .dsql.REGION."
            )

        inferred_region = match.group(1)
        region = os.getenv("RADAR_AWS_REGION", inferred_region).strip()

        return cls(
            host=host,
            region=region,
            port=int(os.getenv("RADAR_DSQL_PORT", "5432")),
            dbname=os.getenv("RADAR_DSQL_DATABASE", "postgres"),
            user=os.getenv("RADAR_DSQL_USER", "admin"),
            connect_timeout=int(
                os.getenv("RADAR_DSQL_CONNECT_TIMEOUT", "15")
            ),
        )


def connect(config: DSQLConfig | None = None) -> psycopg.Connection:
    """Abre uma conexão IAM autenticada com Aurora DSQL."""
    settings = config or DSQLConfig.from_env()

    session = boto3.Session(region_name=settings.region)
    client = session.client("dsql")

    token = client.generate_db_connect_admin_auth_token(
        Hostname=settings.host,
        Region=settings.region,
    )

    return psycopg.connect(
        host=settings.host,
        port=settings.port,
        dbname=settings.dbname,
        user=settings.user,
        password=token,
        sslmode="require",
        connect_timeout=settings.connect_timeout,
        autocommit=False,
    )
