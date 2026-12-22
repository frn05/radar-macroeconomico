from __future__ import annotations

import random
import time
from collections.abc import Callable
from typing import TypeVar

import psycopg

T = TypeVar("T")

RETRYABLE_SQLSTATES = {
    "40001",  # Serialization failure / OCC
    "XX000",  # Server unavailable, conforme orientação AWS
}


def run_transaction[T](
    conn: psycopg.Connection,
    operation: Callable[[psycopg.Connection], T],
    *,
    max_attempts: int = 5,
    base_delay: float = 0.25,
    max_delay: float = 5.0,
    sleep: Callable[[float], None] = time.sleep,
    random_value: Callable[[], float] = random.random,
) -> T:
    """Executa novamente a transação inteira em erros transitórios."""

    if max_attempts < 1:
        raise ValueError("max_attempts precisa ser pelo menos 1.")

    if base_delay < 0 or max_delay < 0:
        raise ValueError("Os intervalos de espera não podem ser negativos.")

    for attempt in range(1, max_attempts + 1):
        try:
            with conn.transaction():
                return operation(conn)

        except psycopg.Error as exc:
            sqlstate = exc.sqlstate

            if (
                sqlstate not in RETRYABLE_SQLSTATES
                or attempt == max_attempts
            ):
                raise

            delay = min(
                base_delay * (2 ** (attempt - 1)),
                max_delay,
            )

            # Jitter evita que execuções concorrentes repitam juntas.
            delay *= 0.5 + random_value()

            sleep(delay)

    raise RuntimeError("Fluxo de retry terminou inesperadamente.")
