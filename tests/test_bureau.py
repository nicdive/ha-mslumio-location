"""Manager Bureau: password session and stay payload without HA logins."""

from __future__ import annotations

from pathlib import Path

from custom_components.usvegliu.branding import brand_from_options
from custom_components.usvegliu.bureau import (
    LoginGuard,
    bureau_enabled,
    bureau_snapshot,
    bureau_stay,
    issue_session,
    password_matches,
    render_bureau_html,
    session_valid,
)
from custom_components.usvegliu.const import CONF_BUREAU_ENABLED, CONF_BUREAU_PASSWORD


def test_bureau_stays_closed_until_password_is_long_enough():
    assert not bureau_enabled({})
    assert not bureau_enabled(
        {CONF_BUREAU_ENABLED: True, CONF_BUREAU_PASSWORD: "short"}
    )
    assert bureau_enabled(
        {CONF_BUREAU_ENABLED: True, CONF_BUREAU_PASSWORD: "concierge"}
    )
    assert not bureau_enabled(
        {CONF_BUREAU_ENABLED: False, CONF_BUREAU_PASSWORD: "concierge"}
    )


def test_password_and_session_round_trip():
    assert password_matches("concierge", "concierge")
    assert not password_matches("concierge", "other-pass")
    assert not password_matches("", "")
    secret = "session-secret-value"
    token = issue_session(secret, "concierge", now=1_000)
    assert session_valid(token, secret, "concierge", now=1_100)
    assert not session_valid(token, secret, "changed-pass", now=1_100)
    assert not session_valid(token, secret, "concierge", now=1_000 + 12 * 3600 + 1)
    assert not session_valid("nope", secret, "concierge", now=1_100)


def test_login_guard_locks_after_five_failures():
    guard = LoginGuard()
    for _ in range(4):
        guard.fail("192.168.1.8", now=50)
        assert not guard.locked("192.168.1.8", now=50)
    guard.fail("192.168.1.8", now=50)
    assert guard.locked("192.168.1.8", now=50)
    assert not guard.locked("192.168.1.8", now=50 + 15 * 60 + 1)
    guard.succeed("192.168.1.8")
    assert not guard.locked("192.168.1.8", now=60)


def test_bureau_payload_drops_home_assistant_login_and_trial():
    row = {
        "reservation_id": "stay-1",
        "guest": "Ada",
        "username": "ada",
        "password": "ha-secret",
        "mot_de_passe": "ha-secret",
        "code_compte": "ha-secret",
        "lien_maison": "https://example.test/s/token",
        "path": "/s/token",
        "voucher_code": "123456",
        "nuki_code": "654321",
        "guest_email": "ada@example.test",
        "message_invite": "Bonjour Ada",
        "essai": False,
        "acces_actif": True,
    }
    stay = bureau_stay(row)
    assert "password" not in stay
    assert "username" not in stay
    assert "mot_de_passe" not in stay
    assert "guest_email" not in stay
    assert "path" not in stay
    assert stay["voucher_code"] == "123456"
    assert stay["lien_maison"] == "https://example.test/s/token"
    snap = bureau_snapshot(
        [row, {**row, "reservation_id": "preview", "essai": True}],
        brand_name="U Svegliu",
        locale="fr",
        mail_configured=True,
    )
    assert [item["reservation_id"] for item in snap["stays"]] == ["stay-1"]
    assert snap["mail_configured"] is True


def test_ledbury_english_bureau_page_has_no_usvegliu_or_french():
    html = (
        Path(__file__).resolve().parents[1]
        / "custom_components/usvegliu/www/bureau.html"
    ).read_text(encoding="utf-8")
    rendered = render_bureau_html(
        html, brand_from_options({"guest_theme": "ledbury", "guest_locale": "en"})
    )
    assert 'lang="en"' in rendered
    assert 'data-theme="ledbury"' in rendered
    assert "<title>49 Ledbury</title>" in rendered
    assert "logo-ledbury.png" in rendered
    assert "logo.png" not in rendered
    assert "U Svegliu" not in rendered
    assert "Bureau" not in rendered
    assert "Mot de passe" not in rendered
    boot = rendered.split("window.__USVEGLIU_BUREAU__ = ", 1)[1].split(";", 1)[0]
    assert '"locale": "en"' in boot
    assert '"brand": "49 Ledbury"' in boot
