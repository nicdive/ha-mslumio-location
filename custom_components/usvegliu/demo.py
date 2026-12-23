"""In-memory villa for the guest web app demo switch.

No Home Assistant import: the snapshot overlay and guest commands are
unit-tested against this catalog.
"""

from __future__ import annotations

import time
from typing import Any, Mapping

from .guest_session import (
    HOUSE_COOL,
    annotate_speaker_groups,
    climate_activity,
    house_mode_label,
    parse_speaker_join_members,
    speaker_seek_position,
)

DEMO_MARKER = "usvegliu_demo_"
DEMO_VOUCHER = "DEMO12"
DEMO_NUKI = "258369"

_LIST_KEYS = (
    "climates",
    "lights",
    "scenes",
    "locks",
    "garages",
    "gates",
    "shutters",
    "alarms",
    "pool_lights",
    "chargers",
    "doorbells",
    "cameras",
    "speakers",
    "tvs",
    "metrics",
)


def is_demo_entity(entity_id: str) -> bool:
    """True for the synthetic ids used only while the demo switch is on."""
    return DEMO_MARKER in str(entity_id or "")


def _eid(domain: str, slug: str) -> str:
    return f"{domain}.{DEMO_MARKER}{slug}"


def _climate(
    slug: str,
    name: str,
    *,
    measured: float,
    setpoint: float,
    on: bool,
    fan: int,
    house_mode: str,
) -> dict[str, Any]:
    hvac = house_mode if on else "off"
    return {
        "entity_id": _eid("climate", slug),
        "name": name,
        "group": name,
        "measured": measured,
        "setpoint": setpoint,
        "on": on,
        "hvac_mode": hvac,
        "activity": climate_activity(
            on=on, house_mode=house_mode, measured=measured, setpoint=setpoint
        ),
        "supports_fan": True,
        "fan": fan,
        "min": 16,
        "max": 28,
    }


def _refresh_climates(
    climates: list[dict[str, Any]], house_mode: str
) -> list[dict[str, Any]]:
    refreshed: list[dict[str, Any]] = []
    for room in climates:
        item = dict(room)
        on = bool(item.get("on"))
        measured = item.get("measured")
        setpoint = item.get("setpoint")
        item["on"] = on
        item["hvac_mode"] = house_mode if on else "off"
        item["activity"] = climate_activity(
            on=on,
            house_mode=house_mode,
            measured=None if measured is None else float(measured),
            setpoint=None if setpoint is None else float(setpoint),
        )
        refreshed.append(item)
    return refreshed


