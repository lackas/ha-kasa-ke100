"""Minimal async client for the TP-Link Thing API as used by the Kasa app."""

import base64
from collections.abc import Awaitable, Callable
import contextlib
import hashlib
import hmac
import json
import logging
import ssl
import time
from typing import Any
from urllib.parse import quote, urlencode, urlsplit
import uuid

import aiohttp

from .const import (
    ACCESS_KEY,
    ALLOWED_HOST_SUFFIXES,
    APP_SERVICE,
    APP_TYPE,
    APP_VER,
    DISCOVERY_HOST,
    DISCOVERY_PATH,
    LOGIN_PATH,
    RELOGIN_COOLDOWN,
    SECRET_KEY,
    SIGNING_TS,
    STATUS_HOST,
    STATUS_PATH,
)

_LOGGER = logging.getLogger(__name__)
TIMEOUT = aiohttp.ClientTimeout(total=20)


class KasaCloudError(Exception):
    """The cloud could not be reached or answered unexpectedly."""


class KasaCloudAuthError(KasaCloudError):
    """The credentials were rejected."""


class EmailCodeRequired(KasaCloudAuthError):
    """The password login must be completed with an email code."""

    def __init__(self, regional: str, process_id: str) -> None:
        super().__init__("Email verification required")
        self.regional = regional
        self.process_id = process_id


def account_code(response: dict) -> str:
    """V2 carries business errors inside an otherwise successful response."""
    outer = response.get("error_code")
    if str(outer) != "0":
        return str(outer)
    return str((response.get("result") or {}).get("errorCode", 0))


def cloud_base(url: str) -> str:
    """Return url as a base URL, refusing anything that is not a TP-Link cloud host."""
    parsed = urlsplit(url or "")
    host = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or not host.endswith(ALLOWED_HOST_SUFFIXES)
    ):
        raise KasaCloudError("Unexpected cloud address")
    return url.rstrip("/")


def decode_nickname(value: str | None, fallback: str) -> str:
    """Decode the base64 nickname the Thing API returns."""
    name = value or ""
    with contextlib.suppress(ValueError, UnicodeError):
        name = base64.b64decode(name, validate=True).decode()
    name = name.strip()
    return name if name and name.isprintable() else fallback


