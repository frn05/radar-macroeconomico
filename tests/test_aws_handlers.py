from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from radar.aws_handlers import focus, publish, sgs


@pytest.fixture
def fake_connection(monkeypatch):
    connection = MagicMock()
    context_manager = MagicMock()
    context_manager.__enter__.return_value = connection
    context_manager.__exit__.return_value = False

    monkeypatch.setattr(
        "radar.aws_handlers.sgs.connect",
        lambda: context_manager,
    )
    monkeypatch.setattr(
        "radar.aws_handlers.focus.connect",
        lambda: context_manager,
    )
    monkeypatch.setattr(
        "radar.aws_handlers.publish.connect",
        lambda: context_manager,
    )

    return connection


def test_sgs_handler_processes_all_series(monkeypatch, fake_connection):
    expected_ids = [uuid4() for _ in range(7)]
    generated_ids = iter(expected_ids)

    monkeypatch.setattr(
        sgs,
        "ingest_sgs_series",
        lambda **kwargs: next(generated_ids),
    )

    result = sgs.handler({}, None)

    assert result["source"] == "sgs"
    assert result["series_processed"] == 7
    assert len(result["run_ids"]) == 7
    assert result["run_ids"] == [str(value) for value in expected_ids]


def test_sgs_handler_fails_when_a_series_fails(monkeypatch, fake_connection):
    monkeypatch.setattr(
        sgs,
        "ingest_sgs_series",
        lambda **kwargs: None,
    )

    with pytest.raises(RuntimeError):
        sgs.handler({}, None)


def test_focus_handler_processes_indicators(monkeypatch, fake_connection):
    expected_id = uuid4()

    monkeypatch.setattr(
        focus,
        "ingest_focus",
        lambda **kwargs: expected_id,
    )

    result = focus.handler({}, None)

    assert result["source"] == "focus"
    assert result["indicators_processed"] == 5
    assert result["run_ids"] == [str(expected_id)]


def test_focus_handler_fails_when_ingestion_fails(
    monkeypatch,
    fake_connection,
):
    monkeypatch.setattr(
        focus,
        "ingest_focus",
        lambda **kwargs: None,
    )

    with pytest.raises(RuntimeError):
        focus.handler({}, None)


def valid_ingestion_results():
    return [
        {
            "source": "sgs",
            "run_ids": [str(uuid4()) for _ in range(7)],
            "series_processed": 7,
        },
        {
            "source": "focus",
            "run_ids": [str(uuid4())],
            "indicators_processed": 5,
        },
    ]


def test_publish_handler_publishes_eight_runs(
    monkeypatch,
    fake_connection,
):
    expected_results = {"runs": 8, "macro": 100, "focus": 200}

    publish_mock = MagicMock(return_value=expected_results)

    monkeypatch.setattr(
        publish,
        "publish_staged_runs",
        publish_mock,
    )

    event = {"ingestion_results": valid_ingestion_results()}

    result = publish.handler(event, None)

    assert result["status"] == "PUBLISHED"
    assert result["runs_received"] == 8
    assert result["publication"] == expected_results

    called_ids = publish_mock.call_args.kwargs["run_ids"]

    assert len(called_ids) == 8
    assert len(set(called_ids)) == 8


@pytest.mark.parametrize(
    "ingestion_results",
    [
        None,
        [],
        [{}],
        [{"source": "sgs", "run_ids": []}],
        [
            {
                "source": "sgs",
                "run_ids": [str(uuid4()) for _ in range(7)],
                "series_processed": 7,
            },
            {
                "source": "sgs",
                "run_ids": [str(uuid4()) for _ in range(7)],
                "series_processed": 7,
            },
        ],
    ],
)
def test_publish_handler_rejects_invalid_sources(
    monkeypatch,
    fake_connection,
    ingestion_results,
):
    publish_mock = MagicMock()

    monkeypatch.setattr(
        publish,
        "publish_staged_runs",
        publish_mock,
    )

    with pytest.raises(ValueError):
        publish.handler(
            {"ingestion_results": ingestion_results},
            None,
        )

    publish_mock.assert_not_called()


@pytest.mark.parametrize(
    "source,run_ids,processed_field,processed_count",
    [
        ("sgs", [str(uuid4()) for _ in range(6)], "series_processed", 7),
        ("sgs", [str(uuid4()) for _ in range(7)], "series_processed", 6),
        ("focus", [], "indicators_processed", 5),
        ("focus", [str(uuid4())], "indicators_processed", 4),
    ],
)
def test_publish_handler_rejects_incorrect_counts(
    monkeypatch,
    fake_connection,
    source,
    run_ids,
    processed_field,
    processed_count,
):
    publish_mock = MagicMock()

    monkeypatch.setattr(
        publish,
        "publish_staged_runs",
        publish_mock,
    )

    event = {
        "ingestion_results": [
            {
                "source": "sgs",
                "run_ids": [str(uuid4()) for _ in range(7)],
                "series_processed": 7,
            },
            {
                "source": "focus",
                "run_ids": [str(uuid4())],
                "indicators_processed": 5,
            },
        ]
    }

    target = next(
        item for item in event["ingestion_results"]
        if item["source"] == source
    )

    target["run_ids"] = run_ids
    target[processed_field] = processed_count

    with pytest.raises(ValueError):
        publish.handler(event, None)

    publish_mock.assert_not_called()


def test_publish_handler_rejects_duplicate_run_ids(
    monkeypatch,
    fake_connection,
):
    event = valid_ingestion_results()
    event[1]["run_ids"][0] = event[0]["run_ids"][0]

    publish_mock = MagicMock()

    monkeypatch.setattr(
        publish,
        "publish_staged_runs",
        publish_mock,
    )

    with pytest.raises(ValueError, match="duplicados"):
        publish.handler(
            {"ingestion_results": event},
            None,
        )

    publish_mock.assert_not_called()


@pytest.mark.parametrize(
    "invalid_uuid",
    [
        "not-a-uuid",
        "",
    ],
)
def test_publish_handler_rejects_invalid_uuid(
    monkeypatch,
    fake_connection,
    invalid_uuid,
):
    event = valid_ingestion_results()
    event[0]["run_ids"][0] = invalid_uuid

    publish_mock = MagicMock()

    monkeypatch.setattr(
        publish,
        "publish_staged_runs",
        publish_mock,
    )

    with pytest.raises(ValueError):
        publish.handler(
            {"ingestion_results": event},
            None,
        )

    publish_mock.assert_not_called()


def test_publish_handler_rejects_non_string_uuid(
    monkeypatch,
    fake_connection,
):
    event = valid_ingestion_results()
    event[0]["run_ids"][0] = None

    publish_mock = MagicMock()

    monkeypatch.setattr(
        publish,
        "publish_staged_runs",
        publish_mock,
    )

    with pytest.raises(ValueError):
        publish.handler(
            {"ingestion_results": event},
            None,
        )

    publish_mock.assert_not_called()