def build_demo_villa(house_mode: str = HOUSE_COOL) -> dict[str, Any]:
    """A full U Svegliu-shaped guest snapshot: ten rooms, car, pool, sound."""
    mode = house_mode if house_mode in {"heat", "cool"} else HOUSE_COOL
    climates = [
        _climate("salon", "Salon", measured=26.5, setpoint=24, on=True, fan=2, house_mode=mode),
        _climate("cuisine", "Cuisine", measured=25.0, setpoint=24, on=True, fan=1, house_mode=mode),
        _climate(
            "salle_a_manger",
            "Salle à manger",
            measured=25.5,
            setpoint=24,
            on=False,
            fan=2,
            house_mode=mode,
        ),
        _climate("suite", "Suite", measured=27.0, setpoint=23, on=True, fan=3, house_mode=mode),
        _climate(
            "chambre_2", "Chambre 2", measured=24.0, setpoint=24, on=True, fan=1, house_mode=mode
        ),
        _climate(
            "chambre_3", "Chambre 3", measured=26.0, setpoint=25, on=False, fan=2, house_mode=mode
        ),
        _climate("bureau", "Bureau", measured=26.0, setpoint=24, on=True, fan=2, house_mode=mode),
        _climate(
            "sport", "Salle de sport", measured=28.0, setpoint=22, on=True, fan=3, house_mode=mode
        ),
        _climate("spa", "Spa", measured=25.0, setpoint=26, on=True, fan=1, house_mode=mode),
        _climate(
            "terrasse", "Terrasse", measured=29.0, setpoint=26, on=False, fan=2, house_mode=mode
        ),
    ]
    return {
        "mode": mode,
        "mode_label": house_mode_label(mode),
        "climates": climates,
        "lights": [
            {
                "entity_id": _eid("light", "salon_plafond"),
                "name": "Plafond",
                "group": "Salon",
                "on": True,
                "brightness": 180,
                "brightness_pct": 71,
                "dimmable": True,
            },
            {
                "entity_id": _eid("light", "salon_applique"),
                "name": "Applique",
                "group": "Salon",
                "on": False,
                "brightness": 40,
                "brightness_pct": 16,
                "dimmable": True,
            },
            {
                "entity_id": _eid("light", "cuisine"),
                "name": "Îlot",
                "group": "Cuisine",
                "on": False,
                "brightness": 40,
                "brightness_pct": 16,
                "dimmable": True,
            },
            {
                "entity_id": _eid("light", "terrasse"),
                "name": "Extérieur",
                "group": "Terrasse",
                "on": True,
                "brightness": 120,
                "brightness_pct": 47,
                "dimmable": True,
            },
            {
                "entity_id": _eid("light", "suite"),
                "name": "Chevet",
                "group": "Suite",
                "on": False,
                "brightness": 0,
                "brightness_pct": 0,
                "dimmable": True,
            },
        ],
        "scenes": [
            {"entity_id": _eid("scene", "soiree"), "name": "Soirée"},
            {"entity_id": _eid("scene", "nuit"), "name": "Nuit"},
        ],
        "locks": [
            {
                "entity_id": _eid("lock", "porte"),
                "name": "Porte d'entrée",
                "locked": True,
                "state": "locked",
            }
        ],
        "garages": [
            {
                "entity_id": _eid("cover", "garage"),
                "name": "Garage",
                "kind": "garage",
                "open": False,
                "moving": False,
                "state": "closed",
            }
        ],
        "gates": [
            {
                "entity_id": _eid("cover", "portail"),
                "name": "Portail",
                "kind": "gate",
                "open": False,
                "moving": False,
                "state": "closed",
            }
        ],
        "shutters": [
            {
                "entity_id": _eid("cover", "volet_salon"),
                "name": "Volet salon",
                "kind": "shutter",
                "open": True,
                "moving": False,
                "state": "open",
            },
            {
                "entity_id": _eid("cover", "volet_suite"),
                "name": "Volet suite",
                "kind": "shutter",
                "open": False,
                "moving": False,
                "state": "closed",
            },
        ],
        "alarms": [
            {
                "entity_id": _eid("alarm_control_panel", "alarme"),
                "name": "Alarme",
                "state": "disarmed",
                "raw": "disarmed",
            }
        ],
        "pool_lights": [
            {
                "entity_id": _eid("light", "piscine"),
                "name": "Lumière piscine",
                "group": "Piscine",
                "on": False,
                "brightness": 0,
                "brightness_pct": 0,
                "dimmable": True,
            }
        ],
        "chargers": [
            {
                "entity_id": _eid("sensor", "borne"),
                "name": "Borne",
                "state": "charging",
                "level": 64,
                "raw": "Charging",
            }
        ],
        "doorbells": [
            {
                "entity_id": _eid("binary_sensor", "sonnette"),
                "name": "Visiophone",
                "ringing": False,
                "state": "idle",
                "raw": "off",
            }
        ],
        "cameras": [],
        "speakers": [
            {
                "entity_id": _eid("media_player", "salon"),
                "name": "Salon",
                "state": "playing",
                "volume": 38,
                "muted": False,
                "media_title": "A Case of You",
                "media_artist": "Joni Mitchell",
                "has_artwork": True,
                "artwork_id": "demo-salon",
                "media_duration": 262,
                "media_position": 48,
                "media_position_updated_at": time.time(),
                "can_seek": True,
                "can_group": True,
                "group_members": [],
            },
            {
                "entity_id": _eid("media_player", "terrasse"),
                "name": "Terrasse",
                "state": "paused",
                "volume": 22,
                "muted": False,
                "media_title": "Harvest Moon",
                "media_artist": "Neil Young",
                "has_artwork": True,
                "artwork_id": "demo-terrasse",
                "media_duration": 303,
                "media_position": 91,
                "media_position_updated_at": time.time(),
                "can_seek": False,
                "can_group": True,
                "group_members": [],
            },
            {
                "entity_id": _eid("media_player", "piscine"),
                "name": "Piscine",
                "state": "idle",
                "volume": 15,
                "muted": False,
                "can_group": True,
                "group_members": [],
            },
        ],
        "tvs": [
            {
                "entity_id": _eid("media_player", "living_atv"),
                "name": "Living room",
                "state": "on",
                "volume": 28,
                "muted": False,
                "remote_entity_id": _eid("remote", "living_atv"),
                "supports_remote": True,
                "can_cameras": True,
                "source": "apple_tv",
            },
            {
                "entity_id": _eid("media_player", "kitchen_atv"),
                "name": "Kitchen",
                "state": "off",
                "volume": 18,
                "muted": False,
                "remote_entity_id": _eid("remote", "kitchen_atv"),
                "supports_remote": True,
                "can_cameras": True,
                "source": "apple_tv",
            },
            {
                "entity_id": _eid("media_player", "master_atv"),
                "name": "Master bedroom",
                "state": "on",
                "volume": 22,
                "muted": False,
                "remote_entity_id": _eid("remote", "master_atv"),
                "supports_remote": True,
                "can_cameras": True,
                "source": "apple_tv",
            },
        ],
        "metrics": [
            {
                "entity_id": _eid("sensor", "exterieur"),
                "kind": "outdoor",
                "label": "Extérieur",
                "value": 24.0,
                "unit": "°",
            },
            {
                "entity_id": _eid("sensor", "eau"),
                "kind": "pool_temp",
                "label": "Piscine",
                "value": 27.5,
                "unit": "°",
            },
            {
                "entity_id": _eid("sensor", "ph"),
                "kind": "pool_ph",
                "label": "pH",
                "value": 7.2,
                "unit": "",
            },
        ],
        "weather": {
            "place": "Lumio",
            "label": "Ensoleillé",
            "icon": "sun",
            "code": 0,
            "temperature": 24,
            "high": 27,
            "low": 19,
            "wind": 12,
        },
    }


