"""Named guest sound zones (WiiM / Sonos / any media_player).

Same idea as guest TV slots: the owner picks friendly names and
``media_player`` entities in Options. Maison shows those labels instead of
raw HA friendly names. Empty slots are skipped; with no slots configured the
allow-list speakers still appear as before.
"""

from __future__ import annotations

from typing import Any, Mapping

GUEST_SOUND_SLOTS = 6


def guest_sound_name_key(slot: int) -> str:
    return f"guest_sound_{slot}_name"


def guest_sound_player_key(slot: int) -> str:
    return f"guest_sound_{slot}_player"


def guest_sound_option_keys() -> tuple[str, ...]:
    keys: list[str] = []
    for slot in range(1, GUEST_SOUND_SLOTS + 1):
        keys.extend((guest_sound_name_key(slot), guest_sound_player_key(slot)))
    return tuple(keys)


def parse_guest_sound_mappings(options: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Return configured sound zones (slot order). Empty slots are skipped."""
    opts = options or {}
    mapped: list[dict[str, Any]] = []
    for slot in range(1, GUEST_SOUND_SLOTS + 1):
        player = str(opts.get(guest_sound_player_key(slot)) or "").strip()
        if not player:
            continue
        name = str(opts.get(guest_sound_name_key(slot)) or "").strip()
        mapped.append(
            {
                "slot": slot,
                "name": name,
                "player_entity_id": player,
            }
        )
    return mapped


def mapping_for_player(
    mappings: list[dict[str, Any]], entity_id: str
) -> dict[str, Any] | None:
    fold = str(entity_id or "").strip()
    for item in mappings:
        if item.get("player_entity_id") == fold:
            return item
    return None
