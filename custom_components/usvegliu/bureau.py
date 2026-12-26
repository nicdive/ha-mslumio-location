"""Password gate and stay payload for the manager Bureau.

The Bureau is a small web page for someone who does not open Home Assistant.
It never returns Home Assistant account passwords.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Mapping

from .const import (
    BUREAU_PASSWORD_MIN,
    CONF_BUREAU_ENABLED,
    CONF_BUREAU_PASSWORD,
    DOMAIN,
)

BUREAU_COOKIE = "usvegliu_bureau"
BUREAU_HEADER = "X-Usvegliu-Bureau"
SESSION_TTL_S = 12 * 60 * 60
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_S = 15 * 60

_STAY_KEYS = (
    "reservation_id",
    "guest",
    "check_in",
    "check_out",
    "sejour_libelle",
    "role",
    "role_label",
    "lien_maison",
    "wifi_ssid",
    "voucher_code",
    "voucher_revoked",
    "nuki_code",
    "nuki_revoked",
    "welcome_mail_sent",
    "message_invite",
    "acces_actif",
)


def bureau_password(options: Mapping[str, Any] | None) -> str:
    return str((options or {}).get(CONF_BUREAU_PASSWORD) or "")


def bureau_enabled(options: Mapping[str, Any] | None) -> bool:
    """True when the owner opened the Bureau and set a long enough password."""
    if not bool((options or {}).get(CONF_BUREAU_ENABLED)):
        return False
    return len(bureau_password(options)) >= BUREAU_PASSWORD_MIN


def password_matches(given: str, expected: str) -> bool:
    """Compare passwords without leaking length through an early exit."""
    left = hashlib.sha256(str(given or "").encode()).digest()
    right = hashlib.sha256(str(expected or "").encode()).digest()
    return hmac.compare_digest(left, right) and bool(expected)


def new_bureau_secret() -> str:
    return secrets.token_urlsafe(32)


def _password_stamp(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def issue_session(secret: str, password: str, *, now: float | None = None) -> str:
    """Signed cookie value. Changing the password invalidates old sessions."""
    expires = int(now if now is not None else time.time()) + SESSION_TTL_S
    stamp = _password_stamp(password)
    sig = hmac.new(
        secret.encode(),
        f"{expires}:{stamp}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"{expires}.{sig}"


def session_valid(
    token: str,
    secret: str,
    password: str,
    *,
    now: float | None = None,
) -> bool:
    raw = str(token or "")
    if "." not in raw or not secret or not password:
        return False
    expires_s, sig = raw.split(".", 1)
    try:
        expires = int(expires_s)
    except ValueError:
        return False
    current = now if now is not None else time.time()
    if expires < current:
        return False
    stamp = _password_stamp(password)
    expected = hmac.new(
        secret.encode(),
        f"{expires}:{stamp}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(sig, expected)


class LoginGuard:
    """Slow down password guessing. State stays in memory."""

    def __init__(self) -> None:
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}

    def locked(self, ip: str, *, now: float | None = None) -> bool:
        current = now if now is not None else time.time()
        until = self._locked_until.get(ip or "?", 0)
        return until > current

    def fail(self, ip: str, *, now: float | None = None) -> None:
        current = now if now is not None else time.time()
        key = ip or "?"
        recent = [stamp for stamp in self._failures.get(key, []) if current - stamp < LOGIN_LOCK_S]
        recent.append(current)
        self._failures[key] = recent
        if len(recent) >= LOGIN_MAX_FAILURES:
            self._locked_until[key] = current + LOGIN_LOCK_S
            self._failures[key] = []

    def succeed(self, ip: str) -> None:
        key = ip or "?"
        self._failures.pop(key, None)
        self._locked_until.pop(key, None)


def bureau_stay(row: Mapping[str, Any]) -> dict[str, Any]:
    """One stay for the Bureau. Drops the Home Assistant login."""
    out = {key: row.get(key) for key in _STAY_KEYS}
    out["reservation_id"] = str(row.get("reservation_id") or "")
    out["guest"] = str(row.get("guest") or "")
    out["acces_actif"] = bool(row.get("acces_actif"))
    out["voucher_revoked"] = bool(row.get("voucher_revoked"))
    out["nuki_revoked"] = bool(row.get("nuki_revoked"))
    return out


def bureau_snapshot(
    rows: list[Mapping[str, Any]],
    *,
    brand_name: str,
    locale: str,
    mail_configured: bool,
) -> dict[str, Any]:
    """Open calendar stays only. The 24 h trial link stays on the Console."""
    stays = [
        bureau_stay(row)
        for row in rows
        if not row.get("essai") and str(row.get("reservation_id") or "")
    ]
    return {
        "brand": brand_name,
        "locale": "en" if locale == "en" else "fr",
        "mail_configured": bool(mail_configured),
        "stays": stays,
    }


def render_bureau_html(html: str, brand: Mapping[str, Any]) -> str:
    """Apply the villa name, language, colours and icon to the Bureau page."""
    locale = "en" if str(brand.get("locale") or "") == "en" else "fr"
    theme = str(brand.get("id") or "usvegliu")
    name = str(brand.get("name") or ("Desk" if locale == "en" else "Bureau"))
    logo = str(brand.get("logo") or f"/{DOMAIN}/static/logo.png")
    color = str(brand.get("theme_color") or "#F1EBE2")
    boot = {"brand": name, "locale": locale, "theme": theme}
    html = html.replace(
        "window.__USVEGLIU_BUREAU__ = window.__USVEGLIU_BUREAU__ || null;",
        f"window.__USVEGLIU_BUREAU__ = {json.dumps(boot, ensure_ascii=False)};",
    )
    html = html.replace(
        '<html lang="fr">',
        f'<html lang="{locale}" data-theme="{theme}">',
    )
    html = html.replace("<body>", f'<body data-theme="{theme}">')
    html = html.replace("<title>Bureau</title>", f"<title>{name}</title>")
    html = html.replace('content="#F1EBE2"', f'content="{color}"')
    html = html.replace('href="/usvegliu/static/logo.png"', f'href="{logo}"')
    return html
