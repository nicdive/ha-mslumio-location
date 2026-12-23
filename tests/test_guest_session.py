"""Guest stay tokens and climate fan/mode mapping."""

from datetime import datetime, timedelta, timezone

from custom_components.usvegliu.guest_session import (
    PREVIEW_KEY,
    alarm_view_state,
    build_preview_record,
    charger_charge_level,
    charger_view_state,
    combine_charger_views,
    classify_guest_entity,
    is_tv_remote_command,
    annotate_speaker_groups,
    parse_speaker_join_members,
    speaker_can_group,
    speaker_group_members,
    speaker_now_playing,
    speaker_seek_position,
    speaker_view_state,
    tv_view_state,
    doorbell_is_ringing,
    climate_activity,
    climate_is_on,
    cover_is_open,
    credential_attribute_key,
    ensure_guest_token,
    find_record_by_token,
    house_mode_from_state,
    house_mode_label,
    infer_fan_speed,
    format_stay_span,
    guest_alarm_service,
    guest_welcome_message,
    issued_account_view,
    stay_console_role,
    stay_view_path,
    concierge_forward_prefix,
    welcome_mail_due,
    welcome_mail_targets,
    map_fan_modes,
    open_issued_records,
    pick_hvac_on,
    public_guest_url,
    resolve_house_mode,
    stay_is_active,
    stay_is_issued,
    stay_is_open,
    format_arrival_day,
)

UTC = timezone.utc


def test_token_is_kept_on_later_sync():
    record: dict = {}
    first = ensure_guest_token(record)
    second = ensure_guest_token(record)
    assert first == second
    assert len(first) >= 16


def test_stay_open_until_checkout_including_before_arrival():
    now = datetime(2026, 7, 1, 10, tzinfo=UTC)
    record = {
        "check_in": "2026-07-10T00:00:00+00:00",
        "check_out": "2026-07-17T00:00:00+00:00",
        "guest_token": "a" * 24,
    }
    assert stay_is_issued(record, now) is True
    assert stay_is_open(record, now) is True
    assert stay_is_active(record, now) is False
    assert stay_is_active(record, datetime(2026, 7, 10, 0, tzinfo=UTC)) is True
    assert stay_is_active(record, datetime(2026, 7, 10, 6, tzinfo=UTC)) is True
    assert stay_is_active(record, datetime(2026, 7, 17, 18, tzinfo=UTC)) is True
    assert stay_is_active(record, datetime(2026, 7, 18, 0, tzinfo=UTC)) is False
    assert stay_is_issued(record, datetime(2026, 7, 18, 12, tzinfo=UTC)) is True
    assert stay_is_open(record, datetime(2026, 7, 19, 0, tzinfo=UTC)) is False
    assert stay_is_issued(record, datetime(2026, 7, 19, 0, tzinfo=UTC)) is False
    afternoon = {
        "check_in": "2026-07-10T15:00:00+02:00",
        "check_out": "2026-07-17T10:00:00+02:00",
    }
    paris_morning = datetime(2026, 7, 10, 6, tzinfo=timezone(timedelta(hours=2)))
    assert stay_is_active(afternoon, paris_morning) is True
    assert format_arrival_day("2026-07-10T15:00:00+02:00") == "10 juillet"
    assert format_arrival_day("2026-11-25", locale="en") == "25 November"
    assert format_arrival_day("2026-11-25", locale="fr") == "25 novembre"


def test_find_token_prefers_live_stay_over_expired_preview():
    now = datetime(2026, 7, 12, tzinfo=UTC)
    token = "T" * 24
    stays = {
        "a": {
            "guest_token": token,
            "check_in": "2026-07-10T00:00:00+00:00",
            "check_out": "2026-07-17T00:00:00+00:00",
        }
    }
    preview = {
        "guest_token": token,
        "check_out": "2026-07-01T00:00:00+00:00",
        "preview": True,
    }
    found = find_record_by_token(stays, preview, token, now)
    assert found is stays["a"]
    early = datetime(2026, 7, 8, tzinfo=UTC)
    assert find_record_by_token(stays, None, token, early) is None
    assert find_record_by_token(stays, None, token, early, require_active=False) is stays["a"]
    after = datetime(2026, 7, 18, 12, tzinfo=UTC)
    assert find_record_by_token(stays, None, token, after) is None
    assert find_record_by_token(stays, None, token, after, require_active=False) is stays["a"]


