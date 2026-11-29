"""Cambium EasyPass Third-Party Integration (cnMaestro Essentials).

No voucher generate/delete API (that needs cnMaestro X). Instead:

* Usvegliu issues local Wi-Fi codes from the stay calendar.
* Guests authenticate on our captive page; we call cnMaestro
  ``POST {base}/ext-portals/login|logout`` with the portal Secret Key.

The local code directory implements the same surface as UniFi/Cambium
voucher clients so the stay engine can create and revoke codes unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import re
import secrets
import string
from typing import Any
from urllib.parse import urlparse

import aiohttp

_LOGGER = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = aiohttp.ClientTimeout(total=30)
_CODE_ALPHABET = string.ascii_uppercase + string.digits
_MAC_RE = re.compile(r"[^0-9A-Fa-f]")


class CambiumPortalError(Exception):
    """Safe error. Never includes the secret key or raw bodies in logs."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class CambiumPortalAuthError(CambiumPortalError):
    """Secret key rejected."""


def normalize_mac(raw: object) -> str:
    """Return ``AA:BB:CC:DD:EE:FF`` or empty when the value is not a MAC."""
    hex_only = _MAC_RE.sub("", str(raw or ""))
    if len(hex_only) != 12:
        return ""
    parts = [hex_only[i : i + 2].upper() for i in range(0, 12, 2)]
    return ":".join(parts)