def demo_entity_ids(villa: dict[str, Any] | None) -> list[str]:
    """Every synthetic entity id currently in the demo villa."""
    ids: list[str] = []
    for key in _LIST_KEYS:
        for item in (villa or {}).get(key) or []:
            entity_id = str(item.get("entity_id") or "")
            if entity_id:
                ids.append(entity_id)
    return ids


def demo_entity_kind(villa: dict[str, Any] | None, entity_id: str) -> str | None:
    """Guest kind for one demo entity, or None."""
    mapping = {
        "climates": "climate",
        "lights": "light",
        "scenes": "scene",
        "locks": "lock",
        "garages": "garage",
        "gates": "gate",
        "shutters": "shutter",
        "alarms": "alarm",
        "pool_lights": "pool_light",
        "chargers": "charger",
        "doorbells": "doorbell",
        "cameras": "camera",
        "speakers": "speaker",
        "tvs": "tv",
    }
    for key, kind in mapping.items():
        for item in (villa or {}).get(key) or []:
            if item.get("entity_id") == entity_id:
                return kind
    return None


def _find(villa: dict[str, Any], entity_id: str) -> tuple[str, dict[str, Any]] | None:
    for key in _LIST_KEYS:
        items = villa.get(key) or []
        for item in items:
            if item.get("entity_id") == entity_id:
                return key, item
    return None


def apply_demo_climate(
    villa: dict[str, Any],
    entity_id: str,
    body: dict[str, Any],
    *,
    house_mode: str,
) -> dict[str, Any] | None:
    """Mutate one demo thermostat. Returns the updated room view."""
    found = _find(villa, entity_id)
    if found is None or found[0] != "climates":
        return None
    _, room = found
    if "on" in body:
        room["on"] = bool(body["on"])
    if "setpoint" in body and body["setpoint"] is not None:
        try:
            value = float(body["setpoint"])
        except (TypeError, ValueError):
            value = float(room.get("setpoint") or 22)
        room["setpoint"] = max(16.0, min(28.0, round(value, 1)))
    if "fan" in body and body["fan"] is not None:
        try:
            fan = int(body["fan"])
        except (TypeError, ValueError):
            fan = 2
        room["fan"] = max(1, min(3, fan))
    villa["climates"] = _refresh_climates(list(villa.get("climates") or []), house_mode)
    for item in villa["climates"]:
        if item.get("entity_id") == entity_id:
            return item
    return room


