from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb

from radar.contracts.models import FocusObservation, SGSObservation
from radar.repository import (
    create_ingestion_run,
    mark_run_staged,
    stage_focus_observations,
    stage_sgs_observations,
)


class FakeCursor:
    def __init__(self):
        self.executions = []
        self.batch_executions = []
        self.rowcount = -1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, sql, params=None):
        self.executions.append((sql, params))

    def executemany(self, sql, params):
        batch = list(params)
        self.batch_executions.append((sql, batch))
        self.rowcount = len(batch)


class FakeConnection:
    def __init__(self):
        self.cursors = []

    def cursor(self):
        cursor = FakeCursor()
        self.cursors.append(cursor)
        return cursor


@pytest.fixture
def fake_transaction(monkeypatch):
    calls = []

    def execute(conn, operation, **kwargs):
        calls.append(operation)
        return operation(conn)

    monkeypatch.setattr(
        "radar.repository.run_transaction",
        execute,
    )

    return calls


def make_sgs_rows(count):
    timestamp = datetime.now(UTC)
    start = date(2025, 1, 1)

    return [
        SGSObservation(
            codigo_serie="432",
            data_ref=start + timedelta(days=index),
            valor=Decimal("14.900000"),
            valor_origem="14.90",
            source_hash=f"{index:064x}",
            extracted_at=timestamp,
            source_payload={
                "CodigoSerie": 432,
                "Valor": 14.90,
                "index": index,
            },
        )
        for index in range(count)
    ]


def make_focus_rows(count):
    timestamp = datetime.now(UTC)

    return [
        FocusObservation(
            indicador="IPCA",
            data_pesquisa=date(2026, 12, 10) + timedelta(days=index),
            data_referencia_ano=2027,
            base_calculo=0,
            media=Decimal("4.500000"),
            mediana=Decimal("4.400000"),
            desvio_padrao=Decimal("0.100000"),
            minimo=Decimal("4.200000"),
            maximo=Decimal("4.800000"),
            numero_respondentes=100,
            source_hash=f"{index:064x}",
            extracted_at=timestamp,
            source_payload={"Indicador": "IPCA", "index": index},
        )
        for index in range(count)
    ]


def test_create_ingestion_run(fake_transaction):
    conn = FakeConnection()
    run_id = uuid4()

    from radar.contracts.models import RunMetadata

    metadata = RunMetadata(
        run_id=run_id,
        source_name="sgs",
        source_series_id="432",
        window_start=date(2026, 1, 1),
        window_end=date(2026, 12, 17),
        lookback_days=30,
        attempt=1,
    )

    create_ingestion_run(conn, metadata)

    assert len(fake_transaction) == 1
    assert len(conn.cursors) == 1
    assert len(conn.cursors[0].executions) == 1

    sql, params = conn.cursors[0].executions[0]

    assert "staging.ingestion_run" in sql
    assert "INSERT INTO staging.ingestion_run" in sql
    assert "ON CONFLICT" not in sql
    assert params[0] == run_id
    assert params[1] == "sgs"
    assert params[2] == "432"
    assert params[5] == "RUNNING"
    assert isinstance(params[-1], Jsonb)
    assert params[-1].obj["lookback_days"] == 30


def test_stage_sgs_observations_splits_batches(fake_transaction):
    conn = FakeConnection()
    rows = make_sgs_rows(1201)
    run_id = uuid4()

    staged = stage_sgs_observations(
        conn,
        run_id,
        rows,
        batch_size=500,
    )

    assert staged == 1201
    assert len(fake_transaction) == 3
    assert len(conn.cursors) == 3

    batch_sizes = [
        len(cursor.batch_executions[0][1])
        for cursor in conn.cursors
    ]

    assert batch_sizes == [500, 500, 201]

    sql, params = conn.cursors[0].batch_executions[0]

    assert "staging.sgs_observation" in sql
    assert "ON CONFLICT" in sql
    assert params[0][0] == run_id
    assert params[0][1] == "432"
    assert isinstance(params[0][-1], Jsonb)


