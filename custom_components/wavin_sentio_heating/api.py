"""Async client for the Wavin Sentio cloud (Firebase login + Blaze device service)."""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import time
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

# Public web API key of the Wavin Sentio app (the same one the official app ships).
FIREBASE_KEY = "AIzaSyBlAtNI7-2jitPul9I-O4EZcT-n0sIay-g"
SIGN_IN_URL = (
    "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
    f"?key={FIREBASE_KEY}"
)
REFRESH_URL = f"https://securetoken.googleapis.com/v1/token?key={FIREBASE_KEY}"
DEVICE_SERVICE = "https://blaze.wavinsentio.com/wavin.blaze.v1.BlazeDeviceService"

TIMEOUT = aiohttp.ClientTimeout(total=30)
# Renew the ID token this long before Firebase says it expires.
TOKEN_MARGIN = 120

# Firebase error messages that mean the credentials themselves are wrong.
AUTH_ERRORS = {
    "INVALID_LOGIN_CREDENTIALS",
    "INVALID_PASSWORD",
    "EMAIL_NOT_FOUND",
    "INVALID_EMAIL",
    "USER_DISABLED",
    "MISSING_PASSWORD",
}

VACATION_ON = "VACATION_MODE_ON"
VACATION_OFF = "VACATION_MODE_OFF"
STANDBY_ON = "STANDBY_MODE_ON"
STANDBY_OFF = "STANDBY_MODE_OFF"
HC_HEATING = "HC_MODE_HEATING"
HC_COOLING = "HC_MODE_COOLING"


class WavinError(Exception):
    """Base error."""


class WavinAuthError(WavinError):
    """The account credentials were rejected."""


class WavinConnectionError(WavinError):
    """The cloud could not be reached or answered with an error."""


