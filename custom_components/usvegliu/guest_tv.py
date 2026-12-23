"""Fixed guest TV pairings (Pulse-Eight neo as backbone).

Each guest TV is locked to one Apple TV in Usvegliu options, plus an
optional CCTV matrix input. When the guest opens that TV, Maison routes
the neo output to the Apple TV. Inside the TV, the guest can switch the
same output to the CCTV input, then back to Apple TV.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

GUEST_TV_SLOTS = 4
TV_SOURCE_APPLE = "apple_tv"
TV_SOURCE_CAMERAS = "cameras"
_SOURCE_BAY = re.compile(r"^(\d+)\s*:")
_INPUT_BAY = re.compile(r"\bInput\s+(\d+)\b", re.IGNORECASE)
_PLAYER_INPUT = re.compile(r"_player_Input/(\d+)$")


def guest_tv_name_key(slot: int) -> str:
    return f"guest_tv_{slot}_name"


def guest_tv_atv_key(slot: int) -> str:
    return f"guest_tv_{slot}_atv"


def guest_tv_neo_output_key(slot: int) -> str:
    return f"guest_tv_{slot}_neo_output"


def guest_tv_neo_input_key(slot: int) -> str:
    return f"guest_tv_{slot}_neo_input"


def guest_tv_neo_cctv_key(slot: int) -> str:
    return f"guest_tv_{slot}_neo_cctv"


def guest_tv_option_keys() -> tuple[str, ...]:
    keys: list[str] = []
    for slot in range(1, GUEST_TV_SLOTS + 1):
        keys.extend(
            (
                guest_tv_name_key(slot),
                guest_tv_atv_key(slot),
                guest_tv_neo_output_key(slot),
                guest_tv_neo_input_key(slot),
                guest_tv_neo_cctv_key(slot),
            )
        )
    return tuple(keys)


def parse_guest_tv_mappings(options: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Return configured guest TVs (slot order). Empty slots are skipped."""
    opts = options or {}
    mapped: list[dict[str, Any]] = []
    for slot in range(1, GUEST_TV_SLOTS + 1):
        atv = str(opts.get(guest_tv_atv_key(slot)) or "").strip()
        if not atv:
            continue
        name = str(opts.get(guest_tv_name_key(slot)) or "").strip()
        neo_output = str(opts.get(guest_tv_neo_output_key(slot)) or "").strip()
        neo_input = str(opts.get(guest_tv_neo_input_key(slot)) or "").strip()
        neo_cctv = str(opts.get(guest_tv_neo_cctv_key(slot)) or "").strip()
        mapped.append(
            {
                "slot": slot,
                "name": name,
                "atv_entity_id": atv,
                "neo_output": neo_output or None,
                "neo_input": neo_input or None,
                "neo_cctv": neo_cctv or None,
            }
        )
    return mapped


def mapping_for_atv(
    mappings: list[dict[str, Any]], entity_id: str
) -> dict[str, Any] | None:
    fold = str(entity_id or "").strip()
    for item in mappings:
        if item.get("atv_entity_id") == fold:
            return item
    return None


def tv_cameras_available(mapping: Mapping[str, Any] | None) -> bool:
    """Cameras need both the TV output and the CCTV matrix input."""
    if not mapping:
        return False
    return bool(
        str(mapping.get("neo_output") or "").strip()
        and str(mapping.get("neo_cctv") or "").strip()
    )


def normalize_tv_source(value: Any) -> str | None:
    fold = str(value or "").strip().casefold().replace("-", "_").replace(" ", "_")
    if fold in {TV_SOURCE_APPLE, "atv", "appletv"}:
        return TV_SOURCE_APPLE
    if fold in {TV_SOURCE_CAMERAS, "camera", "cctv"}:
        return TV_SOURCE_CAMERAS
    return None


def neo_input_for_source(
    mapping: Mapping[str, Any] | None, source: str
) -> str | None:
    if not mapping:
        return None
    if source == TV_SOURCE_CAMERAS:
        return str(mapping.get("neo_cctv") or "").strip() or None
    return str(mapping.get("neo_input") or "").strip() or None