def test_stage_focus_observations(fake_transaction):
    conn = FakeConnection()
    rows = make_focus_rows(2)
    run_id = uuid4()

    staged = stage_focus_observations(conn, run_id, rows)

    assert staged == 2
    assert len(fake_transaction) == 1

    sql, params = conn.cursors[0].batch_executions[0]

    assert "staging.focus_observation" in sql
    assert "ON CONFLICT" in sql
    assert len(params) == 2
    assert params[0][0] == run_id
    assert params[0][1] == "IPCA"
    assert params[0][4] == 0
    assert params[0][5] == Decimal("4.500000")
    assert isinstance(params[0][-1], Jsonb)


def test_empty_batch_does_not_open_transaction(fake_transaction):
    conn = FakeConnection()

    staged = stage_sgs_observations(
        conn,
        uuid4(),
        [],
    )

    assert staged == 0
    assert len(fake_transaction) == 0
    assert len(conn.cursors) == 0


def test_rejects_batch_size_above_limit(fake_transaction):
    conn = FakeConnection()

    with pytest.raises(ValueError, match="batch_size"):
        stage_sgs_observations(
            conn,
            uuid4(),
            make_sgs_rows(1),
            batch_size=1001,
        )

    assert len(fake_transaction) == 0


def test_rejects_record_larger_than_batch_limit(fake_transaction):
    conn = FakeConnection()
    rows = make_sgs_rows(1)

    with pytest.raises(ValueError, match="excede sozinho"):
        stage_sgs_observations(
            conn,
            uuid4(),
            rows,
            max_batch_bytes=10,
        )

    assert len(fake_transaction) == 0


def test_mark_run_staged(fake_transaction):
    conn = FakeConnection()
    run_id = uuid4()

    mark_run_staged(
        conn,
        run_id,
        rows_extracted=100,
        rows_staged=95,
        rows_rejected=5,
        payload_hash="a" * 64,
    )

    assert len(fake_transaction) == 1

    sql, params = conn.cursors[0].executions[0]

    assert "UPDATE staging.ingestion_run" in sql
    assert params[0] == "STAGED"
    assert params[1] == 100
    assert params[2] == 95
    assert params[3] == 5
    assert params[4] == "a" * 64
    assert params[-1] == run_id


def test_mark_empty_run(fake_transaction):
    conn = FakeConnection()

    mark_run_staged(
        conn,
        uuid4(),
        rows_extracted=0,
        rows_staged=0,
        rows_rejected=0,
        payload_hash="b" * 64,
    )

    _, params = conn.cursors[0].executions[0]

    assert params[0] == "EMPTY"


def test_mark_run_rejects_inconsistent_counts(fake_transaction):
    conn = FakeConnection()

    with pytest.raises(ValueError, match="superar"):
        mark_run_staged(
            conn,
            uuid4(),
            rows_extracted=10,
            rows_staged=8,
            rows_rejected=5,
            payload_hash="a" * 64,
        )

    assert len(fake_transaction) == 0


def test_mark_run_rejects_invalid_hash(fake_transaction):
    conn = FakeConnection()

    with pytest.raises(ValueError, match="SHA-256"):
        mark_run_staged(
            conn,
            uuid4(),
            rows_extracted=1,
            rows_staged=1,
            rows_rejected=0,
            payload_hash="invalid",
        )

    assert len(fake_transaction) == 0
def test_stage_sgs_returns_actual_inserted_count(fake_transaction):
    conn = FakeConnection()
    rows = make_sgs_rows(2)

    def execute_with_conflict(connection, operation, **kwargs):
        result = operation(connection)

        # Simula uma linha ignorada pelo ON CONFLICT.
        return 1 if result == 2 else result

    import radar.repository

    original = radar.repository.run_transaction

    radar.repository.run_transaction = execute_with_conflict

    try:
        staged = stage_sgs_observations(
            conn,
            uuid4(),
            rows,
            batch_size=500,
        )
    finally:
        radar.repository.run_transaction = original

    assert staged == 1
