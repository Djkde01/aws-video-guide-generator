"""The only AWS access spikes may use: the owner's authorized profile, account and spend limit."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3

from video_guide import config
from video_guide.cost import CostLedger

ROOT = Path(__file__).resolve().parents[2]
AUTHORIZATION = ROOT / "tmp" / "aws-authorization.env"
OUTPUT = ROOT / "tmp" / "spikes"
SPEND = OUTPUT / "spend.txt"


class NotAuthorized(Exception):
    """The owner's authorization is missing, or does not match this session."""


def open_session(path: Path = AUTHORIZATION, session_factory: Callable = boto3.Session) -> Any:
    if not path.exists():
        raise NotAuthorized(f"No AWS authorization at {path.name}")
    authorization = dict(
        line.split("=", 1) for line in path.read_text().splitlines() if "=" in line
    )
    session = session_factory(
        profile_name=authorization["AWS_PROFILE"], region_name=authorization["AWS_REGION"]
    )
    account = session.client("sts").get_caller_identity()["Account"]
    if account != authorization["VIDEO_GUIDE_AUTHORIZED_ACCOUNT"]:
        raise NotAuthorized("The profile points to an account the owner did not authorize")
    return session


@contextmanager
def tracked_spend(path: Path = SPEND) -> Iterator[CostLedger]:
    """A ledger holding all spike spend so far. It is saved even when the spike fails."""
    spent = Decimal(path.read_text()) if path.exists() else Decimal(0)
    ledger = CostLedger(limit_usd=config.SPEND_LIMIT_USD, spent_usd=spent)
    try:
        yield ledger
    finally:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(ledger.spent_usd))