def apply_demo_command(
    villa: dict[str, Any],
    entity_id: str,
    kind: str,
    action: str,
    value: Any = None,
) -> dict[str, Any] | None:
    """Mutate a demo light, cover, lock, alarm or speaker. Raises ValueError."""
    found = _find(villa, entity_id)
    if found is None:
        return None
    _key, item = found
    if kind in {"light", "pool_light"}:
        if action == "brightness":
            try:
                pct = int(round(float(value) / 10.0) * 10)
            except (TypeError, ValueError) as exc:
                raise ValueError("bad_action") from exc
            pct = max(0, min(100, pct))
            item["on"] = pct > 0
            item["brightness"] = int(round(pct / 100.0 * 255.0)) if pct else 0
            item["brightness_pct"] = pct
            item["dimmable"] = True
            return item
        if action not in {"on", "off", "toggle"}:
            raise ValueError("bad_action")
        if action == "toggle":
            item["on"] = not bool(item.get("on"))
        else:
            item["on"] = action == "on"
        if item["on"]:
            current = int(item.get("brightness") or 0)
            item["brightness"] = current if current > 0 else 180
            item["brightness_pct"] = int(round(item["brightness"] / 255.0 * 100.0))
        else:
            item["brightness"] = 0
            item["brightness_pct"] = 0
        item["dimmable"] = True
        return item
    if kind == "scene":
        if action != "activate":
            raise ValueError("bad_action")
        return item
    if kind in {"garage", "gate", "shutter"}:
        if action not in {"open", "close", "stop"}:
            raise ValueError("bad_action")
        if action == "stop":
            item["moving"] = False
        else:
            item["open"] = action == "open"
            item["moving"] = False
            item["state"] = "open" if item["open"] else "closed"
        return item
    if kind == "lock":
        if action not in {"lock", "unlock"}:
            raise ValueError("bad_action")
        item["locked"] = action == "lock"
        item["state"] = "locked" if item["locked"] else "unlocked"
        return item
    if kind == "alarm":
        if action not in {"arm", "disarm"}:
            raise ValueError("bad_action")
        item["state"] = "armed" if action == "arm" else "disarmed"
        item["raw"] = "armed_away" if action == "arm" else "disarmed"
        return item
    if kind == "speaker":
        if action in {"join", "unjoin"}:
            return _apply_demo_group(villa, item, action, value)
        return _apply_demo_speaker(item, action, value)
    if kind == "tv":
        return _apply_demo_tv(item, action, value)
    raise ValueError("bad_action")


def demo_speaker_position(item: Mapping[str, Any]) -> float:
    """Current demo playhead, advancing while the zone is playing."""
    try:
        position = float(item.get("media_position") or 0)
    except (TypeError, ValueError):
        position = 0.0
    duration = item.get("media_duration")
    try:
        length = float(duration) if duration is not None else None
    except (TypeError, ValueError):
        length = None
    if str(item.get("state") or "") == "playing":
        try:
            stamped = float(item.get("media_position_updated_at") or time.time())
        except (TypeError, ValueError):
            stamped = time.time()
        position += max(0.0, time.time() - stamped)
    if length is not None and length > 0:
        position = min(length, position)
    return max(0.0, position)


def _stamp_demo_speaker(item: dict[str, Any], position: float | None = None) -> None:
    item["media_position"] = (
        demo_speaker_position(item) if position is None else max(0.0, float(position))
    )
    item["media_position_updated_at"] = time.time()


def demo_album_svg(item: Mapping[str, Any]) -> str:
    """Small generated cover for the demo villa. No remote artwork."""
    title = str(item.get("media_title") or item.get("name") or "♪")
    mark = "".join(part[0] for part in title.split()[:2]).upper() or "♪"
    hue = 148 if "terrasse" in str(item.get("entity_id") or "") else 32
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">'
        f'<rect width="256" height="256" fill="hsl({hue} 28% 28%)"/>'
        f'<circle cx="128" cy="128" r="78" fill="hsl({hue} 22% 42%)"/>'
        f'<circle cx="128" cy="128" r="18" fill="hsl({hue} 18% 18%)"/>'
        f'<text x="128" y="138" text-anchor="middle" fill="#f7f3ec" '
        f'font-family="Georgia, serif" font-size="36">{mark}</text>'
        "</svg>"
    )