def _float(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def parse_datetime(value: Any) -> datetime | None:
    """Parse an API timestamp; naive values are UTC. Empty means never set."""
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def format_datetime(value: datetime) -> str:
    """Format a datetime the way the Sentio app sends it (UTC, Z suffix)."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class Preset:
    type: str
    hc_mode: str
    setpoint: float | None


@dataclass(frozen=True)
class Room:
    id: int
    name: str
    raw: dict[str, Any]

    def value(self, key: str) -> float | None:
        return _float(self.raw.get(key))

    @property
    def air_temperature(self) -> float | None:
        return self.value("airTemperature")

    @property
    def floor_temperature(self) -> float | None:
        return self.value("floorTemperature")

    @property
    def humidity(self) -> float | None:
        return self.value("humidity")

    @property
    def setpoint(self) -> float | None:
        return self.value("setpointTemperature")

    @property
    def min_setpoint(self) -> float | None:
        return self.value("minSetpointTemperature")

    @property
    def max_setpoint(self) -> float | None:
        return self.value("maxSetpointTemperature")

    @property
    def vacation_mode(self) -> str | None:
        return self.raw.get("vacationMode")

    @property
    def lock_mode(self) -> str | None:
        return self.raw.get("lockMode")

    @property
    def temperature_state(self) -> str | None:
        return self.raw.get("temperatureState")

    @property
    def dehumidifier_state(self) -> str | None:
        """Readable state: "DEHUMIDIFIER_STATE_OFF" becomes "off"."""
        state = self.raw.get("dehumidifierState")
        if not isinstance(state, str):
            return None
        state = state.removeprefix("DEHUMIDIFIER_STATE_").lower()
        return None if state in ("", "unspecified") else state

    @property
    def presets(self) -> list[Preset]:
        return [
            Preset(p.get("type", ""), p.get("hcMode", ""), _float(p.get("setpointTemperature")))
            for p in self.raw.get("temperaturePresets") or []
        ]


@dataclass(frozen=True)
class Device:
    """One Sentio controller, parsed from a GetDevice/ListDevices entry."""

    raw: dict[str, Any]
    rooms: dict[int, Room] = field(init=False)

    def __post_init__(self) -> None:
        rooms = {}
        for room in self.sentio.get("rooms") or []:
            room_id = room.get("id")
            if room_id is None:
                continue
            name = room.get("titlePersonalized") or room.get("title") or f"Room {room_id}"
            rooms[room_id] = Room(room_id, name, room)
        object.__setattr__(self, "rooms", rooms)

    @property
    def name(self) -> str:
        """Resource name ("devices/..."), the id used by every API call."""
        return self.raw["name"]

    @property
    def sentio(self) -> dict[str, Any]:
        return (self.raw.get("lastConfig") or {}).get("sentio") or {}

    @property
    def title(self) -> str:
        return self.sentio.get("titlePersonalized") or self.sentio.get("title") or "Wavin Sentio"

    @property
    def serial_number(self) -> str | None:
        serial = self.raw.get("serialNumber")
        return str(serial) if serial else None

    @property
    def firmware(self) -> str | None:
        return self.raw.get("firmwareInstalled") or None

    @property
    def last_heartbeat(self) -> datetime | None:
        return parse_datetime(self.raw.get("lastHeartbeat"))

    @property
    def standby_mode(self) -> str | None:
        return self.sentio.get("standbyMode")

    @property
    def hc_mode(self) -> str | None:
        return self.sentio.get("hcMode")

    @property
    def available_hc_modes(self) -> list[str]:
        return list(self.sentio.get("availableHcModes") or [])

    @property
    def vacation_mode(self) -> str | None:
        return (self.sentio.get("vacationSettings") or {}).get("vacationMode")

    @property
    def vacation_until(self) -> datetime | None:
        return parse_datetime((self.sentio.get("vacationSettings") or {}).get("vacationModeUntil"))

    @property
    def outdoor_sensors(self) -> dict[Any, float | None]:
        return {
            s.get("id"): _float(s.get("outdoorTemperature"))
            for s in self.sentio.get("outdoorTemperatureSensors") or []
            if s.get("id") is not None
        }

    def with_config(self, sentio_patch: dict[str, Any]) -> Device:
        """Return a copy with a SendDeviceConfig patch applied (optimistic update)."""
        raw = copy.deepcopy(self.raw)
        sentio = raw.setdefault("lastConfig", {}).setdefault("sentio", {})
        _merge(sentio, sentio_patch)
        return Device(raw)


def _merge(target: dict[str, Any], patch: dict[str, Any]) -> None:
    for key, value in patch.items():
        if key == "rooms" and isinstance(value, list):
            by_id = {r.get("id"): r for r in target.setdefault("rooms", [])}
            for room in value:
                if room.get("id") in by_id:
                    by_id[room["id"]].update(room)
                else:
                    target["rooms"].append(dict(room))
        elif isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge(target[key], value)
        else:
            target[key] = value


class WavinSentioClient:
    """Talks to the Wavin Sentio cloud on behalf of one account."""

    def __init__(self, session: aiohttp.ClientSession, email: str, password: str) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._id_token: str | None = None
        self._refresh_token: str | None = None
        self._expires = 0.0
        self._lock = asyncio.Lock()

    async def _firebase(self, url: str, **kwargs: Any) -> dict[str, Any]:
        try:
            async with self._session.post(url, timeout=TIMEOUT, **kwargs) as resp:
                text = await resp.text()
                status = resp.status
        except (aiohttp.ClientError, TimeoutError) as err:
            raise WavinConnectionError(f"Login request failed: {err}") from err
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if status == 200 and isinstance(data, dict):
            return data
        message = ""
        if isinstance(data, dict):
            message = str((data.get("error") or {}).get("message", ""))
        # Messages look like "INVALID_PASSWORD" or "TOO_MANY_ATTEMPTS_TRY_LATER : ...".
        code = message.split(" ")[0]
        if code in AUTH_ERRORS or status in (401, 403):
            raise WavinAuthError(code or f"HTTP {status}")
        raise WavinConnectionError(f"Login failed: HTTP {status} {message}".strip())

    async def async_login(self) -> None:
        """Sign in with email and password."""
        data = await self._firebase(
            SIGN_IN_URL,
            json={
                "email": self._email,
                "password": self._password,
                "returnSecureToken": True,
                "clientType": "CLIENT_TYPE_WEB",
            },
        )
        self._store_token(data["idToken"], data.get("refreshToken"), data.get("expiresIn"))

    async def _async_refresh(self) -> None:
        data = await self._firebase(
            REFRESH_URL,
            data={"grant_type": "refresh_token", "refresh_token": self._refresh_token},
        )
        self._store_token(data["id_token"], data.get("refresh_token"), data.get("expires_in"))

    def _store_token(self, id_token: str, refresh: str | None, expires_in: Any) -> None:
        self._id_token = id_token
        self._refresh_token = refresh or self._refresh_token
        try:
            lifetime = int(expires_in)
        except (TypeError, ValueError):
            lifetime = 3600
        self._expires = time.monotonic() + lifetime - TOKEN_MARGIN

    async def _async_token(self, force: bool = False) -> str:
        async with self._lock:
            if force or not self._id_token or time.monotonic() >= self._expires:
                if self._refresh_token and not force:
                    try:
                        await self._async_refresh()
                    except WavinError as err:
                        _LOGGER.debug("Token refresh failed (%s), signing in again", err)
                        await self.async_login()
                else:
                    await self.async_login()
            assert self._id_token
            return self._id_token

    async def _request(self, method: str, body: dict[str, Any]) -> dict[str, Any]:
        for attempt in (1, 2):
            token = await self._async_token(force=attempt == 2)
            try:
                async with self._session.post(
                    f"{DEVICE_SERVICE}/{method}",
                    json=body,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=TIMEOUT,
                ) as resp:
                    status = resp.status
                    text = await resp.text()
            except (aiohttp.ClientError, TimeoutError) as err:
                raise WavinConnectionError(f"{method} failed: {err}") from err
            if status in (401, 403) and attempt == 1:
                # Token revoked early (e.g. password changed elsewhere): sign in once more.
                continue
            if status in (401, 403):
                raise WavinAuthError(f"{method}: HTTP {status}")
            if status != 200:
                raise WavinConnectionError(f"{method}: HTTP {status} {text[:200]}")
            try:
                data = json.loads(text) if text.strip() else {}
            except ValueError as err:
                raise WavinConnectionError(f"{method}: invalid response {text[:200]}") from err
            return data if isinstance(data, dict) else {}
        raise WavinConnectionError(f"{method} failed")  # pragma: no cover

    async def async_get_devices(self) -> list[Device]:
        data = await self._request("ListDevices", {})
        # Controllers still on the legacy platform carry "platform" and are not supported.
        return [
            Device(d)
            for d in data.get("devices") or []
            if "platform" not in d and d.get("name") and d.get("lastConfig")
        ]

    async def async_get_device(self, device_name: str) -> Device:
        data = await self._request("GetDevice", {"name": device_name})
        if not data.get("name"):
            raise WavinConnectionError("GetDevice returned no device")
        return Device(data)

    async def async_send_config(self, device_name: str, sentio: dict[str, Any]) -> None:
        """Send a partial sentio config (only the fields that change)."""
        await self._request(
            "SendDeviceConfig",
            {
                "device_name": device_name,
                "config": {"timestamp": utc_timestamp(), "sentio": sentio},
            },
        )