def test_open_issued_records_keeps_active_stays_and_live_preview():
    now = datetime(2026, 7, 12, tzinfo=UTC)
    stays = {
        "past": {
            "key": "past",
            "guest": "Fini",
            "check_in": "2026-06-01T00:00:00+00:00",
            "check_out": "2026-06-08T00:00:00+00:00",
            "username": "loc-fini",
        },
        "live": {
            "key": "live",
            "guest": "Ada",
            "check_in": "2026-07-10T00:00:00+00:00",
            "check_out": "2026-07-17T00:00:00+00:00",
            "username": "loc-ada",
            "voucher_code": "ABCD12",
            "guest_token": "T" * 24,
        },
        "soon": {
            "key": "soon",
            "guest": "Jean",
            "check_in": "2026-07-20T00:00:00+00:00",
            "check_out": "2026-07-27T00:00:00+00:00",
            "username": "loc-jean",
            "guest_token": "U" * 24,
        },
    }
    preview = build_preview_record(now, hours=24)
    records = open_issued_records(stays, preview, now)
    assert [record["key"] for record in records] == ["live", "soon", PREVIEW_KEY]
    row = issued_account_view(
        stays["live"],
        username="loc-ada",
        password="secret-ada",
        lien_maison="https://www.usvegliu.fr/s/TTTT",
        path="/usvegliu/s/TTTT",
        tableau="/usvegliu-sejour",
        wifi_ssid="Usvegliu-Guest",
        now=now,
    )
    assert row["acces_actif"] is True
    waiting = issued_account_view(
        stays["soon"],
        username="loc-jean",
        password="secret-jean",
        lien_maison="https://www.usvegliu.fr/s/UUUU",
        path="/usvegliu/s/UUUU",
        tableau="/usvegliu-sejour",
        wifi_ssid="Usvegliu-Guest",
        now=now,
    )
    assert waiting["acces_actif"] is False
    assert row["role"] == "current"
    assert row["role_label"] == "En cours"
    assert row["vue"] == "s-live"
    assert waiting["role"] == "upcoming"
    assert waiting["vue"] == "s-soon"
    assert stay_console_role(stays["soon"], now) == "upcoming"
    assert stay_view_path("airbnb-1|2026-07-10") == "s-airbnb-1-2026-07-10"
    assert row["lien_maison"].endswith("/s/TTTT")
    assert row["username"] == "loc-ada"
    assert row["password"] == "secret-ada"
    assert row["mot_de_passe"] == "secret-ada"
    assert row["code_compte"] == "secret-ada"
    assert row["voucher_code"] == "ABCD12"
    assert row["nuki_code"] is None
    assert row["nuki_revoked"] is False
    assert row["wifi_ssid"] == "Usvegliu-Guest"
    assert row["guest_email"] is None
    assert row["welcome_mail_sent"] is None
    invite = row["message_invite"]
    assert "Bonjour Ada," in invite
    assert "https://www.usvegliu.fr/s/TTTT" in invite
    assert "Usvegliu-Guest" in invite
    assert "ABCD12" in invite
    assert "secret-ada" not in invite
    assert "loc-ada" not in invite
    assert "Home Assistant" not in invite
    assert credential_attribute_key("stay-ada") == "compte_stay_ada"
    assert credential_attribute_key("ada@host/x") == "compte_ada_host_x"
    assert open_issued_records(stays, preview, datetime(2026, 8, 1, tzinfo=UTC)) == []


def test_issued_account_view_uses_manual_wifi_fallback():
    """Manual EasyPass: shared options code fills message_invite when stay has none."""
    record = {
        "key": "ledbury-1",
        "guest": "Ada Lovelace",
        "check_in": "2026-07-10T15:00:00+00:00",
        "check_out": "2026-07-17T10:00:00+00:00",
        "voucher_code": None,
        "voucher_revoked": False,
        "guest_token": "tok",
        "preview": False,
    }
    row = issued_account_view(
        record,
        username="loc-ada",
        password="x",
        lien_maison="https://home.49ledbury.com/s/tok",
        path="/usvegliu/s/tok",
        tableau="/usvegliu-sejour",
        wifi_ssid="49Ledbury-Guest",
        house_name="49 Ledbury",
        team_name="The 49 Ledbury team",
        locale="en",
        wifi_code_fallback="EASYPASS99",
    )
    assert row["voucher_code"] == "EASYPASS99"
    assert "Access code: EASYPASS99" in row["message_invite"]
    assert "49Ledbury-Guest" in row["message_invite"]