def _demo_group_ids(speakers: list[dict[str, Any]], entity_id: str) -> list[str]:
    by_id = {str(item.get("entity_id") or ""): item for item in speakers}
    seed = by_id.get(entity_id) or {}
    members = [
        member
        for member in (seed.get("group_members") or [])
        if member in by_id
    ]
    if entity_id not in members:
        members = [entity_id, *members]
    return members


def _set_demo_group(speakers: list[dict[str, Any]], members: list[str]) -> None:
    group = list(dict.fromkeys(members))
    for item in speakers:
        entity_id = str(item.get("entity_id") or "")
        if entity_id in group and len(group) > 1:
            item["group_members"] = list(group)
        elif entity_id in group:
            item["group_members"] = []


def _apply_demo_group(
    villa: dict[str, Any],
    item: dict[str, Any],
    action: str,
    value: Any,
) -> dict[str, Any]:
    speakers = list(villa.get("speakers") or [])
    entity_id = str(item.get("entity_id") or "")
    if action == "join":
        members = [
            member
            for member in parse_speaker_join_members(value)
            if member != entity_id
        ]
        known = {str(row.get("entity_id") or "") for row in speakers}
        if not members or any(member not in known for member in members):
            raise ValueError("bad_action")
        group = _demo_group_ids(speakers, entity_id)
        for member in members:
            for other in _demo_group_ids(speakers, member):
                if other not in group:
                    group.append(other)
        _set_demo_group(speakers, group)
        master = next(row for row in speakers if row.get("entity_id") == entity_id)
        for row in speakers:
            if row.get("entity_id") in group and row is not master:
                row["state"] = master.get("state") or "playing"
                row["media_title"] = master.get("media_title")
                row["media_artist"] = master.get("media_artist")
                row["has_artwork"] = master.get("has_artwork")
                row["artwork_id"] = master.get("artwork_id")
                row["media_duration"] = master.get("media_duration")
                row["media_position"] = master.get("media_position")
                row["media_position_updated_at"] = master.get("media_position_updated_at")
                row["can_seek"] = master.get("can_seek")
        villa["speakers"] = speakers
        return item
    current = _demo_group_ids(speakers, entity_id)
    remain = [member for member in current if member != entity_id]
    master = current[0] if current else entity_id
    item["group_members"] = []
    if entity_id != master and str(item.get("state") or "") in {"playing", "paused"}:
        item["state"] = "idle"
        item["media_title"] = None
        item["media_artist"] = None
        item["has_artwork"] = False
    _set_demo_group(speakers, remain)
    villa["speakers"] = speakers
    return item


