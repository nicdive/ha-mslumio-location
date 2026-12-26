"""HTTP views for the manager Bureau. Guest tokens cannot open these routes."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.components.http import HomeAssistantView

from .branding import brand_from_options, guest_brand
from .bureau import (
    BUREAU_COOKIE,
    BUREAU_HEADER,
    LoginGuard,
    bureau_enabled,
    bureau_password,
    bureau_snapshot,
    issue_session,
    password_matches,
    session_valid,
)
from .const import CONF_GUEST_MAIL_SERVICE, DOMAIN

_LOGGER = logging.getLogger(__name__)
_WWW = Path(__file__).resolve().parent / "www"
_GUARD = LoginGuard()


def _runtime(hass: Any) -> Any | None:
    runtimes = list((hass.data.get(DOMAIN) or {}).values())
    return runtimes[0] if runtimes else None


def _json(view: Any, payload: dict[str, Any], status: int = 200) -> Any:
    return view.json(payload, status_code=status)


def _https(request: Any) -> bool:
    if str(getattr(request, "scheme", "") or "") == "https":
        return True
    proto = str(request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip()
    return proto == "https"


def _client_ip(request: Any) -> str:
    from .http import _client_ip as guest_ip

    return guest_ip(request)


def _bureau_ready(runtime: Any | None) -> bool:
    return runtime is not None and bureau_enabled(runtime.entry.options)


def _session_ok(request: Any, runtime: Any) -> bool:
    token = str(request.cookies.get(BUREAU_COOKIE) or "")
    return session_valid(
        token,
        runtime.bureau_secret(),
        bureau_password(runtime.entry.options),
    )


def _header_ok(request: Any) -> bool:
    return str(request.headers.get(BUREAU_HEADER) or "") == "1"


def _set_cookie(response: Any, request: Any, value: str, *, clear: bool = False) -> None:
    response.set_cookie(
        BUREAU_COOKIE,
        "" if clear else value,
        max_age=0 if clear else 12 * 60 * 60,
        httponly=True,
        secure=_https(request),
        samesite="Lax",
        path="/",
    )


async def _snapshot(runtime: Any) -> dict[str, Any]:
    from homeassistant.util import dt as dt_util

    from .coordinator import _issued_rows

    rows = _issued_rows(runtime, runtime._stays, runtime._shared, dt_util.now())  # noqa: SLF001
    brand = runtime.guest_brand()
    mail = str(runtime.entry.options.get(CONF_GUEST_MAIL_SERVICE) or "").strip()
    return bureau_snapshot(
        rows,
        brand_name=str(brand.get("name") or "Bureau"),
        locale=str(brand.get("locale") or "fr"),
        mail_configured=bool(mail),
    )


class BureauPageView(HomeAssistantView):
    """Serve the Bureau page. The password is checked by the API."""

    requires_auth = False
    cors_allowed = False
    url = f"/{DOMAIN}/bureau"
    extra_urls = ["/bureau"]
    name = f"api:{DOMAIN}:bureau_page"

    async def get(self, request: Any) -> Any:
        from aiohttp import web

        runtime = _runtime(request.app["hass"])
        if not _bureau_ready(runtime):
            return web.Response(status=404, text="missing")
        path = _WWW / "bureau.html"
        if not path.is_file():
            return web.Response(status=404, text="missing")
        brand = (
            brand_from_options(runtime.entry.options)
            if runtime is not None
            else guest_brand()
        )
        html = path.read_text(encoding="utf-8")
        boot = {
            "brand": str(brand.get("name") or "Bureau"),
            "locale": str(brand.get("locale") or "fr"),
            "theme": str(brand.get("id") or "usvegliu"),
        }
        html = html.replace(
            "window.__USVEGLIU_BUREAU__ = window.__USVEGLIU_BUREAU__ || null;",
            f"window.__USVEGLIU_BUREAU__ = {json.dumps(boot, ensure_ascii=False)};",
        )
        theme = boot["theme"]
        html = html.replace("<html lang=\"fr\">", f'<html lang="{boot["locale"]}" data-theme="{theme}">')
        html = html.replace("<body>", f'<body data-theme="{theme}">')
        title = "Desk" if boot["locale"] == "en" else "Bureau"
        html = html.replace("<title>Bureau</title>", f"<title>{title}</title>")
        color = str(brand.get("theme_color") or "#F1EBE2")
        html = html.replace('content="#F1EBE2"', f'content="{color}"')
        return web.Response(
            text=html,
            content_type="text/html",
            charset="utf-8",
            headers={
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
            },
        )


class BureauLoginView(HomeAssistantView):
    requires_auth = False
    cors_allowed = False
    url = f"/api/{DOMAIN}/bureau/login"
    name = f"api:{DOMAIN}:bureau_login"

    async def post(self, request: Any) -> Any:
        runtime = _runtime(request.app["hass"])
        if not _bureau_ready(runtime):
            return _json(self, {"error": "missing"}, 404)
        if not _header_ok(request):
            return _json(self, {"error": "bad_request"}, 400)
        ip = _client_ip(request)
        if _GUARD.locked(ip):
            return _json(self, {"error": "locked"}, 429)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        given = str((body or {}).get("password") or "")
        expected = bureau_password(runtime.entry.options)
        if not password_matches(given, expected):
            _GUARD.fail(ip)
            status = 429 if _GUARD.locked(ip) else 401
            return _json(self, {"error": "locked" if status == 429 else "bad_password"}, status)
        _GUARD.succeed(ip)
        await runtime.async_ensure_bureau_secret()
        response = _json(self, {"ok": True})
        _set_cookie(
            response,
            request,
            issue_session(runtime.bureau_secret(), expected),
        )
        return response


class BureauLogoutView(HomeAssistantView):
    requires_auth = False
    cors_allowed = False
    url = f"/api/{DOMAIN}/bureau/logout"
    name = f"api:{DOMAIN}:bureau_logout"

    async def post(self, request: Any) -> Any:
        if not _header_ok(request):
            return _json(self, {"error": "bad_request"}, 400)
        response = _json(self, {"ok": True})
        _set_cookie(response, request, "", clear=True)
        return response


class _BureauAuthedView(HomeAssistantView):
    requires_auth = False
    cors_allowed = False

    def _guard(self, request: Any) -> tuple[Any | None, Any | None]:
        runtime = _runtime(request.app["hass"])
        if not _bureau_ready(runtime):
            return None, _json(self, {"error": "missing"}, 404)
        if not _session_ok(request, runtime):
            return None, _json(self, {"error": "auth"}, 401)
        return runtime, None


class BureauStateView(_BureauAuthedView):
    url = f"/api/{DOMAIN}/bureau/state"
    name = f"api:{DOMAIN}:bureau_state"

    async def get(self, request: Any) -> Any:
        runtime, denied = self._guard(request)
        if denied is not None:
            return denied
        return _json(self, await _snapshot(runtime))


class BureauRefreshView(_BureauAuthedView):
    url = f"/api/{DOMAIN}/bureau/refresh"
    name = f"api:{DOMAIN}:bureau_refresh"

    async def post(self, request: Any) -> Any:
        runtime, denied = self._guard(request)
        if denied is not None:
            return denied
        if not _header_ok(request):
            return _json(self, {"error": "bad_request"}, 400)
        try:
            await runtime.async_bureau_refresh()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Bureau calendar refresh failed")
            return _json(self, {"error": "refresh_failed"}, 502)
        return _json(self, await _snapshot(runtime))


class BureauResendView(_BureauAuthedView):
    url = f"/api/{DOMAIN}/bureau/resend"
    name = f"api:{DOMAIN}:bureau_resend"

    async def post(self, request: Any) -> Any:
        runtime, denied = self._guard(request)
        if denied is not None:
            return denied
        if not _header_ok(request):
            return _json(self, {"error": "bad_request"}, 400)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        key = str((body or {}).get("reservation_id") or "").strip()
        if not key:
            return _json(self, {"error": "missing_stay"}, 400)
        try:
            await runtime.async_bureau_resend(key)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Bureau resend failed")
            return _json(self, {"error": "resend_failed"}, 502)
        return _json(self, await _snapshot(runtime))


def bureau_views() -> list[HomeAssistantView]:
    return [
        BureauPageView(),
        BureauLoginView(),
        BureauLogoutView(),
        BureauStateView(),
        BureauRefreshView(),
        BureauResendView(),
    ]