def test_welcome_mail_due_from_two_days_before_arrival():
    record = {
        "guest_email": "jean@example.com",
        "check_in": "2026-07-10T00:00:00+00:00",
        "check_out": "2026-07-17T00:00:00+00:00",
    }
    assert welcome_mail_due(
        record, datetime(2026, 7, 7, 12, tzinfo=UTC), days=2
    ) is False
    assert welcome_mail_due(
        record, datetime(2026, 7, 8, 0, tzinfo=UTC), days=2
    ) is True
    assert welcome_mail_due(
        record, datetime(2026, 7, 12, tzinfo=UTC), days=2
    ) is True
    assert welcome_mail_due(
        record, datetime(2026, 7, 17, tzinfo=UTC), days=2
    ) is False
    sent = {**record, "welcome_mail_sent": "2026-07-08T00:00:00+00:00"}
    assert welcome_mail_due(sent, datetime(2026, 7, 9, tzinfo=UTC), days=2) is False
    preview = {**record, "preview": True}
    assert welcome_mail_due(preview, datetime(2026, 7, 9, tzinfo=UTC), days=2) is False
    bare = {**record, "guest_email": ""}
    assert welcome_mail_due(bare, datetime(2026, 7, 9, tzinfo=UTC), days=2) is False


def test_issued_account_view_exposes_guest_mail_status():
    now = datetime(2026, 7, 12, tzinfo=UTC)
    row = issued_account_view(
        {
            "key": "stay-ada",
            "guest": "Ada Lovelace",
            "check_in": "2026-07-10T00:00:00+00:00",
            "check_out": "2026-07-17T00:00:00+00:00",
            "guest_email": "ada@villa.fr",
            "welcome_mail_sent": "2026-07-08T08:00:00+00:00",
            "voucher_code": "ABCD12",
        },
        username="loc-ada",
        password="secret-ada",
        lien_maison="https://www.usvegliu.fr/s/TTTT",
        path="/usvegliu/s/TTTT",
        tableau="/usvegliu-sejour",
        now=now,
    )
    assert row["guest_email"] == "ada@villa.fr"
    assert row["welcome_mail_sent"] == "2026-07-08T08:00:00+00:00"


def test_guest_welcome_message_is_villa_copy_without_ha_login():
    assert format_stay_span(
        "2026-07-10T00:00:00+00:00", "2026-07-17T00:00:00+00:00"
    ) == "10 au 17 juillet"
    note = guest_welcome_message(
        guest="Jean Dupont",
        check_in="2026-07-10T00:00:00+00:00",
        check_out="2026-07-17T00:00:00+00:00",
        lien_maison="https://www.usvegliu.fr/s/LINK",
        wifi_ssid="Usvegliu-Guest",
        voucher_code="WIFIXY",
        voucher_revoked=False,
        preview=False,
    )
    assert note.startswith("Bonjour Jean,")
    assert "séjour du 10 au 17 juillet" in note
    assert "https://www.usvegliu.fr/s/LINK" in note
    assert "Réseau Wi-Fi : Usvegliu-Guest" in note
    assert "Code d'accès : WIFIXY" in note
    assert "Code porte" not in note
    assert "séjour d'exception" in note
    with_door = guest_welcome_message(
        guest="Jean Dupont",
        check_in="2026-07-10T00:00:00+00:00",
        check_out="2026-07-17T00:00:00+00:00",
        lien_maison="https://www.usvegliu.fr/s/LINK",
        wifi_ssid="Usvegliu-Guest",
        voucher_code="WIFIXY",
        voucher_revoked=False,
        nuki_code="345678",
        nuki_revoked=False,
        preview=False,
    )
    assert "Code porte (Keypad) : 345678" in with_door
    assert "clavier de la porte" in with_door
    assert "L'équipe Usvegliu" in note
    assert "mot de passe" not in note.lower()
    preview = guest_welcome_message(
        guest="Essai",
        check_in="",
        check_out="",
        lien_maison="https://www.usvegliu.fr/s/PREVIEW",
        wifi_ssid="Usvegliu-Guest",
        voucher_code="TEMP",
        voucher_revoked=False,
        preview=True,
    )
    assert "lien d'essai" in preview
    assert "24 heures" in preview
    assert "TEMP" not in preview
    revoked = guest_welcome_message(
        guest="Ada",
        check_in="2026-07-10",
        check_out="2026-07-17",
        lien_maison="https://www.usvegliu.fr/s/ADA",
        wifi_ssid="",
        voucher_code="OLD",
        voucher_revoked=True,
        preview=False,
    )
    assert "OLD" not in revoked
    assert "révoqué" in revoked
    assert "Réseau Wi-Fi : Usvegliu-Guest" in revoked
    bare = guest_welcome_message(
        guest="Bob",
        check_in="2026-11-07T00:00:00+00:00",
        check_out="2026-11-17T00:00:00+00:00",
        lien_maison="http://192.168.23.115:8123/usvegliu/s/TOKEN",
        wifi_ssid="",
        voucher_code="8065941041",
        voucher_revoked=False,
        preview=False,
    )
    assert "Réseau Wi-Fi : Usvegliu-Guest" in bare
    assert "Code d'accès : 8065941041" in bare


