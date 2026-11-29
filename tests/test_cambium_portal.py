"""Local Wi-Fi codes + Cambium Third-Party Login/Logout client."""

from datetime import datetime, timedelta, timezone

import aiohttp
from aiohttp import web
import pytest

from custom_components.usvegliu.cambium_portal import (
    CambiumExtPortalClient,
    CambiumPortalAuthError,
    LocalWifiCodeDirectory,
    generate_wifi_code,
    minutes_until,
    normalize_mac,
    normalize_portal_base_url,
    remember_portal_session,
    clear_portal_sessions,
)
from custom_components.usvegliu.portal_journal import PortalJournal


def test_normalize_mac_and_code():
    assert normalize_mac("aa-bb-cc-dd-ee-ff") == "AA:BB:CC:DD:EE:FF"
    assert normalize_mac("AABBCCDDEEFF") == "AA:BB:CC:DD:EE:FF"
    assert normalize_mac("bad") == ""
    code = generate_wifi_code(length=8)
    assert len(code) == 8
    assert code.isalnum()


def test_normalize_base_url():
    assert normalize_portal_base_url("cloud.example/api/v2/") == "https://cloud.example/api/v2"
    assert normalize_portal_base_url("") == ""


def test_minutes_until():
    now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    end = now + timedelta(hours=2, minutes=1)
    assert minutes_until(end, now=now) == 121
    assert minutes_until(now - timedelta(minutes=1), now=now) == 0


def test_local_directory_create_delete():
    import asyncio

    async def run():
        directory = LocalWifiCodeDirectory.from_stays(
            {
                "a": {
                    "voucher_id": "local-1",
                    "voucher_code": "ABCD1234",
                    "voucher_name": "Guest 1",
                }
            }
        )
        listed = await directory.async_list_vouchers()
        assert len(listed) == 1
        created = await directory.async_create_voucher(
            name="Guest 2",
            time_limit_minutes=60,
            authorized_guest_limit=4,
            rx_rate_limit_kbps=0,
            tx_rate_limit_kbps=0,
        )
        assert created.code
        assert created.name == "Guest 2"
        await directory.async_delete_voucher(created.id)
        left = await directory.async_list_vouchers()
        assert all(item.id != created.id for item in left)

    asyncio.run(run())


def test_portal_sessions_roundtrip():
    record: dict = {}
    remember_portal_session(
        record,
        mac="aa:bb:cc:dd:ee:ff",
        ip="10.0.0.8",
        tos_version="tos_2026-11",
        logged_in_at="2026-11-29T12:00:00+00:00",
    )
    assert record["portal_sessions"][0]["mac"] == "AA:BB:CC:DD:EE:FF"
    macs = clear_portal_sessions(record)
    assert macs == ["AA:BB:CC:DD:EE:FF"]
    assert record["portal_sessions"] == []


@pytest.fixture
async def portal_cloud():
    state = {"requests": [], "ok": True}

    async def login(request: web.Request) -> web.Response:
        auth = request.headers.get("Authorization", "")
        body = await request.json()
        state["requests"].append(("login", auth, body))
        if not state["ok"]:
            return web.Response(status=401, text="no")
        assert body.get("clientMac")
        assert body.get("minutes")
        return web.Response(status=204)

    async def logout(request: web.Request) -> web.Response:
        auth = request.headers.get("Authorization", "")
        body = await request.json()
        state["requests"].append(("logout", auth, body))
        return web.Response(status=204)

    app = web.Application()
    app.router.add_post("/api/v2/ext-portals/login", login)
    app.router.add_post("/api/v2/ext-portals/logout", logout)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}/api/v2"
    try:
        yield state, base
    finally:
        await runner.cleanup()


async def test_ext_portal_login_logout(portal_cloud):
    state, base = portal_cloud
    async with aiohttp.ClientSession() as session:
        client = CambiumExtPortalClient(
            session, base_url=base, secret_key="sekrit"
        )
        await client.async_login(
            client_mac="aa-bb-cc-dd-ee-01",
            minutes=90,
            client_ip="10.15.0.20",
            ap_mac="11:22:33:44:55:66",
        )
        await client.async_logout(client_mac="aa-bb-cc-dd-ee-01")
    assert state["requests"][0][0] == "login"
    assert state["requests"][0][1] == "Bearer sekrit"
    assert state["requests"][0][2]["clientMac"] == "AA:BB:CC:DD:EE:01"
    assert state["requests"][0][2]["minutes"] == 90
    assert state["requests"][1][0] == "logout"


async def test_ext_portal_auth_error(portal_cloud):
    state, base = portal_cloud
    state["ok"] = False
    async with aiohttp.ClientSession() as session:
        client = CambiumExtPortalClient(
            session, base_url=base, secret_key="bad"
        )
        with pytest.raises(CambiumPortalAuthError):
            await client.async_login(client_mac="aa:bb:cc:dd:ee:ff", minutes=10)


async def test_portal_journal_purge(tmp_path):
    path = tmp_path / "portal_journal.csv"
    journal = PortalJournal(path, retention_days=30)
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    fresh = datetime.now(timezone.utc).isoformat()
    await journal.async_append(
        {
            "horodatage": old,
            "action": "login",
            "mac": "AA:BB:CC:DD:EE:01",
            "ip": "1.1.1.1",
            "reservation_id": "a",
            "locataire": "A",
            "tos_version": "tos_2026-11",
            "detail": "old",
        }
    )
    await journal.async_append(
        {
            "horodatage": fresh,
            "action": "login",
            "mac": "AA:BB:CC:DD:EE:02",
            "ip": "1.1.1.2",
            "reservation_id": "b",
            "locataire": "B",
            "tos_version": "tos_2026-11",
            "detail": "new",
        }
    )
    dropped = await journal.async_purge()
    assert dropped == 1
    text = path.read_text(encoding="utf-8")
    assert "EE:02" in text
    assert "EE:01" not in text
