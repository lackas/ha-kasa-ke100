"""Tests for the cloud client."""

import time
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.kasa_ke100.api import (
    KasaCloud,
    KasaCloudError,
    cloud_base,
    decode_nickname,
)

from .conftest import b64


def test_cloud_base_accepts_tplink_hosts() -> None:
    """TP-Link cloud hosts pass, trailing slash is dropped."""
    assert cloud_base("https://a.iot.i.tplinkcloud.com/") == (
        "https://a.iot.i.tplinkcloud.com"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://a.tplinkcloud.com",
        "https://tplinkcloud.com.example.org",
        "https://user:pw@a.tplinkcloud.com",
        "",
    ],
)
def test_cloud_base_refuses_other_hosts(url: str) -> None:
    """The token is never sent anywhere else."""
    with pytest.raises(KasaCloudError):
        cloud_base(url)


def test_decode_nickname() -> None:
    """Nicknames are base64, broken ones fall back."""
    assert decode_nickname(b64("Küche"), "x") == "Küche"
    assert decode_nickname("not base64!", "x") == "not base64!"
    assert decode_nickname(None, "fallback") == "fallback"


class FakeResponse:
    """Minimal aiohttp response."""

    def __init__(self, status: int, body: dict) -> None:
        """Store status and body."""
        self.status = status
        self._body = body

    async def __aenter__(self):
        """Enter the context."""
        return self

    async def __aexit__(self, *args) -> None:
        """Leave the context."""

    async def json(self, content_type=None) -> dict:
        """Return the body."""
        return self._body


class FakeSession:
    """Answers Thing API calls from a list of (status, body)."""

    def __init__(self, answers: list[tuple[int, dict]]) -> None:
        """Store the answers."""
        self.answers = answers
        self.auth: list[str] = []

    def request(self, method, url, headers=None, **kwargs) -> FakeResponse:
        """Return the next answer."""
        self.auth.append(headers["Authorization"])
        return FakeResponse(*self.answers.pop(0))


def make_cloud(session: FakeSession) -> KasaCloud:
    """Client with a cached token."""
    return KasaCloud(session, None, "user@example.com", "pw", "term", "old")


async def test_expired_token_relogs_once() -> None:
    """A 401 confirmed as expired triggers one login and a retry."""
    session = FakeSession([(401, {}), (200, {"shadows": []})])
    cloud = make_cloud(session)
    with (
        patch.object(cloud, "_token_expired", AsyncMock(return_value=True)),
        patch.object(cloud, "_signed_post", AsyncMock()) as post,
    ):
        post.side_effect = [
            {"result": {"appServerUrl": "https://eu-wap.tplinkcloud.com"}},
            {"error_code": 0, "result": {"token": "new"}},
        ]
        assert await cloud.shadows("https://a.tplinkcloud.com", ["t"]) == {}
    assert session.auth == ["ut|old", "ut|new"]


async def test_401_with_valid_token_does_not_login() -> None:
    """No login (and no security email) unless the token really expired."""
    cloud = make_cloud(FakeSession([(401, {})]))
    with (
        patch.object(cloud, "_token_expired", AsyncMock(return_value=False)),
        patch.object(cloud, "login", AsyncMock()) as login,
        pytest.raises(KasaCloudError),
    ):
        await cloud.shadows("https://a.tplinkcloud.com", ["t"])
    login.assert_not_awaited()


async def test_relogin_cooldown() -> None:
    """A second expiry right after a login does not log in again."""
    cloud = make_cloud(FakeSession([(401, {})]))
    cloud._last_login = time.monotonic()
    with (
        patch.object(cloud, "login", AsyncMock()) as login,
        pytest.raises(KasaCloudError),
    ):
        await cloud.shadows("https://a.tplinkcloud.com", ["t"])
    login.assert_not_awaited()


async def test_login_email_challenge():
    """Match the account API's nested error and case-sensitive wire keys."""
    from custom_components.kasa_ke100.api import EmailCodeRequired

    cloud = make_cloud(FakeSession([]))
    region = "https://example.tplinkcloud.com"
    answers = [
        {
            "error_code": 0,
            "result": {
                "errorCode": "-20677",
                "MFAProcessId": "id",
                "supportedMFATypes": [2],
            },
        },
        {"error_code": 0},
        {"error_code": 0, "result": {"errorCode": "0", "token": "verified"}},
    ]
    with (
        patch.object(cloud, "_regional_url", AsyncMock(return_value=region)),
        patch.object(cloud, "_signed_post", AsyncMock(side_effect=answers)) as post,
    ):
        with pytest.raises(EmailCodeRequired) as caught:
            await cloud.login()
        await cloud.send_email_code(caught.value)
        assert await cloud.verify_email_code(caught.value, "001234") == "verified"
        _, send, verify = post.await_args_list
        assert send.args[0:2] == (region, "/api/v2/account/getEmailVC4TerminalMFA")
        assert send.args[2]["terminalUUID"] == "term"
        assert verify.args[0:2] == (region, "/api/v2/account/checkMFACodeAndLogin")
        assert verify.args[2]["MFAType"] == 2
        assert verify.args[2]["MFAProcessId"] == "id"
        assert verify.args[2]["code"] == "001234"