def test_nuki_pin_option_controls_welcome_copy_not_the_lock():
    record = {
        "key": "live",
        "guest": "Ada",
        "check_in": "2026-07-10T00:00:00+00:00",
        "check_out": "2026-07-17T00:00:00+00:00",
        "voucher_code": "WIFIXY",
        "nuki_code": "345678",
    }
    without_pin = issued_account_view(
        record,
        username="loc-ada",
        password="secret",
        lien_maison="https://www.usvegliu.fr/s/TTTT",
        path="/usvegliu/s/TTTT",
        tableau="/usvegliu-sejour",
        nuki_pins=False,
    )
    assert without_pin["nuki_code"] == "345678"
    assert "345678" not in without_pin["message_invite"]
    assert "Code porte" not in without_pin["message_invite"]
    with_pin = issued_account_view(
        record,
        username="loc-ada",
        password="secret",
        lien_maison="https://www.usvegliu.fr/s/TTTT",
        path="/usvegliu/s/TTTT",
        tableau="/usvegliu-sejour",
        nuki_pins=True,
    )
    assert "Code porte (Keypad) : 345678" in with_pin["message_invite"]


def test_expired_preview_is_rejected():
    now = datetime(2026, 7, 12, tzinfo=UTC)
    preview = build_preview_record(now - timedelta(hours=30), hours=24)
    assert find_record_by_token({}, preview, preview["guest_token"], now) is None
    assert preview["key"] == PREVIEW_KEY


def test_fan_mapping_mh8_style():
    mapping = map_fan_modes(["auto", "low", "medium", "high"])
    assert mapping == {1: "low", 2: "medium", 3: "high"}
    assert infer_fan_speed("medium", mapping) == 2


def test_fan_mapping_numeric_and_partial():
    mapping = map_fan_modes(["1", "3"])
    assert mapping[1] == "1"
    assert mapping[3] == "3"


def test_hvac_helpers():
    assert climate_is_on("heat") is True
    assert climate_is_on("off") is False
    # Heatmiser Neo: HVAC stays "heat", Standby preset means off for guests.
    assert climate_is_on("heat", "Standby") is False
    assert climate_is_on("heat", "Home") is True
    assert climate_is_on("heat", "Away") is False
    from custom_components.usvegliu.guest_session import (
        climate_power_via,
        pick_preset_off,
        pick_preset_on,
    )

    assert pick_preset_off(["Home", "Standby", "Boost"]) == "Standby"
    assert pick_preset_on(["Home", "Standby", "Boost"]) == "Home"
    assert climate_power_via(["heat"], ["Home", "Standby"]) == "preset"
    assert climate_power_via(["off", "heat"], ["Home", "Standby"]) == "hvac"
    assert pick_hvac_on(["off", "cool", "heat"], None) == "heat"
    assert pick_hvac_on(["off", "cool", "heat"], "cool") == "cool"
    assert pick_hvac_on(["off", "fan_only"], "fan_only") == "fan_only"


