"""Named guest sound zones (WiiM / Sonos / media_player)."""

from __future__ import annotations

from custom_components.usvegliu.guest_sound import (
    GUEST_SOUND_SLOTS,
    guest_sound_option_keys,
    mapping_for_player,
    parse_guest_sound_mappings,
)


def test_parse_guest_sound_mappings_skips_empty_slots():
    options = {
        "guest_sound_1_name": "Salon",
        "guest_sound_1_player": "media_player.wiim_salon",
        "guest_sound_2_player": "",
        "guest_sound_3_name": "Terrasse",
        "guest_sound_3_player": "media_player.wiim_terrasse",
    }
    mapped = parse_guest_sound_mappings(options)
    assert len(mapped) == 2
    assert mapped[0]["slot"] == 1
    assert mapped[0]["name"] == "Salon"
    assert mapped[0]["player_entity_id"] == "media_player.wiim_salon"
    assert mapped[1]["slot"] == 3
    assert mapping_for_player(mapped, "media_player.wiim_terrasse")["slot"] == 3
    assert mapping_for_player(mapped, "media_player.other") is None


def test_guest_sound_option_keys_cover_six_slots():
    keys = guest_sound_option_keys()
    assert GUEST_SOUND_SLOTS == 6
    assert len(keys) == 12
    assert "guest_sound_1_name" in keys
    assert "guest_sound_6_player" in keys
    assert parse_guest_sound_mappings({}) == []
    assert parse_guest_sound_mappings(None) == []
