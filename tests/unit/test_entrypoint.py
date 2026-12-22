"""Test the local application entry point."""
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from train_alerts.entrypoint import main


def test_main_uses_environment_and_opens_one_database_connection(monkeypatch):
    """Load credentials and assemble one check with injected adapters."""
    timezone = ZoneInfo("Europe/London")
    now = datetime(2026, 10, 27, 8, 0, tzinfo=timezone)
    session = Mock()
    connection = Mock()
    connect = Mock(return_value=connection)
    run_check = Mock()
    monkeypatch.setattr(
        "train_alerts.entrypoint.run_check", run_check
    )

    main(
        config_path=Path("config.yaml"),
        now=now,
        environ={
            "RTT_API_TOKEN": "refresh-token",
            "NTFY_TOPIC_URL": "https://ntfy.invalid/topic",
        },
        session=session,
        connect=connect,
    )

    connect.assert_called_once_with()
    run_check.assert_called_once_with(
        Path("config.yaml"),
        now,
        "refresh-token",
        "https://ntfy.invalid/topic",
        session,
        connection,
    )
    connection.close.assert_called_once_with()
    session.close.assert_called_once_with()


@pytest.mark.parametrize(
    "environ",
    [
        {},
        {"RTT_API_TOKEN": "refresh-token"},
        {"NTFY_TOPIC_URL": "https://ntfy.invalid/topic"},
    ],
)
def test_main_requires_credentials(environ):
    """Reject a run that has no complete credential configuration."""
    with pytest.raises(ValueError, match="required"):
        main(
            config_path=Path("config.yaml"),
            now=datetime(
                2026, 10, 27, 8, 0,
                tzinfo=ZoneInfo("Europe/London"),
            ),
            environ=environ,
            session=Mock(),
            connect=Mock(),
        )