def test_house_mode_from_owner_switch():
    assert house_mode_from_state("on") == "cool"
    assert house_mode_from_state("off") == "heat"
    assert house_mode_from_state("climatisation") == "cool"
    assert house_mode_from_state("Chauffage") == "heat"
    assert house_mode_from_state("unavailable") is None
    assert resolve_house_mode("on") == "cool"
    assert resolve_house_mode("off") == "heat"
    assert resolve_house_mode(None, ["heat", "off"]) == "heat"
    assert resolve_house_mode(None, ["cool"]) == "cool"
    assert resolve_house_mode(None, ["off"]) == "cool"
    assert house_mode_label("heat") == "Chauffage"
    assert house_mode_label("cool") == "Climatisation"


def test_climate_activity_follows_setpoint_gap():
    assert (
        climate_activity(on=True, house_mode="heat", measured=20, setpoint=22)
        == "heating"
    )
    assert (
        climate_activity(on=True, house_mode="heat", measured=22, setpoint=20)
        == "idle"
    )
    assert (
        climate_activity(on=True, house_mode="cool", measured=26, setpoint=23)
        == "cooling"
    )
    assert (
        climate_activity(on=True, house_mode="cool", measured=22, setpoint=24)
        == "idle"
    )
    assert (
        climate_activity(on=True, house_mode="heat", measured=21, setpoint=21)
        == "idle"
    )
    assert (
        climate_activity(on=False, house_mode="heat", measured=18, setpoint=22)
        == "off"
    )


def test_guest_entity_classification():
    assert classify_guest_entity("climate.salon") == "climate"
    assert classify_guest_entity("lock.entree") == "lock"
    assert classify_guest_entity("alarm_control_panel.maison") == "alarm"
    assert classify_guest_entity("light.cuisine") == "light"
    assert classify_guest_entity("scene.soiree") == "scene"
    assert classify_guest_entity("script.tout_eteindre") == "scene"
    assert (
        classify_guest_entity("cover.garage", device_class="garage") == "garage"
    )
    assert classify_guest_entity("cover.portail_sud", name="Portail") == "gate"
    assert classify_guest_entity("cover.chambre", device_class="shutter") == "shutter"
    assert (
        classify_guest_entity("sensor.jardin", device_class="temperature", name="Extérieur")
        == "outdoor"
    )
    assert (
        classify_guest_entity(
            "sensor.piscine_temp", device_class="temperature", name="Piscine"
        )
        == "pool_temp"
    )
    assert classify_guest_entity("sensor.piscine_ph", unit="pH", name="pH piscine") == (
        "pool_ph"
    )
    assert classify_guest_entity("switch.prise_salon") is None
    assert classify_guest_entity("camera.linea_3000", name="Portail") == "camera"
    assert classify_guest_entity("light.piscine") == "pool_light"
    assert classify_guest_entity("switch.lumiere_bassin", name="Lumière bassin") == (
        "pool_light"
    )
    assert (
        classify_guest_entity(
            "binary_sensor.entree", device_class="doorbell", name="Sonnette"
        )
        == "doorbell"
    )
    assert (
        classify_guest_entity("sensor.evlink_status", name="Borne Schneider")
        == "charger"
    )
    assert (
        classify_guest_entity(
            "binary_sensor.wallbox", device_class="battery_charging", name="Recharge"
        )
        == "charger"
    )
    assert classify_guest_entity("media_player.salon", name="Sonos Amp salon") == (
        "speaker"
    )
    assert (
        classify_guest_entity(
            "media_player.tv_salon", device_class="tv", name="TV salon"
        )
        == "tv"
    )
    assert (
        classify_guest_entity(
            "media_player.living_atv", name="Living Apple TV"
        )
        == "tv"
    )
    assert speaker_view_state("playing") == "playing"
    assert speaker_view_state("paused") == "paused"
    assert speaker_view_state("off") == "idle"
    assert tv_view_state("playing") == "on"
    assert tv_view_state("off") == "off"
    assert tv_view_state("standby") == "off"
    assert is_tv_remote_command("select")
    assert is_tv_remote_command("home")
    assert not is_tv_remote_command("volume")
    assert alarm_view_state("armed_away") == "armed"
    assert alarm_view_state("disarmed") == "disarmed"
    assert charger_view_state("Charging") == "charging"
    assert charger_view_state("Available") == "idle"
    assert charger_view_state("Preparing") == "plugged"
    assert charger_view_state("Finishing") == "finished"
    assert charger_view_state("Charged") == "finished"
    assert charger_view_state("SuspendedEV", level=100) == "finished"
    assert charger_view_state("SuspendedEV", level=64) == "plugged"
    assert charger_view_state("8") == "charging"
    assert charger_view_state("1200", unit="W") == "charging"
    assert charger_view_state("10", unit="W") == "idle"
    assert charger_view_state("64", unit="%") == "idle"
    assert charger_view_state("100", unit="%") == "idle"
    assert charger_charge_level("Charging") is None
    assert charger_charge_level("64", unit="%") == 64
    assert charger_charge_level("on", attributes={"battery_level": 81}) == 81
    assert charger_charge_level("0.8", attributes={"soc": 0.8}) == 80
    merged = combine_charger_views(
        [
            {
                "entity_id": "sensor.evlink_status",
                "name": "Borne",
                "state": "charging",
                "level": None,
                "raw": "Charging",
            },
            {
                "entity_id": "sensor.evlink_soc",
                "name": "SOC véhicule",
                "state": "plugged",
                "level": 64,
                "raw": "64",
            },
        ]
    )
    assert len(merged) == 1
    assert merged[0]["state"] == "charging"
    assert merged[0]["level"] == 64
    assert merged[0]["name"] == "Borne"
    parked = combine_charger_views(
        [
            {
                "entity_id": "sensor.evlink_status",
                "name": "Borne",
                "state": "idle",
                "level": None,
                "raw": "Available",
            },
            {
                "entity_id": "sensor.evlink_soc",
                "name": "SOC véhicule",
                "state": "idle",
                "level": 64,
                "raw": "64",
            },
        ]
    )
    assert parked[0]["state"] == "idle"
    assert parked[0]["level"] == 64
    assert doorbell_is_ringing("on") is True
    assert doorbell_is_ringing("off") is False
    fresh = datetime(2026, 7, 10, 12, 0, 10, tzinfo=UTC)
    assert doorbell_is_ringing("2026-07-10T12:00:00+00:00", now=fresh) is True
    assert doorbell_is_ringing("2026-07-10T11:50:00+00:00", now=fresh) is False
    assert cover_is_open("opening") is True
    domain, service, data = guest_alarm_service(
        "arm", "alarm_control_panel.tyxal", has_tydom=True, code="1234"
    )
    assert (domain, service) == ("deltadore_tydom", "set_mode_using_stored_pin")
    assert data["mode"] == "away"
    assert "code" not in data
    domain, service, data = guest_alarm_service(
        "disarm", "alarm_control_panel.maison", has_tydom=False, code="1234"
    )
    assert (domain, service) == ("alarm_control_panel", "alarm_disarm")
    assert data["code"] == "1234"


