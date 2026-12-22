import pytest

from radar.staging_cleanup import delete_run

UUID = "00000000-0000-0000-0000-000000000001"


class FakeConn:
    """Simula autocommit: cada execute é uma transação."""

    def __init__(self, rows):
        self.rows, self.deleted = rows, []

    def execute(self, sql, params):
        assert params[0] == UUID
        count = min(self.rows, params[-1])
        self.rows -= count
        self.deleted.append(count)
        return type("Cursor", (), {"rowcount": count})()


def test_deletes_in_batches_below_limit():
    conn = FakeConn(7200)
    assert delete_run(conn, "staging.sgs_observation", UUID, batch_size=1000) == 7200
    assert max(conn.deleted) == 1000 and conn.rows == 0


@pytest.mark.parametrize("table,size", [("analytics.dim_serie", 10),
                                        ("staging.sgs_observation", 3000)])
def test_rejects_unsafe_arguments(table, size):
    with pytest.raises(ValueError):
        delete_run(FakeConn(1), table, UUID, batch_size=size)