def current_guest_tv_source(hass: Any, mapping: Mapping[str, Any] | None) -> str:
    """Apple TV unless the matrix output currently shows the CCTV input."""
    if not tv_cameras_available(mapping):
        return TV_SOURCE_APPLE
    assert mapping is not None
    output_id = str(mapping.get("neo_output") or "").strip()
    state = hass.states.get(output_id) if output_id else None
    current = ""
    if state is not None:
        current = str(state.attributes.get("source") or "").strip()
    if current and _source_matches_input(hass, str(mapping.get("neo_cctv") or ""), current):
        return TV_SOURCE_CAMERAS
    return TV_SOURCE_APPLE


async def async_ensure_neo_route(
    hass: Any,
    mapping: Mapping[str, Any] | None,
    source: str = TV_SOURCE_APPLE,
) -> None:
    """Force Pulse-Eight output ← Apple TV or CCTV input. No-op when unset."""
    if not mapping:
        return
    wanted = normalize_tv_source(source) or TV_SOURCE_APPLE
    if wanted == TV_SOURCE_CAMERAS and not tv_cameras_available(mapping):
        return
    output_id = str(mapping.get("neo_output") or "").strip()
    input_id = neo_input_for_source(mapping, wanted) or ""
    if not output_id or not input_id:
        return
    if hass.services.has_service("pulse_eight", "set_route"):
        await hass.services.async_call(
            "pulse_eight",
            "set_route",
            {"output": output_id, "input": input_id},
            blocking=True,
        )
        return
    # Fallback when the Pulse-Eight integration is absent: select_source by name.
    label = _neo_source_label(hass, input_id)
    if not label:
        return
    await hass.services.async_call(
        "media_player",
        "select_source",
        {"entity_id": output_id, "source": label},
        blocking=True,
    )


def _source_matches_input(hass: Any, input_id: str, current: str) -> bool:
    fold = current.casefold()
    if not fold or not input_id:
        return False
    if fold == input_id.casefold():
        return True
    # Pulse-Eight reports the routed source as "8: CCTV". The input player
    # friendly name is the device name plus "CEC", e.g. "Input 8: CCTV CEC".
    source_bay = _bay_from_source(current)
    input_bay = _neo_input_bay(hass, input_id)
    if source_bay is not None and input_bay is not None:
        return source_bay == input_bay
    label = _neo_source_label(hass, input_id)
    if label and fold == label.casefold():
        return True
    source_name = current.split(":", 1)[1].strip() if ":" in current else current
    if label and source_name and source_name.casefold() == label.casefold():
        return True
    if "." in input_id:
        object_id = input_id.split(".", 1)[1].replace("_", " ").casefold()
        if fold == object_id or source_name.casefold() == object_id:
            return True
    return False


def _bay_from_source(current: str) -> int | None:
    match = _SOURCE_BAY.match(current.strip())
    if not match:
        return None
    number = int(match.group(1))
    return number - 1 if number > 0 else None


def _neo_input_bay(hass: Any, input_id: str) -> int | None:
    try:
        from homeassistant.helpers import entity_registry as er

        entry = er.async_get(hass).async_get(input_id)
        unique_id = str(getattr(entry, "unique_id", "") or "")
        found = _PLAYER_INPUT.search(unique_id)
        if found:
            return int(found.group(1))
    except Exception:  # noqa: BLE001 — registry optional in unit tests
        pass
    state = hass.states.get(input_id)
    if state is None:
        return None
    for key in ("friendly_name",):
        found = _INPUT_BAY.search(str(state.attributes.get(key) or ""))
        if found:
            return int(found.group(1)) - 1
    return None


def _neo_source_label(hass: Any, input_id: str) -> str | None:
    state = hass.states.get(input_id)
    if state is None:
        return None
    name = str(state.attributes.get("friendly_name") or "").strip()
    if name:
        return name
    if "." in input_id:
        return input_id.split(".", 1)[1].replace("_", " ")
    return None
