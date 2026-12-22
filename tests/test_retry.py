import psycopg
import pytest

from radar.retry import run_transaction


class FakeTransaction:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


class FakeConnection:
    def __init__(self):
        self.transaction_count = 0

    def transaction(self):
        self.transaction_count += 1
        return FakeTransaction()


def test_retries_serialization_failure():
    conn = FakeConnection()
    attempts = []
    delays = []

    def operation(connection):
        attempts.append(connection)

        if len(attempts) == 1:
            raise psycopg.errors.SerializationFailure(
                "Simulated OCC conflict"
            )

        return "success"

    result = run_transaction(
        conn,
        operation,
        max_attempts=3,
        base_delay=0.1,
        sleep=delays.append,
        random_value=lambda: 0.5,
    )

    assert result == "success"
    assert len(attempts) == 2
    assert conn.transaction_count == 2
    assert delays == [pytest.approx(0.1)]


def test_does_not_retry_non_transient_error():
    conn = FakeConnection()
    attempts = []

    def operation(connection):
        attempts.append(connection)
        raise psycopg.errors.UniqueViolation("Duplicate key")

    with pytest.raises(psycopg.errors.UniqueViolation):
        run_transaction(
            conn,
            operation,
            max_attempts=3,
            sleep=lambda _: None,
        )

    assert len(attempts) == 1
    assert conn.transaction_count == 1


def test_stops_after_max_attempts():
    conn = FakeConnection()
    attempts = []

    def operation(connection):
        attempts.append(connection)
        raise psycopg.errors.SerializationFailure(
            "Persistent OCC conflict"
        )

    with pytest.raises(psycopg.errors.SerializationFailure):
        run_transaction(
            conn,
            operation,
            max_attempts=3,
            sleep=lambda _: None,
        )

    assert len(attempts) == 3
    assert conn.transaction_count == 3


def test_rejects_invalid_max_attempts():
    conn = FakeConnection()

    with pytest.raises(ValueError, match="max_attempts"):
        run_transaction(
            conn,
            lambda connection: None,
            max_attempts=0,
        )