class KasaCloud:
    """Kasa cloud session for one account."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        ssl_context: ssl.SSLContext,
        username: str,
        password: str,
        terminal_uuid: str,
        token: str | None = None,
        on_token: Callable[[str], Awaitable[None] | None] | None = None,
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._ssl = ssl_context
        self._username = username
        self._password = password
        self._terminal = terminal_uuid
        self.token = token
        self._on_token = on_token
        self._base: str | None = None
        self._last_login: float | None = None

    # Signed account API (login, discovery)

    def _query(self, with_token: bool) -> str:
        params = {
            "appName": APP_TYPE,
            "appVer": APP_VER,
            "netType": "wifi",
            "termID": self._terminal,
            "ospf": "Android 14",
            "brand": "TPLINK",
            "locale": "en_US",
            "model": "Pixel",
            "termName": "Pixel",
            "termMeta": "Pixel",
        }
        if with_token and self.token:
            params["token"] = self.token
        return urlencode(params)

    async def _signed_post(
        self, base: str, path: str, body: dict[str, Any], with_token: bool = False
    ) -> dict[str, Any]:
        body_json = json.dumps(body)
        md5 = base64.b64encode(hashlib.md5(body_json.encode()).digest()).decode()
        nonce = str(uuid.uuid4())
        signature = hmac.new(
            SECRET_KEY.encode(),
            f"{md5}\n{SIGNING_TS}\n{nonce}\n{path}".encode(),
            hashlib.sha1,
        ).hexdigest()
        headers = {
            "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 14; Pixel Build/UP1A)",
            "Content-Type": "application/json;charset=UTF-8",
            "Content-MD5": md5,
            "X-Authorization": (
                f"Timestamp={SIGNING_TS}, Nonce={nonce}, "
                f"AccessKey={ACCESS_KEY}, Signature={signature}"
            ),
        }
        url = (base if path == "/" else base + path) + "?" + self._query(with_token)
        try:
            async with self._session.post(
                url,
                data=body_json.encode(),
                headers=headers,
                ssl=self._ssl,
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as resp:
                if resp.status != 200:
                    raise KasaCloudError(f"{path} HTTP {resp.status}")
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise KasaCloudError(f"{path} failed: {type(err).__name__}") from err

    async def _regional_url(self) -> str:
        result = await self._signed_post(
            STATUS_HOST,
            STATUS_PATH,
            {"appType": APP_TYPE, "cloudUserName": self._username},
        )
        return cloud_base(
            (result.get("result") or {}).get("appServerUrl") or STATUS_HOST
        )

    async def login(self) -> str:
        """Log in and return a fresh token. Sends the account a security email."""
        self._last_login = time.monotonic()
        regional = await self._regional_url()
        result = await self._signed_post(
            regional,
            LOGIN_PATH,
            {
                "appType": APP_TYPE,
                "appVersion": APP_VER,
                "platform": "Android",
                "cloudUserName": self._username,
                "cloudPassword": self._password,
                "refreshTokenNeeded": True,
                "supportBindAccount": False,
                "terminalUUID": self._terminal,
                "terminalName": "Pixel",
                "terminalMeta": "Pixel",
            },
        )
        details = result.get("result") or {}
        if account_code(result) == "-20677" and details.get("MFAProcessId"):
            methods = details.get("supportedMFATypes")
            if methods and 2 not in methods:
                raise KasaCloudAuthError("Email verification unavailable")
            raise EmailCodeRequired(regional, details["MFAProcessId"])
        return await self._accept_login(result)

    async def send_email_code(self, challenge: EmailCodeRequired) -> None:
        """Request one email for the same account and terminal."""
        result = await self._signed_post(
            challenge.regional,
            "/api/v2/account/getEmailVC4TerminalMFA",
            {
                "appType": APP_TYPE,
                "cloudUserName": self._username,
                "cloudPassword": self._password,
                "terminalUUID": self._terminal,
            },
        )
        if account_code(result) != "0":
            raise KasaCloudError("Could not request verification email")

    async def verify_email_code(self, challenge: EmailCodeRequired, code: str) -> str:
        """Complete the current login without sending another email."""
        result = await self._signed_post(
            challenge.regional,
            "/api/v2/account/checkMFACodeAndLogin",
            {
                "appType": APP_TYPE,
                "cloudUserName": self._username,
                "MFAProcessId": challenge.process_id,
                "MFAType": 2,
                "code": code,
                "terminalBindEnabled": True,
                "supportBindAccount": False,
            },
        )
        return await self._accept_login(result)

    async def _accept_login(self, result: dict) -> str:
        if account_code(result) != "0":
            raise KasaCloudAuthError("Login rejected")
        token = (result.get("result") or {}).get("token")
        if not isinstance(token, str) or not token:
            raise KasaCloudError("Login response missing token")
        self.token = token
        if self._on_token:
            outcome = self._on_token(self.token)
            if outcome is not None:
                await outcome
        return self.token

    async def _token_expired(self) -> bool:
        """Ask the account API whether the token really expired."""
        regional = await self._regional_url()
        result = await self._signed_post(
            regional, "/", {"method": "getDeviceList"}, with_token=True
        )
        message = str(result.get("msg", "")).lower()
        return bool(result.get("error_code")) and "token" in message

    async def _relogin(self) -> None:
        if (
            self._last_login is not None
            and time.monotonic() - self._last_login < RELOGIN_COOLDOWN
        ):
            raise KasaCloudError("Session rejected again shortly after a login")
        if not await self._token_expired():
            raise KasaCloudError("Thing API returned 401 but the token is still valid")
        _LOGGER.info("Kasa cloud token expired, logging in again")
        await self.login()

    async def discover(self) -> str:
        """Return the Thing API base URL for this account."""
        if self._base:
            return self._base
        result = await self._signed_post(
            DISCOVERY_HOST,
            DISCOVERY_PATH,
            {"cloudUserName": self._username, "serviceIds": [APP_SERVICE]},
        )
        for item in (result.get("result") or {}).get("serviceList", []):
            if item.get("serviceId") == APP_SERVICE and item.get("serviceUrl"):
                self._base = cloud_base(item["serviceUrl"])
                return self._base
        raise KasaCloudError(
            f"Discovery returned no app server ({result.get('error_code')})"
        )

    # Thing API (token auth, no signature)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"ut|{self.token}",
            "app-cid": f"app:{APP_TYPE}:{self._terminal}",
            "x-app-name": APP_TYPE,
            "x-app-version": APP_VER,
            "x-term-id": self._terminal,
            "x-ospf": "Android 14",
            "x-net-type": "wifi",
            "x-locale": "en_US",
            "x-strict": "0",
        }

    async def _thing_call(
        self,
        method: str,
        server: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        retry: bool = True,
    ) -> dict[str, Any]:
        if not self.token:
            await self.login()
        url = cloud_base(server) + path
        if params:
            url += "?" + urlencode(params, doseq=True)
        headers = self._headers()
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        unauthorized = False
        try:
            async with self._session.request(
                method,
                url,
                data=data,
                headers=headers,
                ssl=self._ssl,
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as resp:
                if resp.status == 401 and retry:
                    unauthorized = True
                elif resp.status != 200:
                    raise KasaCloudError(
                        f"{method} {path.split('?', maxsplit=1)[0]} HTTP {resp.status}"
                    )
                else:
                    return await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise KasaCloudError(f"{method} failed: {type(err).__name__}") from err
        if unauthorized:
            await self._relogin()
        return await self._thing_call(method, server, path, params, body, retry=False)

    async def things(self) -> list[dict[str, Any]]:
        """Return all things of the account."""
        base = await self.discover()
        devices: list[dict[str, Any]] = []
        page = 0
        while True:
            result = await self._thing_call(
                "GET", base, "/v2/things", {"page": page, "pageSize": 500}
            )
            batch = result.get("data") or []
            devices.extend(batch)
            if len(devices) >= result.get("total", 0) or not batch:
                return devices
            page += 1

    async def shadows(self, server: str, names: list[str]) -> dict[str, dict[str, Any]]:
        """Return the shadow of each thing, keyed by thingName."""
        result = await self._thing_call(
            "GET", server, "/v1/things/shadows", {"thingNames": names}
        )
        return {row["thingName"]: row for row in result.get("shadows", [])}

    async def update_shadow(
        self, server: str, name: str, version: int, desired: dict[str, Any]
    ) -> str | None:
        """Write desired state, return the cloud's requestId."""
        result = await self._thing_call(
            "PATCH",
            server,
            f"/v1/things/{quote(name, safe='')}/shadows",
            body={"version": version, "state": {"desired": desired}},
        )
        return result.get("requestId")

    async def smarts(self) -> list[dict[str, Any]]:
        """Return the scenes and automations of the account."""
        base = await self.discover()
        smarts: list[dict[str, Any]] = []
        page = 0
        while True:
            result = await self._thing_call(
                "GET", base, "/v1/smarts", {"page": page, "pageSize": 100}
            )
            batch = result.get("data") or []
            smarts.extend(batch)
            if len(smarts) >= result.get("total", 0) or not batch:
                return smarts
            page += 1

    async def run_smart(self, smart_id: str) -> str | None:
        """Run a scene, return the cloud's requestId."""
        result = await self._thing_call(
            "POST",
            await self.discover(),
            f"/v1/smarts/{quote(smart_id, safe='')}/exec",
            body={},
        )
        return result.get("requestId")

    async def request_result(self, server: str, request_id: str) -> dict[str, Any]:
        """Return the outcome of an earlier shadow update or scene run."""
        return await self._thing_call(
            "GET", server, f"/v1/requests/{quote(request_id, safe='')}"
        )
