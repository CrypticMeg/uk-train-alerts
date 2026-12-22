"""Run one train-alert monitoring check."""
import os
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

import psycopg
import requests
from dotenv import load_dotenv

from train_alerts.application import run_check


PROJECT_DIR = Path(__file__).resolve().parents[1]
LONDON = ZoneInfo("Europe/London")


def main(
    config_path: Optional[Path] = None,
    now: Optional[datetime] = None,
    environ: Optional[Mapping[str, str]] = None,
    session: Optional[requests.Session] = None,
    connect: Optional[Callable[..., object]] = None,
) -> None:
    """Load configuration and credentials, then run one check."""
    if environ is None:
        load_dotenv(PROJECT_DIR / ".env")
        environment = os.environ
    else:
        environment = environ
    refresh_token = environment.get("RTT_API_TOKEN")
    topic_url = environment.get("NTFY_TOPIC_URL")
    if not refresh_token or not topic_url:
        raise ValueError(
            "RTT_API_TOKEN and NTFY_TOPIC_URL are required"
        )

    path = config_path or PROJECT_DIR / "config.yaml"
    check_time = now or datetime.now(LONDON)
    http = session or requests.Session()
    connector = connect or psycopg.connect
    connection = connector()
    try:
        run_check(
            path,
            check_time,
            refresh_token,
            topic_url,
            http,
            connection,
        )
    finally:
        connection.close()
        http.close()
