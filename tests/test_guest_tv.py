"""Fixed guest TV ↔ Apple TV mappings (Pulse-Eight route)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

from custom_components.usvegliu.guest_tv import (
    TV_SOURCE_CAMERAS,
    async_ensure_neo_route,
    current_guest_tv_source,
    mapping_for_atv,
    parse_guest_tv_mappings,
    tv_cameras_available,
)


def test_parse_guest_tv_mappings_skips_empty_slots():
    options = {
        "guest_tv_1_name": "Living",
        "guest_tv_1_atv": "media_player.living_atv",
        "guest_tv_1_neo_output": "media_player.output_living",
        "guest_tv_1_neo_input": "media_player.input_atv_1",
        "guest_tv_1_neo_cctv": "media_player.input_cctv",
        "guest_tv_2_atv": "",
        "guest_tv_3_name": "Kitchen",
        "guest_tv_3_atv": "media_player.kitchen_atv",
    }
    mapped = parse_guest_tv_mappings(options)
    assert len(mapped) == 2
    assert mapped[0]["slot"] == 1
    assert mapped[0]["name"] == "Living"
    assert mapped[0]["neo_output"] == "media_player.output_living"
    assert mapped[0]["neo_cctv"] == "media_player.input_cctv"
    assert tv_cameras_available(mapped[0]) is True
    assert mapped[1]["slot"] == 3
    assert mapped[1]["neo_input"] is None
    assert mapped[1]["neo_cctv"] is None
    assert tv_cameras_available(mapped[1]) is False
    assert mapping_for_atv(mapped, "media_player.kitchen_atv")["slot"] == 3
    assert mapping_for_atv(mapped, "media_player.other") is None


def test_async_ensure_neo_route_uses_pulse_eight_when_available():
    calls: list[tuple[Any, ...]] = []

    class Hass:
        class services:
            @staticmethod
            def has_service(domain, service):
                return domain == "pulse_eight" and service == "set_route"

            @staticmethod
            async def async_call(domain, service, data, blocking=False):
                calls.append((domain, service, data, blocking))

    mapping = {
        "neo_output": "media_player.output_living",
        "neo_input": "media_player.input_atv_1",
    }
    asyncio.run(async_ensure_neo_route(Hass(), mapping))
    assert calls == [
        (
            "pulse_eight",
            "set_route",
            {
                "output": "media_player.output_living",
                "input": "media_player.input_atv_1",
            },
            True,
        )
    ]


def test_async_ensure_neo_route_falls_back_to_select_source():
    calls: list[tuple[Any, ...]] = []

    class Hass:
        def __init__(self):
            self.states = SimpleNamespace(
                get=lambda entity_id: SimpleNamespace(
                    attributes={"friendly_name": "Apple TV 1"}
                )
            )

        class services:
            @staticmethod
            def has_service(domain, service):
                return False

            @staticmethod
            async def async_call(domain, service, data, blocking=False):
                calls.append((domain, service, data, blocking))

    hass = Hass()
    asyncio.run(
        async_ensure_neo_route(
            hass,
            {
                "neo_output": "media_player.output_living",
                "neo_input": "media_player.input_atv_1",
            },
        )
    )
    assert calls == [
        (
            "media_player",
            "select_source",
            {
                "entity_id": "media_player.output_living",
                "source": "Apple TV 1",
            },
            True,
        )
    ]


def test_async_ensure_neo_route_cameras_uses_cctv_input():
    calls: list[tuple[Any, ...]] = []

    class Hass:
        class services:
            @staticmethod
            def has_service(domain, service):
                return domain == "pulse_eight" and service == "set_route"

            @staticmethod
            async def async_call(domain, service, data, blocking=False):
                calls.append((domain, service, data, blocking))

    mapping = {
        "neo_output": "media_player.output_living",
        "neo_input": "media_player.input_atv_1",
        "neo_cctv": "media_player.input_cctv",
    }
    asyncio.run(async_ensure_neo_route(Hass(), mapping, TV_SOURCE_CAMERAS))
    assert calls == [
        (
            "pulse_eight",
            "set_route",
            {
                "output": "media_player.output_living",
                "input": "media_player.input_cctv",
            },
            True,
        )
    ]


def test_current_guest_tv_source_reads_matrix_output():
    class Hass:
        def __init__(self, source):
            self.states = SimpleNamespace(
                get=lambda entity_id: SimpleNamespace(
                    attributes={
                        "source": source,
                        "friendly_name": (
                            "CCTV"
                            if entity_id == "media_player.input_cctv"
                            else "Apple TV 1"
                        ),
                    }
                )
            )

    mapping = {
        "neo_output": "media_player.output_living",
        "neo_input": "media_player.input_atv_1",
        "neo_cctv": "media_player.input_cctv",
    }
    assert current_guest_tv_source(Hass("CCTV"), mapping) == "cameras"
    assert current_guest_tv_source(Hass("Apple TV 1"), mapping) == "apple_tv"


def test_current_guest_tv_source_matches_pulse_eight_port_label():
    """Neo reports '2: CCTV' while the input player is named 'Input 2: CCTV CEC'."""

    class Hass:
        def __init__(self):
            self.states = SimpleNamespace(get=self._get)

        def _get(self, entity_id):
            if entity_id == "media_player.output_living":
                return SimpleNamespace(attributes={"source": "2: CCTV"})
            if entity_id == "media_player.input_cctv":
                return SimpleNamespace(
                    attributes={"friendly_name": "Input 2: CCTV CEC"}
                )
            return SimpleNamespace(
                attributes={"friendly_name": "Input 1: APPLE TV 1 CEC"}
            )

    mapping = {
        "neo_output": "media_player.output_living",
        "neo_input": "media_player.input_atv_1",
        "neo_cctv": "media_player.input_cctv",
    }
    assert current_guest_tv_source(Hass(), mapping) == "cameras"


def test_async_ensure_neo_route_noop_without_ports():
    class Hass:
        class services:
            @staticmethod
            def has_service(*_a, **_k):
                raise AssertionError("should not run")

    asyncio.run(async_ensure_neo_route(Hass(), {"neo_output": None, "neo_input": None}))
    asyncio.run(async_ensure_neo_route(Hass(), None))