def test_public_url_uses_s_path():
    assert public_guest_url("https://www.usvegliu.fr", "Ab3") == (
        "https://www.usvegliu.fr/s/Ab3"
    )
    assert public_guest_url("", "Ab3") == "/usvegliu/s/Ab3"


def test_welcome_mail_targets_guest_concierge_both():
    assert welcome_mail_targets(
        guest_email="ada@villa.fr",
        target_mode="guest",
        concierge_email="desk@agency.com",
    ) == ["ada@villa.fr"]
    assert welcome_mail_targets(
        guest_email="ada@villa.fr",
        target_mode="concierge",
        concierge_email="desk@agency.com",
    ) == ["desk@agency.com"]
    assert welcome_mail_targets(
        guest_email="ada@villa.fr",
        target_mode="both",
        concierge_email="desk@agency.com",
    ) == ["ada@villa.fr", "desk@agency.com"]
    assert welcome_mail_targets(
        guest_email="",
        target_mode="concierge",
        concierge_email="desk@agency.com",
    ) == ["desk@agency.com"]
    assert welcome_mail_targets(
        guest_email="",
        target_mode="guest",
        concierge_email="desk@agency.com",
    ) == []


def test_welcome_mail_due_allows_concierge_without_guest_email():
    record = {
        "guest_email": "",
        "check_in": "2026-07-10T00:00:00+00:00",
        "check_out": "2026-07-17T00:00:00+00:00",
    }
    assert welcome_mail_due(
        record, datetime(2026, 7, 9, tzinfo=UTC), days=2, has_recipient=True
    ) is True
    assert welcome_mail_due(
        record, datetime(2026, 7, 9, tzinfo=UTC), days=2
    ) is False


