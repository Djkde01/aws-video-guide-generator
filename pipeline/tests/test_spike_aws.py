from decimal import Decimal

import pytest
from aws_session import NotAuthorized, open_session, tracked_spend

from video_guide import config


class FakeSession:
    def __init__(self, account):
        self.account = account
        self.opened_with = None

    def __call__(self, **kwargs):
        self.opened_with = kwargs
        return self

    def client(self, name):
        assert name == "sts"
        return self

    def get_caller_identity(self):
        return {"Account": self.account}


@pytest.fixture
def authorization(tmp_path):
    path = tmp_path / "authorization.env"
    path.write_text(
        "AWS_PROFILE=authorized\nAWS_REGION=us-west-2\nVIDEO_GUIDE_AUTHORIZED_ACCOUNT=authorized-account\n"
    )
    return path


def test_no_authorization_file_stops_before_any_session(tmp_path):
    factory = FakeSession("authorized-account")

    with pytest.raises(NotAuthorized):
        open_session(tmp_path / "missing.env", factory)

    assert factory.opened_with is None


def test_another_account_is_refused_without_naming_it(authorization):
    with pytest.raises(NotAuthorized) as refused:
        open_session(authorization, FakeSession("another-account"))

    assert "another-account" not in str(refused.value)
    assert "authorized-account" not in str(refused.value)


def test_the_authorized_account_opens_the_named_profile(authorization):
    factory = FakeSession("authorized-account")

    assert open_session(authorization, factory) is factory
    assert factory.opened_with == {"profile_name": "authorized", "region_name": "us-west-2"}


def test_spend_carries_over_between_runs_even_after_a_failure(tmp_path):
    path = tmp_path / "spend.txt"

    with pytest.raises(RuntimeError):
        with tracked_spend(path) as ledger:
            ledger.record_images("spike", "core", 2)
            raise RuntimeError("the spike failed")

    with tracked_spend(path) as ledger:
        assert ledger.spent_usd == Decimal("0.08")
        assert ledger.limit_usd == config.SPEND_LIMIT_USD