def _refresh_demo_speakers(speakers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    refreshed: list[dict[str, Any]] = []
    for item in speakers:
        row = dict(item)
        if row.get("media_duration") is not None:
            row["media_position"] = demo_speaker_position(item)
            row["media_position_updated_at"] = time.time()
        refreshed.append(row)
    return annotate_speaker_groups(refreshed)


def _apply_demo_speaker(item: dict[str, Any], action: str, value: Any) -> dict[str, Any]:
    if action == "volume":
        try:
            level = float(value)
        except (TypeError, ValueError) as err:
            raise ValueError("bad_action") from err
        item["volume"] = int(max(0, min(100, round(level))))
        return item
    if action == "mute":
        item["muted"] = True
        return item
    if action == "unmute":
        item["muted"] = False
        return item
    if action == "play":
        if str(item.get("state") or "") != "paused":
            raise ValueError("bad_action")
        _stamp_demo_speaker(item)
        item["state"] = "playing"
        return item
    if action in {"pause", "stop"}:
        _stamp_demo_speaker(item)
        item["state"] = "paused" if action == "pause" else "idle"
        return item
    if action == "seek":
        if not item.get("can_seek"):
            raise ValueError("bad_action")
        position = speaker_seek_position(value, item.get("media_duration"))
        if position is None:
            raise ValueError("bad_action")
        _stamp_demo_speaker(item, position)
        return item
    raise ValueError("bad_action")


def _apply_demo_tv(item: dict[str, Any], action: str, value: Any) -> dict[str, Any]:
    fold = str(action or "").casefold().strip()
    if fold == "source":
        wanted = str(value or "").strip().casefold().replace("-", "_")
        if wanted in {"apple_tv", "atv"}:
            item["source"] = "apple_tv"
            item["state"] = "on"
            return item
        if wanted in {"cameras", "camera", "cctv"} and item.get("can_cameras"):
            item["source"] = "cameras"
            item["state"] = "on"
            return item
        raise ValueError("bad_action")
    if fold == "volume":
        try:
            level = float(value)
        except (TypeError, ValueError) as err:
            raise ValueError("bad_action") from err
        item["volume"] = int(max(0, min(100, round(level))))
        return item
    if fold == "volume_up":
        item["volume"] = int(min(100, int(item.get("volume") or 0) + 5))
        return item
    if fold == "volume_down":
        item["volume"] = int(max(0, int(item.get("volume") or 0) - 5))
        return item
    if fold == "mute":
        item["muted"] = True
        return item
    if fold == "unmute":
        item["muted"] = False
        return item
    if fold in {"on", "turn_on", "power_on", "wakeup"}:
        item["state"] = "on"
        if item.get("can_cameras"):
            item["source"] = "apple_tv"
        return item
    if fold in {"off", "turn_off", "power_off", "suspend"}:
        item["state"] = "off"
        return item
    if fold in {
        "up",
        "down",
        "left",
        "right",
        "select",
        "menu",
        "home",
        "home_hold",
        "top_menu",
        "play",
        "pause",
        "stop",
        "next",
        "previous",
        "skip_forward",
        "skip_backward",
    }:
        # Navigation is fire-and-forget in demo; keep TV awake.
        if item.get("source") == "cameras":
            raise ValueError("bad_action")
        item["state"] = "on"
        item["last_remote"] = fold
        return item
    raise ValueError("bad_action")


# 49 Ledbury has no garage / gate / shutters / EV / pool in Maison.
_LEDBURY_DEMO_OMIT = frozenset(
    {"garages", "gates", "shutters", "chargers", "pool_lights"}
)


def overlay_demo_snapshot(
    payload: dict[str, Any],
    villa: dict[str, Any],
    *,
    house_mode: str,
    brand: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Replace guest equipment with the demo villa. Keep stay identity."""
    from .branding import brand_heat_only

    out = dict(payload)
    mode = house_mode if house_mode in {"heat", "cool"} else str(villa.get("mode") or HOUSE_COOL)
    out["demo"] = True
    out["mode"] = mode
    out["mode_label"] = house_mode_label(mode)
    out["climates"] = _refresh_climates(list(villa.get("climates") or []), mode)
    ledbury = brand_heat_only(brand)
    for key in _LIST_KEYS:
        if key == "climates":
            continue
        if ledbury and key in _LEDBURY_DEMO_OMIT:
            out[key] = []
            continue
        if key in villa:
            rows = list(villa.get(key) or [])
            out[key] = _refresh_demo_speakers(rows) if key == "speakers" else rows
    if villa.get("metrics"):
        metrics = list(villa["metrics"])
        if ledbury:
            metrics = [
                item
                for item in metrics
                if str(item.get("kind") or "") not in {"pool_temp", "pool_ph"}
            ]
        out["metrics"] = metrics
    if not out.get("weather") and villa.get("weather"):
        out["weather"] = dict(villa["weather"])
    info = dict(out.get("informations") or {})
    if not info.get("voucher_code") and not info.get("voucher_revoked"):
        info["voucher_code"] = DEMO_VOUCHER
    if ledbury:
        # No keypad door code at Ledbury.
        info.pop("nuki_code", None)
        info["nuki_revoked"] = False
    elif not info.get("nuki_code") and not info.get("nuki_revoked"):
        info["nuki_code"] = DEMO_NUKI
    out["informations"] = info
    if not str(out.get("guest") or "").strip():
        out["guest"] = "Essai"
    return out