def test_concierge_forward_prefix_mentions_guest():
    fr = concierge_forward_prefix(
        guest="Ada Lovelace", guest_email="ada@villa.fr", locale="fr"
    )
    assert "À transmettre à Ada" in fr
    assert "ada@villa.fr" in fr
    en = concierge_forward_prefix(
        guest="Ada Lovelace", guest_email=None, locale="en"
    )
    assert "Please forward to Ada" in en


def test_speaker_now_playing_hides_proxy_token_and_idle_meta():
    playing = speaker_now_playing(
        "playing",
        {
            "media_title": "A Case of You",
            "media_artist": "Joni Mitchell",
            "entity_picture": "/api/media_player_proxy/media_player.office?token=SECRET&cache=abc123",
            "media_duration": 262,
            "media_position": 48,
            "supported_features": 2,
        },
    )
    assert playing["media_title"] == "A Case of You"
    assert playing["media_artist"] == "Joni Mitchell"
    assert playing["has_artwork"] is True
    assert playing["artwork_id"] == "abc123"
    assert playing["media_duration"] == 262
    assert playing["media_position"] == 48
    assert playing["can_seek"] is True
    assert "SECRET" not in str(playing)
    no_seek = speaker_now_playing(
        "paused",
        {
            "media_title": "Harvest Moon",
            "media_duration": 303,
            "media_position": 91,
            "supported_features": 0,
        },
    )
    assert no_seek["can_seek"] is False
    assert no_seek["media_duration"] == 303
    idle = speaker_now_playing(
        "idle",
        {
            "media_title": "A Case of You",
            "entity_picture": "/api/media_player_proxy/media_player.office?token=SECRET&cache=abc123",
            "media_duration": 262,
            "supported_features": 2,
        },
    )
    assert idle["media_title"] is None
    assert idle["has_artwork"] is False
    assert idle["artwork_id"] == ""
    assert idle["can_seek"] is False
    assert idle["media_duration"] is None
    assert speaker_seek_position(400, 262) == 262
    assert speaker_seek_position(-3, 262) is None
    assert speaker_seek_position(12, None) is None


def test_speaker_groups_stay_inside_maison_zones():
    assert speaker_can_group({"supported_features": 524288}) is True
    assert speaker_can_group({"supported_features": 2}) is False
    assert speaker_group_members(
        {"group_members": ["media_player.office", "media_player.office", ""]}
    ) == ["media_player.office"]
    assert parse_speaker_join_members("media_player.guest") == ["media_player.guest"]
    grouped = annotate_speaker_groups(
        [
            {
                "entity_id": "media_player.office",
                "name": "Office",
                "state": "playing",
                "group_members": [
                    "media_player.office",
                    "media_player.guest",
                    "media_player.hidden",
                ],
            },
            {
                "entity_id": "media_player.guest",
                "name": "Guest Room",
                "state": "playing",
                "group_members": ["media_player.office", "media_player.guest"],
            },
            {
                "entity_id": "media_player.living",
                "name": "Livingroom",
                "state": "idle",
                "group_members": [],
            },
        ]
    )
    by_id = {item["entity_id"]: item for item in grouped}
    assert by_id["media_player.office"]["group_role"] == "master"
    assert by_id["media_player.guest"]["group_role"] == "member"
    assert by_id["media_player.guest"]["group_master"] == "media_player.office"
    assert "media_player.hidden" not in by_id["media_player.office"]["group_members"]
    assert by_id["media_player.living"]["group_role"] == "solo"
    idle_group = annotate_speaker_groups(
        [
            {
                "entity_id": "media_player.office",
                "name": "Office",
                "state": "idle",
                "group_members": ["media_player.office", "media_player.guest"],
            },
            {
                "entity_id": "media_player.guest",
                "name": "Guest Room",
                "state": "idle",
                "group_members": ["media_player.office", "media_player.guest"],
            },
            {
                "entity_id": "media_player.living",
                "name": "Livingroom",
                "state": "idle",
                "group_members": [],
            },
        ]
    )
    idle_by_id = {item["entity_id"]: item for item in idle_group}
    assert idle_by_id["media_player.office"]["group_role"] == "master"
    assert idle_by_id["media_player.guest"]["group_role"] == "member"
    assert idle_by_id["media_player.guest"]["group_master"] == "media_player.office"
    assert idle_by_id["media_player.living"]["group_role"] == "solo"