def generate_wifi_code(*, length: int = 8) -> str:
    """Readable stay code (no ambiguous 0/O/1/I)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(max(4, length)))


def normalize_portal_base_url(raw: object) -> str:
    """Strip trailing slash; keep whatever path cnMaestro printed (often …/api/v2)."""
    text = str(raw or "").strip().rstrip("/")
    if not text:
        return ""
    if "://" not in text:
        text = f"https://{text}"
    parsed = urlparse(text)
    if not parsed.netloc:
        return ""
    return text.rstrip("/")


def minutes_until(end: datetime | None, *, now: datetime | None = None) -> int:
    """Whole minutes remaining until ``end`` (at least 1 when still in the future)."""
    if end is None:
        return 60
    clock = now or datetime.now(timezone.utc)
    if end.tzinfo is None and clock.tzinfo is not None:
        end = end.replace(tzinfo=clock.tzinfo)
    delta = end - clock
    seconds = int(delta.total_seconds())
    if seconds <= 0:
        return 0
    return max(1, (seconds + 59) // 60)


@dataclass(frozen=True)
class LocalWifiCode:
    """One calendar-issued code, shaped like a UniFi/Cambium voucher."""

    id: str
    code: str
    name: str
    mac: str = ""


@dataclass
class LocalWifiCodeDirectory:
    """In-memory voucher directory backed by stay records between cycles."""

    _items: list[LocalWifiCode] = field(default_factory=list)

    @classmethod
    def from_stays(cls, stays: dict[str, dict[str, Any]]) -> LocalWifiCodeDirectory:
        items: list[LocalWifiCode] = []
        for record in stays.values():
            code = str(record.get("voucher_code") or "").strip()
            voucher_id = str(record.get("voucher_id") or "").strip()
            name = str(record.get("voucher_name") or "").strip()
            if not code or record.get("voucher_revoked"):
                continue
            if not voucher_id:
                voucher_id = f"local-{code}"
            items.append(
                LocalWifiCode(
                    id=voucher_id,
                    code=code,
                    name=name or voucher_id,
                    mac=str(record.get("mac") or ""),
                )
            )
        return cls(items)

    async def async_list_vouchers(self) -> list[LocalWifiCode]:
        return list(self._items)

    async def async_create_voucher(
        self,
        *,
        name: str,
        time_limit_minutes: int,
        authorized_guest_limit: int,
        rx_rate_limit_kbps: int,
        tx_rate_limit_kbps: int,
    ) -> LocalWifiCode:
        del time_limit_minutes, authorized_guest_limit, rx_rate_limit_kbps, tx_rate_limit_kbps
        code = generate_wifi_code()
        voucher_id = f"local-{secrets.token_hex(8)}"
        created = LocalWifiCode(id=voucher_id, code=code, name=name)
        self._items.append(created)
        return created

    async def async_delete_voucher(self, voucher_id: str) -> None:
        if not voucher_id:
            return
        self._items = [
            item
            for item in self._items
            if item.id != voucher_id and item.code != voucher_id
        ]


class CambiumExtPortalClient:
    """Login / Logout against a Third-Party Integration portal Base URL + Secret Key."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        base_url: str,
        secret_key: str,
    ) -> None:
        self._session = session
        self._base_url = normalize_portal_base_url(base_url)
        self._secret = str(secret_key or "").strip()

    @property
    def configured(self) -> bool:
        return bool(self._base_url and self._secret)

    def _endpoint(self, action: str) -> str:
        """Build login/logout URL. Base URL from cnMaestro already includes the API root."""
        action = action.strip("/")
        base = self._base_url
        if base.endswith("/ext-portals"):
            return f"{base}/{action}"
        if "/ext-portals/" in base:
            return f"{base.rstrip('/')}/{action}"
        # Portal Base URL is typically https://…/api/v2 — append the documented path.
        if base.endswith("/api/v2") or base.endswith("/api/v1"):
            return f"{base}/ext-portals/{action}"
        return f"{base}/api/v2/ext-portals/{action}"

    def _headers(self) -> dict[str, str]:
        # Essentials Third-Party Integration: Secret Key as Bearer (cnMaestro
        # "Using the Secret Key in API Requests"). Also send X-API-KEY for
        # builds that expect a dedicated header.
        return {
            "Authorization": f"Bearer {self._secret}",
            "X-API-KEY": self._secret,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def async_login(
        self,
        *,
        client_mac: str,
        minutes: int,
        client_ip: str = "",
        ap_mac: str = "",
        extras: dict[str, Any] | None = None,
    ) -> None:
        mac = normalize_mac(client_mac)
        if not mac:
            raise CambiumPortalError("invalid_mac")
        if minutes <= 0:
            raise CambiumPortalError("expired")
        body: dict[str, Any] = {
            "clientMac": mac,
            "client_mac": mac,
            "minutes": int(minutes),
        }
        ip = str(client_ip or "").strip()
        if ip:
            body["clientIp"] = ip
            body["client_ip"] = ip
        ap = normalize_mac(ap_mac)
        if ap:
            body["apMac"] = ap
            body["ap_mac"] = ap
        if extras:
            for key, value in extras.items():
                if value is None or value == "":
                    continue
                body[str(key)] = value
        await self._post("login", body)

    async def async_logout(self, *, client_mac: str) -> None:
        mac = normalize_mac(client_mac)
        if not mac:
            return
        body = {"clientMac": mac, "client_mac": mac}
        try:
            await self._post("logout", body)
        except CambiumPortalError as err:
            # Already gone is fine at check-out.
            if err.status in {404, 410}:
                return
            raise

    async def _post(self, action: str, body: dict[str, Any]) -> Any:
        if not self.configured:
            raise CambiumPortalError("portal_incomplete")
        url = self._endpoint(action)
        try:
            async with self._session.post(
                url,
                headers=self._headers(),
                json=body,
                timeout=_DEFAULT_TIMEOUT,
            ) as response:
                status = response.status
                raw = await response.text()
        except aiohttp.ClientError as err:
            raise CambiumPortalError("cannot_connect") from err
        except TimeoutError as err:
            raise CambiumPortalError("timeout") from err
        if status in {401, 403}:
            raise CambiumPortalAuthError("invalid_auth", status=status)
        if status >= 400:
            _LOGGER.warning("Cambium ext-portals %s failed HTTP %s", action, status)
            raise CambiumPortalError(f"http_{status}", status=status)
        if status == 204 or not raw.strip():
            return None
        try:
            import json

            return json.loads(raw)
        except Exception:  # noqa: BLE001 — body is optional
            return None


def portal_sessions(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Active captive sessions stored on a stay record."""
    raw = record.get("portal_sessions")
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict) and normalize_mac(item.get("mac")):
            out.append(item)
    return out


def remember_portal_session(
    record: dict[str, Any],
    *,
    mac: str,
    ip: str,
    tos_version: str,
    logged_in_at: str,
) -> None:
    """Upsert one MAC on the stay (device limit enforced by caller)."""
    clean = normalize_mac(mac)
    if not clean:
        return
    sessions = portal_sessions(record)
    kept = [row for row in sessions if normalize_mac(row.get("mac")) != clean]
    kept.append(
        {
            "mac": clean,
            "ip": str(ip or "").strip(),
            "tos_version": str(tos_version or "").strip(),
            "logged_in_at": logged_in_at,
        }
    )
    record["portal_sessions"] = kept


def clear_portal_sessions(record: dict[str, Any]) -> list[str]:
    """Remove sessions and return MAC list for Logout."""
    macs = [normalize_mac(row.get("mac")) for row in portal_sessions(record)]
    record["portal_sessions"] = []
    return [mac for mac in macs if mac]
