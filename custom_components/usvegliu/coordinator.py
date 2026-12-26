"""Orchestrates the calendar, UniFi and Home Assistant accounts."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ConfigEntryAuthFailed, Unauthorized
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    ACCESS_PER_STAY,
    ACCESS_SHARED,
    CONF_ACCESS_MODE,
    CONF_API_KEY,
    CONF_BASE_PATH,
    CONF_CALENDAR,
    CONF_ALLOW_REMOTE,
    CONF_CLIMATE_ENTITIES,
    CONF_COVER_ENTITIES,
    CONF_DEVICE_LIMIT,
    CONF_DOWNLOAD_MBPS,
    CONF_CAMBIUM_CLIENT_ID,
    CONF_CAMBIUM_CLIENT_SECRET,
    CONF_CAMBIUM_EXT_BASE_URL,
    CONF_CAMBIUM_EXT_SECRET,
    CONF_CAMBIUM_PORTAL,
    CONF_CAMBIUM_VOUCHER_PLAN,
    CONF_ENABLE_ACCESS,
    CONF_ENABLE_NUKI,
    CONF_ENABLE_VOUCHERS,
    CONF_MANUAL_WIFI_CODE,
    CONF_PORTAL_DEVICE_LIMIT,
    CONF_VOUCHER_PROVIDER,
    CONF_WIFI_TOS_URL,
    CONF_WIFI_TOS_VERSION,
    CONF_NUKI_SMARTLOCK_ID,
    CONF_NUKI_TOKEN,
    CONF_EXTRA_DAYS,
    CONF_GUEST_BASE_URL,
    CONF_CONCIERGE_EMAIL,
    CONF_GUEST_MAIL_DAYS,
    CONF_GUEST_MAIL_SERVICE,
    CONF_GUEST_MAIL_TARGET,
    DEFAULT_GUEST_MAIL_TARGET,
    CONF_WIFI_SSID,
    DEFAULT_WIFI_SSID,
    CONF_ALARM_CODE,
    CONF_BUREAU_PASSWORD,
    CONF_HOUSE_MODE_ENTITY,
    CONF_OUTDOOR_TEMPERATURE,
    CONF_POOL_PH,
    CONF_POOL_TEMPERATURE,
    CONF_HOST,
    CONF_JOURNAL_PATH,
    CONF_LEAD_DAYS,
    CONF_LIGHT_ENTITIES,
    CONF_TENANT_DEVICES,
    CONF_TENANT_ENTITIES,
    CONF_LOOKAHEAD_DAYS,
    CONF_MAX_STAY_DAYS,
    CONF_NOTIFY_SERVICE,
    CONF_PORT,
    CONF_PRINT_EVENT,
    CONF_SITE_ID,
    CONF_SITE_NAME,
    CONF_TITLE_BLOCKLIST,
    CONF_UPLOAD_MBPS,
    CONF_VERIFY_SSL,
    DEFAULT_ACCESS_MODE,
    DEFAULT_DEVICE_LIMIT,
    DEFAULT_DOWNLOAD_MBPS,
    DEFAULT_EXTRA_DAYS,
    DEFAULT_GUEST_MAIL_DAYS,
    DEFAULT_JOURNAL_PATH,
    DEFAULT_LEAD_DAYS,
    DEFAULT_LOOKAHEAD_DAYS,
    DEFAULT_MAX_STAY_DAYS,
    DEFAULT_TITLE_BLOCKLIST,
    DEFAULT_UPLOAD_MBPS,
    DEFAULT_PORTAL_DEVICE_LIMIT,
    DEFAULT_VOUCHER_PROVIDER,
    DEFAULT_WIFI_TOS_VERSION,
    DASHBOARD_URL,
    DOMAIN,
    VOUCHER_PROVIDER_CAMBIUM,
    VOUCHER_PROVIDER_CAMBIUM_PORTAL,
    VOUCHER_PROVIDER_MANUAL,
    VOUCHER_PROVIDER_UNIFI,
    OWNER_DASHBOARD_URL,
    EVENT_DEMO,
    EVENT_JOURNAL,
    EVENT_PRINT,
    STORAGE_VERSION,
    UPDATE_INTERVAL,
)
from .access import user_can_manage_stays
from .dashboard import async_ensure_dashboard, async_ensure_owner_dashboard
from .engine import async_synchronize
from .nuki import NukiClient
from .guest_session import (
    HOUSE_KEY,
    PREVIEW_KEY,
    TOKEN_MIN_LENGTH,
    build_preview_record,
    find_record_by_token,
    generate_guest_token,
    guest_path,
    concierge_forward_prefix,
    guest_welcome_message,
    house_path,
    issued_account_view,
    open_issued_records,
    public_guest_url,
    select_active_stay,
    stay_is_open,
    welcome_mail_due,
    welcome_mail_targets,
)
from .journal import Journal, JournalPathError, resolve_journal_path
from .planning import (
    build_plan,
    normalize_event,
    parse_blocklist,
    select_current,
    stored_keys_in_window,
)
from .cambium import CambiumAuthError, CambiumClient, CambiumError
from .cambium_portal import (
    CambiumExtPortalClient,
    CambiumPortalAuthError,
    CambiumPortalError,
    LocalWifiCodeDirectory,
    clear_portal_sessions,
    portal_sessions,
)
from .portal_journal import PortalJournal, portal_journal_path
from .redact import SecretLogFilter, redact
from .unifi import UnifiAuthError, UnifiClient, UnifiError

_LOGGER = logging.getLogger(__name__)


def store_key(entry_id: str) -> str:
    """Storage key for one config entry. The file is private."""
    return f"{DOMAIN}.{entry_id}"


class _AccountBridge:
    """Adapter from the engine to the Home Assistant auth manager."""

    def __init__(self, runtime: UsvegliuRuntime) -> None:
        self._runtime = runtime

    async def async_ensure_user(self, **kwargs: Any) -> dict[str, str | None]:
        from .access import async_ensure_user

        return await async_ensure_user(self._runtime.hass, **kwargs)

    async def async_revoke_user(self, user_id: str) -> None:
        from .access import async_revoke_user

        await async_revoke_user(self._runtime.hass, user_id)


class UsvegliuRuntime:
    """Runtime state for one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: UnifiClient | None,
        journal: Journal,
        store: Store,
        log_filter: SecretLogFilter,
    ) -> None:
        """Bind the long-lived objects. The API key stays inside ``client``."""
        self.hass = hass
        self.entry = entry
        self.client = client
        self.journal = journal
        self.portal_journal = PortalJournal(
            portal_journal_path(
                Path(hass.config.config_dir),
                str(entry.options.get(CONF_JOURNAL_PATH) or DEFAULT_JOURNAL_PATH),
            )
        )
        self.store = store
        self.log_filter = log_filter
        self._stays: dict[str, dict[str, Any]] = {}
        self._history: list[dict[str, Any]] = []
        self._shared: dict[str, Any] | None = None
        self._force_voucher: set[str] = set()
        self._force_access: set[str] = set()
        self._force_nuki: set[str] = set()
        self._force_revoke_voucher: set[str] = set()
        self._force_revoke_access: set[str] = set()
        self._force_revoke_nuki: set[str] = set()
        self._resend: set[str] = set()
        self._mail_force_keys: set[str] = set()
        self._print: set[str] = set()
        self._overrides: dict[str, dict[str, Any]] = {}
        self._preview: dict[str, Any] | None = None
        self._lock = asyncio.Lock()
        self.coordinator: DataUpdateCoordinator[dict[str, Any]] | None = None
        self._accounts = _AccountBridge(self)
        self._dashboard_signature: str | None = None
        self._last_dashboard: dict[str, Any] = {}
        self._weather: dict[str, Any] | None = None
        self._weather_at = None
        self._weather_key: str | None = None
        self._demo_on = False
        self._demo: dict[str, Any] | None = None
        self._house_token: str = ""
        self._bureau_secret: str = ""
        self.wifi_draft_entity: Any | None = None

    def tenant_entity_ids(self) -> list[str]:
        """Entities selected for tenants, including the previous three lists."""
        options = self.entry.options
        selected = list(options.get(CONF_TENANT_ENTITIES) or [])
        if selected:
            return selected
        legacy: list[str] = []
        for key in (CONF_CLIMATE_ENTITIES, CONF_COVER_ENTITIES, CONF_LIGHT_ENTITIES):
            legacy.extend(options.get(key) or [])
        return legacy

    def tenant_device_ids(self) -> list[str]:
        """Devices whose entities the tenant may use."""
        return list(self.entry.options.get(CONF_TENANT_DEVICES) or [])

    def house_mode_entity_id(self) -> str | None:
        """Owner switch for house-wide heat vs cool. Not a tenant entity."""
        value = str(self.entry.options.get(CONF_HOUSE_MODE_ENTITY) or "").strip()
        return value or None

    def telemetry_entity_ids(self) -> dict[str, str]:
        """Read-only outdoor/pool sensors shown on the guest app."""
        mapping = {
            "outdoor": CONF_OUTDOOR_TEMPERATURE,
            "pool_temp": CONF_POOL_TEMPERATURE,
            "pool_ph": CONF_POOL_PH,
        }
        found: dict[str, str] = {}
        for kind, key in mapping.items():
            entity_id = str(self.entry.options.get(key) or "").strip()
            if entity_id:
                found[kind] = entity_id
        return found

    def guest_tv_mappings(self) -> list[dict[str, Any]]:
        """Fixed Maison TVs: Apple TV, Pulse-Eight route, optional CCTV input."""
        from .guest_tv import parse_guest_tv_mappings

        return parse_guest_tv_mappings(self.entry.options)

    def guest_sound_mappings(self) -> list[dict[str, Any]]:
        """Named Maison sound zones (WiiM / Sonos / media_player)."""
        from .guest_sound import parse_guest_sound_mappings

        return parse_guest_sound_mappings(self.entry.options)

    def guest_watch_ids(self, record: dict[str, Any]) -> set[str]:
        """Entities whose changes should refresh the guest stream."""
        watched = set(self.allowed_entity_ids(record))
        mode_entity = self.house_mode_entity_id()
        if mode_entity:
            watched.add(mode_entity)
        watched.update(self.telemetry_entity_ids().values())
        for mapping in self.guest_tv_mappings():
            watched.add(str(mapping["atv_entity_id"]))
            if mapping.get("neo_output"):
                watched.add(str(mapping["neo_output"]))
            if mapping.get("neo_input"):
                watched.add(str(mapping["neo_input"]))
            if mapping.get("neo_cctv"):
                watched.add(str(mapping["neo_cctv"]))
        for mapping in self.guest_sound_mappings():
            watched.add(str(mapping["player_entity_id"]))
        return watched

    def alarm_code(self) -> str | None:
        code = str(self.entry.options.get(CONF_ALARM_CODE) or "").strip()
        return code or None

    def guest_brand(self) -> dict[str, str]:
        """Resolved Maison brand (U Svegliu or 49 Ledbury)."""
        from .branding import brand_from_options

        return brand_from_options(self.entry.options)

    def wifi_ssid(self) -> str:
        """Hotspot name shown to the guest. Theme supplies the default SSID."""
        configured = str(
            self.entry.options.get(CONF_WIFI_SSID)
            or self.entry.data.get(CONF_WIFI_SSID)
            or ""
        ).strip()
        if configured:
            return configured
        return self.guest_brand().get("wifi_ssid_default") or DEFAULT_WIFI_SSID

    def nuki_client(self) -> NukiClient | None:
        """Nuki Web API client when a token is stored. None otherwise."""
        token = str(self.entry.options.get(CONF_NUKI_TOKEN) or "").strip()
        if not token:
            return None
        raw_id = str(self.entry.options.get(CONF_NUKI_SMARTLOCK_ID) or "").strip()
        smartlock_id = None
        if raw_id:
            try:
                smartlock_id = int(raw_id)
            except ValueError:
                smartlock_id = None
        return NukiClient(self.session, token, smartlock_id=smartlock_id)

    def voucher_provider(self) -> str:
        """Which Wi-Fi voucher backend is selected."""
        raw = str(
            self.entry.options.get(CONF_VOUCHER_PROVIDER) or DEFAULT_VOUCHER_PROVIDER
        ).strip()
        if raw == VOUCHER_PROVIDER_MANUAL:
            return VOUCHER_PROVIDER_MANUAL
        if raw == VOUCHER_PROVIDER_CAMBIUM_PORTAL:
            return VOUCHER_PROVIDER_CAMBIUM_PORTAL
        if raw == VOUCHER_PROVIDER_CAMBIUM:
            return VOUCHER_PROVIDER_CAMBIUM
        # Cambium-only installs have no UniFi key: force EasyPass API path.
        if self.client is None:
            if str(self.entry.options.get(CONF_CAMBIUM_EXT_BASE_URL) or "").strip():
                return VOUCHER_PROVIDER_CAMBIUM_PORTAL
            return VOUCHER_PROVIDER_CAMBIUM
        return VOUCHER_PROVIDER_UNIFI

    def manual_wifi_code(self) -> str | None:
        """Shared guest Wi-Fi code when vouchers are entered by hand."""
        code = str(self.entry.options.get(CONF_MANUAL_WIFI_CODE) or "").strip()
        return code or None

    def stay_wifi_code(self, record: dict[str, Any] | None) -> str | None:
        """Per-stay voucher, else shared manual EasyPass code."""
        if record is None:
            return self.manual_wifi_code()
        if record.get("voucher_revoked"):
            return None
        code = str(record.get("voucher_code") or "").strip()
        if code:
            return code
        return self.manual_wifi_code()

    def wifi_tos_version(self) -> str:
        return (
            str(self.entry.options.get(CONF_WIFI_TOS_VERSION) or "").strip()
            or DEFAULT_WIFI_TOS_VERSION
        )

    def wifi_tos_url(self) -> str:
        return str(self.entry.options.get(CONF_WIFI_TOS_URL) or "").strip()

    def portal_device_limit(self) -> int:
        try:
            return max(
                1,
                int(
                    self.entry.options.get(
                        CONF_PORTAL_DEVICE_LIMIT, DEFAULT_PORTAL_DEVICE_LIMIT
                    )
                ),
            )
        except (TypeError, ValueError):
            return DEFAULT_PORTAL_DEVICE_LIMIT

    def cambium_client(self) -> CambiumClient | None:
        """EasyPass voucher API client when cnMaestro X credentials are complete."""
        options = self.entry.options
        client_id = str(options.get(CONF_CAMBIUM_CLIENT_ID) or "").strip()
        client_secret = str(options.get(CONF_CAMBIUM_CLIENT_SECRET) or "").strip()
        portal = str(options.get(CONF_CAMBIUM_PORTAL) or "").strip()
        plan = str(options.get(CONF_CAMBIUM_VOUCHER_PLAN) or "").strip()
        if not (client_id and client_secret and portal and plan):
            return None
        return CambiumClient(
            self.session,
            client_id=client_id,
            client_secret=client_secret,
            portal_name=portal,
            voucher_plan=plan,
        )

    def cambium_ext_portal_client(self) -> CambiumExtPortalClient | None:
        """Third-Party Integration Login/Logout client (Essentials)."""
        options = self.entry.options
        base = str(options.get(CONF_CAMBIUM_EXT_BASE_URL) or "").strip()
        secret = str(options.get(CONF_CAMBIUM_EXT_SECRET) or "").strip()
        if not (base and secret):
            return None
        client = CambiumExtPortalClient(
            self.session, base_url=base, secret_key=secret
        )
        return client if client.configured else None

    def voucher_client(self) -> UnifiClient | CambiumClient | LocalWifiCodeDirectory | None:
        """Directory used by the stay engine for hotspot codes."""
        provider = self.voucher_provider()
        if provider == VOUCHER_PROVIDER_MANUAL:
            return None
        if provider == VOUCHER_PROVIDER_CAMBIUM_PORTAL:
            return LocalWifiCodeDirectory.from_stays(self._stays)
        if provider == VOUCHER_PROVIDER_CAMBIUM:
            return self.cambium_client()
        return self.client

    def nuki_pin_option(self) -> bool:
        """True when the owner asked for per-stay Keypad PINs.

        Independent of using the Nuki ``lock`` entity in Maison to open
        or close the door.
        """
        return bool(self.entry.options.get(CONF_ENABLE_NUKI, False))

    def nuki_enabled(self) -> bool:
        """True when keypad PINs should be created for new stays."""
        return self.nuki_pin_option() and self.nuki_client() is not None

    def demo_mode(self) -> bool:
        """True while the guest app shows the synthetic villa."""
        return self._demo_on

    def demo_villa(self) -> dict[str, Any] | None:
        """In-memory demo catalog, or None when the switch is off."""
        if not self._demo_on:
            return None
        if self._demo is None:
            from .demo import build_demo_villa

            self._demo = build_demo_villa()
        return self._demo

    async def async_set_demo_mode(self, enabled: bool) -> None:
        """Turn the guest demo villa on or off and persist the switch."""
        from .demo import build_demo_villa

        self._demo_on = bool(enabled)
        if self._demo_on and self._demo is None:
            self._demo = build_demo_villa()
        await self._persist(self._stays, self._shared)
        self.hass.bus.async_fire(EVENT_DEMO)
        if self.coordinator is not None and self.coordinator.data is not None:
            self.coordinator.async_set_updated_data(self.coordinator.data)

    def weather(self) -> dict[str, Any] | None:
        """Last forecast for the house place, or None until the first fetch."""
        return self._weather

    async def async_ensure_weather(self) -> dict[str, Any] | None:
        """Refresh weather when the cache is empty, stale, or the place changed."""
        from homeassistant.helpers.aiohttp_client import async_get_clientsession

        from .weather import async_fetch_weather, weather_is_fresh

        brand = self.guest_brand()
        place = str(brand.get("weather_place") or "lumio")
        locale = str(brand.get("locale") or "fr")
        cache_key = f"{place}:{locale}"
        now = dt_util.utcnow()
        if (
            self._weather_key == cache_key
            and weather_is_fresh(self._weather_at, now)
            and self._weather
        ):
            return self._weather
        session = async_get_clientsession(self.hass)
        fetched = await async_fetch_weather(session, place=place, locale=locale)
        if fetched:
            self._weather = fetched
            self._weather_at = now
            self._weather_key = cache_key
        return self._weather

    async def async_load(self) -> None:
        """Load the private stay store."""
        raw = await self.store.async_load()
        if isinstance(raw, dict):
            stays = raw.get("stays")
            if isinstance(stays, dict):
                self._stays = stays
            shared = raw.get("shared_user")
            if isinstance(shared, dict):
                self._shared = _scrub_secrets(shared)
            overrides = raw.get("overrides")
            if isinstance(overrides, dict):
                self._overrides = overrides
            preview = raw.get("guest_preview")
            if isinstance(preview, dict):
                self._preview = _scrub_secrets(preview)
            self._demo_on = bool(raw.get("demo_mode"))
            if self._demo_on:
                from .demo import build_demo_villa

                self._demo = build_demo_villa()
            history = raw.get("stay_history")
            if isinstance(history, list):
                self._history = [
                    item for item in history if isinstance(item, dict)
                ][-40:]
            house = str(raw.get("house_token") or "").strip()
            if len(house) >= TOKEN_MIN_LENGTH:
                self._house_token = house
            secret = str(raw.get("bureau_secret") or "").strip()
            if len(secret) >= 16:
                self._bureau_secret = secret
            self._stays = {
                key: _scrub_secrets(value) for key, value in self._stays.items()
            }
        self._refresh_log_filter()
        if not self._house_token:
            await self.async_ensure_house_token()
        if not self._bureau_secret:
            await self.async_ensure_bureau_secret()

    async def _persist(
        self,
        stays: dict[str, dict[str, Any]],
        shared: dict[str, Any] | None,
    ) -> None:
        self._stays = {key: _scrub_secrets(value) for key, value in stays.items()}
        self._shared = _scrub_secrets(shared) if isinstance(shared, dict) else shared
        await self.store.async_save(
            {
                "stays": self._stays,
                "shared_user": self._shared,
                "overrides": self._overrides,
                "guest_preview": self._preview,
                "stay_history": self._history,
                "demo_mode": self._demo_on,
                "house_token": self._house_token,
                "bureau_secret": self._bureau_secret,
            }
        )
        self._refresh_log_filter()

    def _refresh_log_filter(self) -> None:
        secrets = [str(self.entry.data.get(CONF_API_KEY) or "")]
        secrets.append(str(self.entry.options.get(CONF_CAMBIUM_CLIENT_SECRET) or ""))
        secrets.append(str(self.entry.options.get(CONF_CAMBIUM_EXT_SECRET) or ""))
        for record in self._stays.values():
            secrets.append(str(record.get("voucher_code") or ""))
            secrets.append(str(record.get("nuki_code") or ""))
            secrets.append(str(record.get("guest_token") or ""))
            secrets.append(str(record.get("password") or ""))
            secrets.append(str(record.get("guest_email") or ""))
        if self._shared:
            secrets.append(str(self._shared.get("password") or ""))
        if self._preview:
            secrets.append(str(self._preview.get("guest_token") or ""))
        if self._house_token:
            secrets.append(self._house_token)
        secrets.append(str(self.entry.options.get(CONF_ALARM_CODE) or ""))
        secrets.append(str(self.entry.options.get(CONF_NUKI_TOKEN) or ""))
        secrets.append(str(self.entry.options.get(CONF_CAMBIUM_CLIENT_SECRET) or ""))
        secrets.append(str(self.entry.options.get(CONF_MANUAL_WIFI_CODE) or ""))
        secrets.append(str(self.entry.options.get(CONF_BUREAU_PASSWORD) or ""))
        if self._bureau_secret:
            secrets.append(self._bureau_secret)
        self.log_filter.update(secrets, owner=self.entry.entry_id)

    def _option_int(self, key: str, default: int) -> int:
        try:
            return int(self.entry.options.get(key, default))
        except (TypeError, ValueError):
            return default

    async def async_sync(self) -> dict[str, Any]:
        """Run one cycle. Notifications are sent after the lock is released."""
        async with self._lock:
            snapshot, result = await self._sync_locked()
        await self.async_ensure_weather()
        await self._emit(result)
        if self.coordinator is not None:
            self.coordinator.async_set_updated_data(snapshot)
        return snapshot

    async def _sync_locked(self) -> tuple[dict[str, Any], Any]:
        options = self.entry.options
        now = dt_util.now()
        lookahead = self._option_int(CONF_LOOKAHEAD_DAYS, DEFAULT_LOOKAHEAD_DAYS)
        window_start = now - timedelta(days=2)
        window_end = now + timedelta(days=lookahead)
        calendar_events = await _async_calendar_events(
            self.hass,
            options.get(CONF_CALENDAR),
            window_start,
            window_end,
        )
        blocklist = parse_blocklist(
            options.get(CONF_TITLE_BLOCKLIST, DEFAULT_TITLE_BLOCKLIST)
        )
        max_stay = self._option_int(CONF_MAX_STAY_DAYS, DEFAULT_MAX_STAY_DAYS)
        parsed = []
        for event in calendar_events:
            status = getattr(event, "status", None)
            status_text = getattr(status, "value", status)
            stay = normalize_event(
                summary=getattr(event, "summary", "") or "",
                start=event.start,
                end=event.end,
                uid=getattr(event, "uid", None),
                recurrence_id=getattr(event, "recurrence_id", None),
                status=str(status_text) if status_text is not None else None,
                description=_event_text(event, "description"),
                location=_event_text(event, "location"),
                blocklist=blocklist,
                max_stay_days=max_stay,
                tz=now.tzinfo,
            )
            if stay is not None:
                parsed.append(stay)
        known = stored_keys_in_window(self._stays, window_start, window_end)
        plan = build_plan(
            parsed,
            now=now,
            lead_days=self._option_int(CONF_LEAD_DAYS, DEFAULT_LEAD_DAYS),
            extra_days=self._option_int(CONF_EXTRA_DAYS, DEFAULT_EXTRA_DAYS),
            device_limit=self._option_int(CONF_DEVICE_LIMIT, DEFAULT_DEVICE_LIMIT),
            download_mbps=self._option_int(CONF_DOWNLOAD_MBPS, DEFAULT_DOWNLOAD_MBPS),
            upload_mbps=self._option_int(CONF_UPLOAD_MBPS, DEFAULT_UPLOAD_MBPS),
            access_mode=options.get(CONF_ACCESS_MODE, DEFAULT_ACCESS_MODE),
            known_keys=known,
        )
        enable_vouchers = bool(options.get(CONF_ENABLE_VOUCHERS, True))
        provider = self.voucher_provider()
        if provider == VOUCHER_PROVIDER_MANUAL:
            enable_vouchers = False
        enable_access = bool(options.get(CONF_ENABLE_ACCESS, True))
        voucher_dir = self.voucher_client() if enable_vouchers else None
        if enable_vouchers and voucher_dir is None:
            if provider == VOUCHER_PROVIDER_CAMBIUM_PORTAL:
                raise UpdateFailed("cambium_portal_incomplete")
            raise UpdateFailed("cambium_incomplete")
        keypad = self.nuki_client()
        enable_nuki = self.nuki_enabled()
        resend_keys = set(self._resend)
        previous_stays = {key: dict(value) for key, value in self._stays.items()}
        try:
            result = await async_synchronize(
                plan,
                self._stays,
                self._shared,
                now=now,
                vouchers=voucher_dir,
                accounts=self._accounts if enable_access else None,
                keypad=keypad,
                enable_vouchers=enable_vouchers,
                enable_access=enable_access,
                enable_nuki=enable_nuki,
                force_rotate_keys=set(self._force_access),
                force_voucher_keys=set(self._force_voucher),
                force_nuki_keys=set(self._force_nuki),
                force_revoke_access_keys=set(self._force_revoke_access),
                force_revoke_voucher_keys=set(self._force_revoke_voucher),
                force_revoke_nuki_keys=set(self._force_revoke_nuki),
                print_keys=set(self._print),
                resend_keys=set(self._resend),
                emit_print_on_create=bool(options.get(CONF_PRINT_EVENT, False)),
                on_progress=self._persist,
                allow_remote=bool(options.get(CONF_ALLOW_REMOTE, False)),
                entity_ids=self.tenant_entity_ids(),
                device_ids=self.tenant_device_ids(),
                overrides=self._overrides,
            )
        except (UnifiAuthError, CambiumAuthError, CambiumPortalAuthError) as err:
            raise ConfigEntryAuthFailed from err
        except (UnifiError, CambiumError, CambiumPortalError) as err:
            raise UpdateFailed(str(err)) from err
        finally:
            self._force_access.clear()
            self._force_voucher.clear()
            self._force_nuki.clear()
            self._force_revoke_access.clear()
            self._force_revoke_voucher.clear()
            self._force_revoke_nuki.clear()
            self._print.clear()
            self._resend.clear()

        self._stays = result.stays
        self._shared = result.shared_user
        if provider == VOUCHER_PROVIDER_CAMBIUM_PORTAL:
            await self._async_portal_logout_closed(previous_stays, self._stays)
            try:
                await self.portal_journal.async_purge(now=now)
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Portal journal purge skipped", exc_info=True)
        self._archive_closed(previous_stays)
        self._apply_guest_emails(parsed)
        self._mail_force_keys = resend_keys
        await self._persist(self._stays, self._shared)
        for row in result.journal:
            await self.journal.async_append(row)
        await self._async_dashboard()
        snapshot = _snapshot(self._stays, self._shared, now, self)
        return snapshot, result

    async def _emit(self, result: object) -> None:
        """Fire events and notifications outside the sync lock."""
        for event in result.events:  # type: ignore[attr-defined]
            self.hass.bus.async_fire(EVENT_JOURNAL, event)
            if event.get("action") in {
                "voucher_supprime",
                "acces_supprime",
                "acces_desactive",
            }:
                await self._async_dismiss(str(event.get("reservation_id") or ""))
        for event in result.print_events:  # type: ignore[attr-defined]
            self.hass.bus.async_fire(EVENT_PRINT, event)
        for note in result.notifications:  # type: ignore[attr-defined]
            await self._async_notify(note)
        await self._async_send_due_welcome_mail(
            dt_util.now(),
            force_keys=set(getattr(self, "_mail_force_keys", ())),
        )
        self._mail_force_keys = set()

    async def _async_notify(self, note: dict[str, str]) -> None:
        lines = [
            f"Locataire : {note.get('guest') or '—'}",
            f"Séjour : {note.get('check_in') or '—'} → {note.get('check_out') or '—'}",
        ]
        if note.get("code"):
            lines.append(f"Code Wi-Fi : {note['code']}")
        if note.get("nuki_code"):
            lines.append(f"Code porte : {note['nuki_code']}")
        if note.get("username"):
            lines.append(f"Utilisateur Home Assistant : {note['username']}")
        if note.get("password"):
            lines.append(f"Mot de passe : {note['password']}")
            lines.append("Le mot de passe est aussi visible sur la Console.")
        elif note.get("username"):
            lines.append(
                "Mot de passe : ouvrez la Console, ou touchez "
                "Nouveau mot de passe si rien n'est affiché."
            )
        lines.append(f"Tableau de bord : /{DASHBOARD_URL}")
        stay = self._stays.get(note.get("reservation_id") or "")
        token = (stay or {}).get("guest_token") or note.get("guest_token")
        if token:
            link = self.guest_link({"guest_token": token, "key": note.get("reservation_id")})
            lines.append(f"Lien maison : {link['url']}")
        message = "\n".join(lines)
        notification_id = f"{DOMAIN}_{note.get('reservation_id') or 'sejour'}"
        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": f"Usvegliu — {note.get('guest') or 'Séjour'}",
                "message": message,
                "notification_id": notification_id,
            },
            blocking=True,
        )
        target = self.entry.options.get(CONF_NOTIFY_SERVICE) or ""
        if target:
            await self.hass.services.async_call(
                "notify",
                _notify_service_name(str(target)),
                {"title": f"Usvegliu — {note.get('guest') or 'Séjour'}", "message": message},
                blocking=False,
            )

    async def _async_dismiss(self, key: str) -> None:
        if not self.hass.services.has_service("persistent_notification", "dismiss"):
            return
        await self.hass.services.async_call(
            "persistent_notification",
            "dismiss",
            {"notification_id": f"{DOMAIN}_{key}"},
            blocking=False,
        )

    def _entity_id_for(
        self, unique_suffix: str, fallback: str, *, domain: str = "sensor"
    ) -> str:
        """Resolve an entity id from the registry, with a stable fallback."""
        unique = f"{self.entry.entry_id}_{unique_suffix}"
        try:
            from homeassistant.helpers import entity_registry as er

            entity_id = er.async_get(self.hass).async_get_entity_id(
                domain, DOMAIN, unique
            )
            if entity_id:
                return str(entity_id)
        except Exception:  # noqa: BLE001 — tests and early setup
            pass
        return fallback

    def _sejours_entity_id(self) -> str:
        """Entity id of the owner roster sensor, if the registry knows it."""
        return self._entity_id_for("sejours", "sensor.usvegliu_sejours")

    def _reglages_entity_id(self) -> str:
        """Entity id of the owner settings sensor."""
        return self._entity_id_for("reglages", "sensor.usvegliu_reglages")

    def _voucher_entity_id(self) -> str:
        """Entity id of the current Wi-Fi code sensor."""
        return self._entity_id_for("voucher_code", "sensor.usvegliu_code_voucher")

    def _wifi_draft_entity_id(self) -> str:
        """Entity id of the EasyPass draft text field, or '' if missing."""
        if self.voucher_provider() != VOUCHER_PROVIDER_MANUAL:
            return ""
        entity = self.wifi_draft_entity
        if entity is not None and getattr(entity, "entity_id", None):
            return str(entity.entity_id)
        # Never invent a fake id — that shows Entity not found on the Console.
        return self._entity_id_for("wifi_code_draft", "", domain="text")

    def owner_settings(self) -> dict[str, Any]:
        """Options in force for the Console. No API key, alarm code or password."""
        options = self.entry.options
        data = self.entry.data
        mode = str(options.get(CONF_ACCESS_MODE) or DEFAULT_ACCESS_MODE)
        from .console_i18n import access_mode_label

        locale = str(self.guest_brand().get("locale") or "fr")
        telemetry = self.telemetry_entity_ids()
        journal_path = ""
        path = getattr(self.journal, "path", None)
        if path is not None:
            journal_path = str(path)
        return {
            "calendar": str(options.get(CONF_CALENDAR) or ""),
            "lead_days": self._option_int(CONF_LEAD_DAYS, DEFAULT_LEAD_DAYS),
            "extra_days": self._option_int(CONF_EXTRA_DAYS, DEFAULT_EXTRA_DAYS),
            "lookahead_days": self._option_int(
                CONF_LOOKAHEAD_DAYS, DEFAULT_LOOKAHEAD_DAYS
            ),
            "max_stay_days": self._option_int(CONF_MAX_STAY_DAYS, DEFAULT_MAX_STAY_DAYS),
            "title_blocklist": str(
                options.get(CONF_TITLE_BLOCKLIST) or DEFAULT_TITLE_BLOCKLIST
            ),
            "enable_access": bool(options.get(CONF_ENABLE_ACCESS, True)),
            "enable_vouchers": bool(options.get(CONF_ENABLE_VOUCHERS, True)),
            "voucher_provider": self.voucher_provider(),
            "cambium_configured": self.cambium_client() is not None,
            "manual_wifi_configured": bool(self.manual_wifi_code()),
            "enable_nuki": self.nuki_pin_option(),
            "nuki_configured": self.nuki_client() is not None,
            "access_mode": mode,
            "access_mode_label": access_mode_label(mode, locale),
            "allow_remote": bool(options.get(CONF_ALLOW_REMOTE, False)),
            "tenant_entity_count": len(self.tenant_entity_ids()),
            "tenant_device_count": len(self.tenant_device_ids()),
            "device_limit": self._option_int(CONF_DEVICE_LIMIT, DEFAULT_DEVICE_LIMIT),
            "download_mbps": self._option_int(
                CONF_DOWNLOAD_MBPS, DEFAULT_DOWNLOAD_MBPS
            ),
            "upload_mbps": self._option_int(CONF_UPLOAD_MBPS, DEFAULT_UPLOAD_MBPS),
            "site": str(data.get(CONF_SITE_NAME) or data.get(CONF_SITE_ID) or ""),
            "host": str(data.get(CONF_HOST) or ""),
            "house_mode_entity": self.house_mode_entity_id() or "",
            "outdoor_temperature": telemetry.get("outdoor") or "",
            "pool_temperature": telemetry.get("pool_temp") or "",
            "pool_ph": telemetry.get("pool_ph") or "",
            "alarm_configured": bool(self.alarm_code()),
            "journal_path": journal_path,
            "lien_tablettes": self.house_link().get("url") or self.house_link().get("path") or "",
            "notify_service": str(options.get(CONF_NOTIFY_SERVICE) or ""),
            "guest_mail_service": str(options.get(CONF_GUEST_MAIL_SERVICE) or ""),
            "guest_mail_days": self._option_int(
                CONF_GUEST_MAIL_DAYS, DEFAULT_GUEST_MAIL_DAYS
            ),
            "guest_mail_target": self.guest_mail_target_mode(),
            "concierge_email": self.concierge_email(),
            "print_event": bool(options.get(CONF_PRINT_EVENT, False)),
            "guest_base_url": str(options.get(CONF_GUEST_BASE_URL) or ""),
            "guest_theme": self.guest_brand()["id"],
            "guest_locale": self.guest_brand().get("locale", "fr"),
            "brand_name": self.guest_brand()["name"],
            "brand_team": self.guest_brand()["team"],
            "brand_house": self.guest_brand()["welcome_house"],
            "brand_wifi_default": self.guest_brand().get(
                "wifi_ssid_default", "Usvegliu-Guest"
            ),
            "wifi_ssid": self.wifi_ssid(),
            "demo_mode": self.demo_mode(),
        }

    async def _async_dashboard(self) -> None:
        from homeassistant.helpers import issue_registry as ir

        entities = self._dashboard_entity_ids()
        stay_keys = tuple(sorted(self._stays))
        preview = bool(self._preview and self._preview.get("guest_token"))
        telemetry = self.telemetry_entity_ids()
        signature = repr(
            (
                entities,
                stay_keys,
                preview,
                self.house_mode_entity_id(),
                tuple(sorted(telemetry.items())),
                self._sejours_entity_id(),
                self._reglages_entity_id(),
                self._voucher_entity_id(),
                self._wifi_draft_entity_id(),
                self.voucher_provider(),
                self.guest_brand().get("locale", "fr"),
            )
        )
        if signature == self._dashboard_signature:
            return
        try:
            outcome = await async_ensure_dashboard(self.hass, entities)
        except Exception:  # noqa: BLE001 — dashboard failure must not revoke access
            _LOGGER.warning("Tableau de bord Usvegliu non mis à jour")
            outcome = {"ok": False, "reason": "exception", "url": DASHBOARD_URL}
        owner_rows = _issued_rows(self, self._stays, self._shared, dt_util.now())
        try:
            owner = await async_ensure_owner_dashboard(
                self.hass,
                owner_rows,
                sejours_entity_id=self._sejours_entity_id(),
                reglages_entity_id=self._reglages_entity_id(),
                voucher_entity_id=self._voucher_entity_id(),
                house_mode_entity=self.house_mode_entity_id(),
                outdoor_entity=telemetry.get("outdoor"),
                pool_temp_entity=telemetry.get("pool_temp"),
                pool_ph_entity=telemetry.get("pool_ph"),
                tenant_entities=entities,
                locale=str(self.guest_brand().get("locale") or "fr"),
                voucher_provider=self.voucher_provider(),
                wifi_draft_entity_id=self._wifi_draft_entity_id(),
            )
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Console propriétaire Usvegliu non mise à jour")
            owner = {"ok": False, "reason": "exception", "url": OWNER_DASHBOARD_URL}
        self._last_dashboard = {**outcome, "owner": owner}
        if outcome.get("ok"):
            ir.async_delete_issue(self.hass, DOMAIN, "dashboard_missing")
        else:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                "dashboard_missing",
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="dashboard_missing",
                translation_placeholders={"url_path": DASHBOARD_URL},
            )
        if owner.get("ok"):
            ir.async_delete_issue(self.hass, DOMAIN, "owner_dashboard_missing")
        else:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                "owner_dashboard_missing",
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="owner_dashboard_missing",
                translation_placeholders={"url_path": OWNER_DASHBOARD_URL},
            )
        if outcome.get("ok") and owner.get("ok"):
            self._dashboard_signature = signature

    def _dashboard_entity_ids(self) -> list[str]:
        """Entities to show, plus every entity of a selected device."""
        return self.expand_entity_ids(self.tenant_entity_ids(), self.tenant_device_ids())

    def expand_entity_ids(self, entity_ids: list[str], device_ids: list[str]) -> list[str]:
        """Merge explicit entities with every entity of the chosen devices."""
        from .access import unique_strings

        entities = unique_strings(entity_ids)
        devices = set(device_ids or [])
        if not devices:
            return entities
        try:
            from homeassistant.helpers import entity_registry as er

            registry = er.async_get(self.hass)
        except Exception:  # noqa: BLE001 — registry is optional for the cards
            return entities
        for entry in registry.entities.values():
            if entry.device_id not in devices or entry.disabled_by is not None:
                continue
            if entry.entity_id not in entities:
                entities.append(entry.entity_id)
        return entities

    def allowed_entity_ids(self, record: dict[str, Any]) -> list[str]:
        """Entities this stay (or the preview) may read and control."""
        from .access import resolve_stay_access

        if (
            record.get("house")
            or record.get("preview")
            or record.get("key") in {PREVIEW_KEY, HOUSE_KEY}
        ):
            entities, devices = self.tenant_entity_ids(), self.tenant_device_ids()
        else:
            entities, devices, _remote = resolve_stay_access(
                str(record.get("key") or ""),
                overrides=self._overrides,
                entity_ids=self.tenant_entity_ids(),
                device_ids=self.tenant_device_ids(),
                allow_remote=bool(self.entry.options.get(CONF_ALLOW_REMOTE, False)),
            )
        return self.expand_entity_ids(entities, devices)

    def guest_record(
        self, token: str, *, require_active: bool = True
    ) -> dict[str, Any] | None:
        """Stay or preview bound to the URL token.

        ``require_active`` is False when the HTTP layer needs to tell a
        guest the link exists but opens on the arrival day.
        """
        return find_record_by_token(
            self._stays,
            self._preview,
            token,
            dt_util.now(),
            require_active=require_active,
            extra_days=self._option_int(CONF_EXTRA_DAYS, DEFAULT_EXTRA_DAYS),
        )

    def is_house_token(self, token: str) -> bool:
        """True when ``token`` is the stable in-house tablet secret."""
        cleaned = str(token or "").strip()
        return bool(self._house_token and cleaned and cleaned == self._house_token)

    async def async_ensure_house_token(self, *, rotate: bool = False) -> str:
        """Mint or keep the tablet token. Persists when created/rotated."""
        if self._house_token and not rotate:
            return self._house_token
        self._house_token = generate_guest_token()
        await self._persist(self._stays, self._shared)
        return self._house_token

    def house_token(self) -> str:
        """Current tablet token (empty before first ensure)."""
        return self._house_token

    def bureau_secret(self) -> str:
        """HMAC secret for Bureau session cookies."""
        return self._bureau_secret

    async def async_ensure_bureau_secret(self) -> str:
        """Mint the Bureau cookie secret once and keep it in the private store."""
        if self._bureau_secret:
            return self._bureau_secret
        from .bureau import new_bureau_secret

        self._bureau_secret = new_bureau_secret()
        await self._persist(self._stays, self._shared)
        return self._bureau_secret

    async def async_bureau_refresh(self) -> None:
        """Reload the calendar now, same work as ``relire_calendrier``."""
        async with self._lock:
            self._dashboard_signature = None
            snapshot, result = await self._sync_locked()
        await self._emit(result)
        if self.coordinator is not None:
            self.coordinator.async_set_updated_data(snapshot)

    async def async_bureau_resend(self, key: str) -> None:
        """Resend the owner notice and the welcome mail for one stay."""
        async with self._lock:
            resolved = self._resolve_key(key)
            if resolved not in self._stays:
                from homeassistant.helpers.update_coordinator import UpdateFailed

                raise UpdateFailed("unknown_reservation")
            self._resend.add(resolved)
            snapshot, result = await self._sync_locked()
        await self._emit(result)
        if self.coordinator is not None:
            self.coordinator.async_set_updated_data(snapshot)

    def house_session_record(self) -> dict[str, Any]:
        """Synthetic always-on session for wall tablets.

        Controls use the global entity allow-list. The greeting name follows
        the stay in progress; otherwise the villa brand name is shown.
        """
        now = dt_util.now()
        brand = self.guest_brand()
        current = select_active_stay(self._stays, now)
        guest = str(brand.get("name") or brand.get("welcome_house") or "Maison")
        check_in = ""
        check_out = ""
        voucher = ""
        voucher_id = None
        voucher_revoked = False
        nuki = ""
        nuki_revoked = False
        if current is not None:
            guest = str(current.get("guest") or guest)
            check_in = str(current.get("check_in") or "")
            check_out = str(current.get("check_out") or "")
            voucher_revoked = bool(current.get("voucher_revoked"))
            voucher = "" if voucher_revoked else str(current.get("voucher_code") or "")
            voucher_id = current.get("voucher_id")
            nuki_revoked = bool(current.get("nuki_revoked"))
            nuki = "" if nuki_revoked else str(current.get("nuki_code") or "")
        if not voucher and not voucher_revoked:
            voucher = str(self.manual_wifi_code() or "")
        return {
            "key": HOUSE_KEY,
            "house": True,
            "guest": guest,
            "check_in": check_in,
            "check_out": check_out,
            "guest_token": self._house_token,
            "voucher_code": voucher or None,
            "voucher_id": voucher_id,
            "voucher_revoked": voucher_revoked,
            "nuki_code": nuki or None,
            "nuki_revoked": nuki_revoked,
            "preview": False,
        }

    def session_for_token(
        self, token: str, *, require_active: bool = True
    ) -> dict[str, Any] | None:
        """Guest stay, preview, or always-on house tablet session."""
        if self.is_house_token(token):
            return self.house_session_record()
        return self.guest_record(token, require_active=require_active)

    def house_link(self) -> dict[str, str]:
        """LAN URL for wall tablets — never the public guest vitrine."""
        token = self._house_token
        path = house_path(token) if token else ""
        origin = getattr(self.hass.config, "internal_url", None) or getattr(
            self.hass.config, "external_url", None
        )
        url = f"{str(origin).rstrip('/')}{path}" if origin and path else path
        return {
            "path": path,
            "url": url,
            "lan_only": "1",
            "guest": str(self.house_session_record().get("guest") or ""),
        }

    def guest_link(self, record: dict[str, Any]) -> dict[str, str]:
        """Admin-facing path and public URL for one token."""
        if record.get("house"):
            return self.house_link()
        token = str(record.get("guest_token") or "")
        path = guest_path(token) if token else ""
        configured = str(self.entry.options.get(CONF_GUEST_BASE_URL) or "").strip()
        url = public_guest_url(configured, token) if token else ""
        if token and url.startswith("/"):
            origin = getattr(self.hass.config, "internal_url", None) or getattr(
                self.hass.config, "external_url", None
            )
            if origin:
                url = f"{str(origin).rstrip('/')}{path}"
        return {
            "path": path,
            "url": url,
            "reservation_id": str(record.get("key") or ""),
            "guest": str(record.get("guest") or ""),
            "check_out": str(record.get("check_out") or ""),
        }

    def _archive_closed(self, previous: dict[str, dict[str, Any]]) -> None:
        """Keep a short stay roster after checkout, without secrets."""
        active = set(self._stays)
        self._history = [
            item
            for item in self._history
            if str(item.get("key") or "") not in active
        ]
        now = dt_util.now().isoformat()
        for key, record in previous.items():
            if key in active or key == PREVIEW_KEY or record.get("preview"):
                continue
            entry = {
                "key": key,
                "guest": str(record.get("guest") or ""),
                "check_in": str(record.get("check_in") or ""),
                "check_out": str(record.get("check_out") or ""),
                "closed": now,
            }
            self._history = [
                item for item in self._history if str(item.get("key") or "") != key
            ]
            self._history.append(entry)
        self._history = self._history[-40:]

    def journal_preview(self) -> list[dict[str, str]]:
        """Recent journal rows for the Console. Codes stay in the CSV."""
        try:
            return self.journal.recent_public(30)
        except Exception:  # noqa: BLE001
            return []

    def _apply_guest_emails(self, stays: list[Any]) -> None:
        """Copy calendar emails onto stored stays. Keep the last known address."""
        found = {item.key: item.email for item in stays if getattr(item, "email", "")}
        for key, record in self._stays.items():
            email = found.get(key) or ""
            if not email:
                continue
            previous = str(record.get("guest_email") or "")
            record["guest_email"] = email
            if previous and previous.casefold() != email.casefold():
                record.pop("welcome_mail_sent", None)

    def guest_mail_target_mode(self) -> str:
        mode = str(
            self.entry.options.get(CONF_GUEST_MAIL_TARGET) or DEFAULT_GUEST_MAIL_TARGET
        ).strip()
        return mode or DEFAULT_GUEST_MAIL_TARGET

    def concierge_email(self) -> str:
        return str(self.entry.options.get(CONF_CONCIERGE_EMAIL) or "").strip()

    async def _async_send_due_welcome_mail(
        self, now: Any, *, force_keys: set[str]
    ) -> None:
        service = str(self.entry.options.get(CONF_GUEST_MAIL_SERVICE) or "").strip()
        if not service:
            return
        days = self._option_int(CONF_GUEST_MAIL_DAYS, DEFAULT_GUEST_MAIL_DAYS)
        mode = self.guest_mail_target_mode()
        desk = self.concierge_email()
        # Auto UniFi/Cambium/portal: wait for a stay code. Manual: fallback OK.
        auto_vouchers = (
            self.voucher_provider() != VOUCHER_PROVIDER_MANUAL
            and bool(self.entry.options.get(CONF_ENABLE_VOUCHERS, True))
        )
        sent_any = False
        for key, record in list(self._stays.items()):
            if record.get("preview"):
                continue
            guest_email = str(record.get("guest_email") or "").strip()
            targets = welcome_mail_targets(
                guest_email=guest_email,
                target_mode=mode,
                concierge_email=desk,
            )
            if not targets:
                continue
            forced = key in force_keys
            if not forced and not welcome_mail_due(
                record, now, days=days, has_recipient=True
            ):
                continue
            if auto_vouchers and not record.get("voucher_code") and not record.get(
                "voucher_revoked"
            ):
                continue
            if self.nuki_enabled() and not record.get("nuki_code") and not record.get(
                "nuki_revoked"
            ):
                continue
            token = str(record.get("guest_token") or "")
            if not token:
                continue
            link = self.guest_link(record)["url"]
            include_pin = self.nuki_pin_option()
            brand = self.guest_brand()
            stay_code = self.stay_wifi_code(record)
            locale = str(brand.get("locale") or "fr")
            body = guest_welcome_message(
                guest=str(record.get("guest") or ""),
                check_in=str(record.get("check_in") or ""),
                check_out=str(record.get("check_out") or ""),
                lien_maison=link,
                wifi_ssid=self.wifi_ssid(),
                voucher_code=stay_code,
                voucher_revoked=bool(record.get("voucher_revoked")),
                nuki_code=(
                    str(record.get("nuki_code") or "") or None if include_pin else None
                ),
                nuki_revoked=bool(record.get("nuki_revoked")) if include_pin else False,
                preview=False,
                house_name=brand["welcome_house"],
                team_name=brand["team"],
                locale=locale,
            )
            try:
                notify = _notify_service_name(service)
                desk_fold = desk.casefold() if desk else ""
                for addr in targets:
                    to_desk = bool(desk_fold) and addr.casefold() == desk_fold
                    message = body
                    if to_desk:
                        message = (
                            concierge_forward_prefix(
                                guest=str(record.get("guest") or ""),
                                guest_email=guest_email or None,
                                locale=locale,
                            )
                            + body
                        )
                    await self.hass.services.async_call(
                        "notify",
                        notify,
                        {
                            "title": brand["name"],
                            "message": message,
                            "target": [addr],
                        },
                        blocking=True,
                    )
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Guest welcome mail failed")
                continue
            record["welcome_mail_sent"] = now.isoformat()
            sent_any = True
            await self.journal.async_append(
                {
                    "action": "message_envoye",
                    "reservation_id": key,
                    "locataire": str(record.get("guest") or ""),
                    "debut": str(record.get("check_in") or ""),
                    "fin": str(record.get("check_out") or ""),
                    "detail": f"mail_accueil:{mode}",
                }
            )
        if sent_any:
            await self._persist(self._stays, self._shared)

    async def _async_guest_link(self, data: dict[str, Any]) -> dict[str, Any]:
        """Return (and optionally mint) a guest URL without talking to UniFi."""
        if data.get("essai"):
            self._preview = build_preview_record(dt_util.now())
            await self._persist(self._stays, self._shared)
            link = self.guest_link(self._preview)
            await self._async_notify(
                {
                    "reservation_id": PREVIEW_KEY,
                    "guest": "Essai",
                    "check_in": str(self._preview.get("check_in") or ""),
                    "check_out": str(self._preview.get("check_out") or ""),
                    "guest_token": str(self._preview.get("guest_token") or ""),
                }
            )
            return {**link, "essai": True}
        key = data.get("reservation_key")
        resolved = self._resolve_key(str(key) if key else None)
        record = self._stays.get(resolved)
        if record is None:
            raise UpdateFailed("unknown_reservation")
        from .guest_session import ensure_guest_token

        ensure_guest_token(record)
        await self._persist(self._stays, self._shared)
        return {**self.guest_link(record), "essai": False}

    async def _async_house_link(self, data: dict[str, Any]) -> dict[str, Any]:
        """Stable LAN tablet URL. Optional regenerate invalidates old iPad installs."""
        rotate = bool(data.get("regenerer") or data.get("rotate"))
        await self.async_ensure_house_token(rotate=rotate)
        link = self.house_link()
        await self._async_notify(
            {
                "reservation_id": HOUSE_KEY,
                "guest": "Tablettes",
                "check_in": "",
                "check_out": "",
                "guest_token": self._house_token,
            }
        )
        return {**link, "regenerer": rotate}

    def _device_sensitive(self, device_ids: list[str]) -> list[str]:
        if not device_ids:
            return []
        try:
            from homeassistant.helpers import entity_registry as er

            registry = er.async_get(self.hass)
        except Exception:  # noqa: BLE001
            return []
        from .const import SENSITIVE_DOMAINS

        wanted = set(device_ids)
        return [
            entry.entity_id
            for entry in registry.entities.values()
            if entry.device_id in wanted and entry.domain in SENSITIVE_DOMAINS
        ]

    def _apply_stay_settings(self, data: dict[str, Any]) -> None:
        """Store a per-reservation override. Empty lists replace the global choice."""
        from .access import sensitive_entity_ids

        key = str(data.get("reservation_key") or "").strip()
        if not key:
            raise UpdateFailed("unknown_reservation")
        if data.get("reset"):
            self._overrides.pop(key, None)
            return
        current = dict(self._overrides.get(key) or {})
        if "entity_ids" in data:
            current["entity_ids"] = list(data.get("entity_ids") or [])
        if "device_ids" in data:
            current["device_ids"] = list(data.get("device_ids") or [])
        if "allow_remote" in data:
            mode = str(data.get("allow_remote") or "inherit")
            if mode == "remote":
                current["allow_remote"] = True
            elif mode == "local":
                current["allow_remote"] = False
            else:
                current.pop("allow_remote", None)
        sensitive = sensitive_entity_ids(list(current.get("entity_ids") or []))
        sensitive.extend(self._device_sensitive(list(current.get("device_ids") or [])))
        if sensitive and not data.get("confirm_sensitive"):
            raise UpdateFailed("sensitive_entities")
        self._overrides[key] = current

    def _resolve_key(self, key: str | None) -> str:
        if key:
            if key not in self._stays and not (
                self._shared and key == "shared"
            ):
                raise UpdateFailed("unknown_reservation")
            return key
        now = dt_util.now()
        extra = self._option_int(CONF_EXTRA_DAYS, DEFAULT_EXTRA_DAYS)
        current = select_current(self._stays, now, extra)
        if current is None:
            for record in self._stays.values():
                if record.get("guest_token") and stay_is_open(record, now, extra):
                    return str(record["key"])
            raise UpdateFailed("no_active_stay")
        return str(current["key"])

    async def _async_set_stay_voucher(
        self, key: str, code: object, *, from_draft: bool
    ) -> str:
        """Paste an EasyPass code onto one calendar stay (manual Wi-Fi)."""
        record = self._stays.get(key)
        if record is None:
            raise UpdateFailed("unknown_reservation")
        value = str(code or "").strip()
        if not value and from_draft and self.wifi_draft_entity is not None:
            value = await self.wifi_draft_entity.async_take_value()
        if not value:
            raise UpdateFailed("missing_wifi_code")
        record["voucher_code"] = value
        record.pop("voucher_revoked", None)
        # Allow the welcome mail to go out again with the new code.
        record.pop("welcome_mail_sent", None)
        self.log_filter.update([value], owner=self.entry.entry_id)
        await self.journal.async_append(
            {
                "action": "voucher_manuel",
                "reservation_id": key,
                "locataire": str(record.get("guest") or ""),
                "debut": str(record.get("check_in") or ""),
                "fin": str(record.get("check_out") or ""),
                "detail": "code_colle",
            }
        )
        return value

    def _revoke_manual_voucher(self, key: str) -> None:
        record = self._stays.get(key)
        if record is None:
            raise UpdateFailed("unknown_reservation")
        record["voucher_code"] = None
        record["voucher_id"] = None
        record["voucher_revoked"] = True

    def find_stay_by_wifi_code(
        self, code: str, *, now: Any | None = None
    ) -> dict[str, Any] | None:
        """Active stay whose voucher_code matches (portal / Maison)."""
        needle = str(code or "").strip().casefold()
        if not needle:
            return None
        clock = now or dt_util.now()
        from .guest_session import stay_is_issued

        extra = self._option_int(CONF_EXTRA_DAYS, DEFAULT_EXTRA_DAYS)
        for record in self._stays.values():
            if record.get("preview") or record.get("house"):
                continue
            if record.get("voucher_revoked"):
                continue
            if str(record.get("voucher_code") or "").strip().casefold() != needle:
                continue
            if stay_is_issued(record, clock, extra):
                return record
        return None

    async def _async_portal_logout_macs(
        self,
        record: dict[str, Any],
        macs: list[str],
        *,
        detail: str,
    ) -> None:
        client = self.cambium_ext_portal_client()
        if client is None or not macs:
            return
        for mac in macs:
            try:
                await client.async_logout(client_mac=mac)
                await self.portal_journal.async_append(
                    {
                        "action": "logout",
                        "mac": mac,
                        "ip": "",
                        "reservation_id": str(record.get("key") or ""),
                        "locataire": str(record.get("guest") or ""),
                        "tos_version": "",
                        "detail": detail,
                    }
                )
            except CambiumPortalError:
                _LOGGER.warning("Cambium portal logout failed for %s", mac[:8])

    async def _async_portal_logout_closed(
        self,
        previous: dict[str, dict[str, Any]],
        current: dict[str, dict[str, Any]],
    ) -> None:
        """Logout MACs when a stay voucher is revoked or the stay leaves the store."""
        for key, old in previous.items():
            new = current.get(key)
            was_live = bool(portal_sessions(old)) and not old.get("voucher_revoked")
            if not was_live:
                continue
            revoked = new is None or bool(new.get("voucher_revoked"))
            if not revoked:
                continue
            target = new if new is not None else old
            macs = clear_portal_sessions(target)
            await self._async_portal_logout_macs(
                target, macs, detail="stay_ended"
            )

    async def async_portal_login(
        self,
        *,
        code: str,
        client_mac: str,
        client_ip: str = "",
        ap_mac: str = "",
        tos_accepted: bool,
        redirect_url: str = "",
        extras: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Validate stay code + ToS, call Cambium Login, remember the MAC."""
        from .cambium_portal import (
            minutes_until,
            normalize_mac,
            remember_portal_session,
        )
        from .guest_session import stay_wifi_end

        if self.voucher_provider() != VOUCHER_PROVIDER_CAMBIUM_PORTAL:
            raise UpdateFailed("portal_disabled")
        if not tos_accepted:
            raise UpdateFailed("tos_required")
        mac = normalize_mac(client_mac)
        if not mac:
            raise UpdateFailed("invalid_mac")
        now = dt_util.now()
        record = self.find_stay_by_wifi_code(code, now=now)
        if record is None:
            await self.portal_journal.async_append(
                {
                    "action": "deny",
                    "mac": mac,
                    "ip": client_ip,
                    "reservation_id": "",
                    "locataire": "",
                    "tos_version": self.wifi_tos_version(),
                    "detail": "bad_code",
                }
            )
            raise UpdateFailed("invalid_code")
        sessions = portal_sessions(record)
        known = {normalize_mac(row.get("mac")) for row in sessions}
        if mac not in known and len(sessions) >= self.portal_device_limit():
            await self.portal_journal.async_append(
                {
                    "action": "deny",
                    "mac": mac,
                    "ip": client_ip,
                    "reservation_id": str(record.get("key") or ""),
                    "locataire": str(record.get("guest") or ""),
                    "tos_version": self.wifi_tos_version(),
                    "detail": "device_limit",
                }
            )
            raise UpdateFailed("device_limit")
        extra = self._option_int(CONF_EXTRA_DAYS, DEFAULT_EXTRA_DAYS)
        end = stay_wifi_end(record, now, extra)
        minutes = minutes_until(end, now=now)
        if minutes <= 0:
            raise UpdateFailed("expired")
        client = self.cambium_ext_portal_client()
        if client is None:
            raise UpdateFailed("cambium_portal_incomplete")
        try:
            await client.async_login(
                client_mac=mac,
                minutes=minutes,
                client_ip=client_ip,
                ap_mac=ap_mac,
                extras=extras,
            )
        except CambiumPortalAuthError as err:
            raise ConfigEntryAuthFailed from err
        except CambiumPortalError as err:
            raise UpdateFailed(str(err)) from err
        tos = self.wifi_tos_version()
        remember_portal_session(
            record,
            mac=mac,
            ip=client_ip,
            tos_version=tos,
            logged_in_at=now.isoformat(),
        )
        await self._persist(self._stays, self._shared)
        await self.portal_journal.async_append(
            {
                "action": "login",
                "mac": mac,
                "ip": client_ip,
                "reservation_id": str(record.get("key") or ""),
                "locataire": str(record.get("guest") or ""),
                "tos_version": tos,
                "detail": f"minutes={minutes}",
            }
        )
        return {
            "ok": True,
            "minutes": minutes,
            "redirect": redirect_url or "",
            "guest": str(record.get("guest") or ""),
        }

    async def async_handle_service(self, call: ServiceCall) -> dict[str, Any]:
        """Execute a manager service and return a response without extra secrets."""
        await _async_require_manager(self.hass, call)
        key = call.data.get("reservation_key")
        action = call.service
        if action == "lien_maison":
            async with self._lock:
                return await self._async_guest_link(call.data)
        if action == "lien_tablettes":
            async with self._lock:
                return await self._async_house_link(call.data)
        set_code: str | None = None
        async with self._lock:
            resolved = None
            if action == "reglages_sejour":
                self._apply_stay_settings(call.data)
            elif action not in {
                "appliquer_tableau",
                "exporter_journal",
                "relire_calendrier",
            }:
                resolved = self._resolve_key(key)
            if action in {"definir_voucher", "regenerer_voucher"} and resolved:
                if action == "definir_voucher" or self.voucher_provider() in {
                    VOUCHER_PROVIDER_MANUAL,
                }:
                    set_code = await self._async_set_stay_voucher(
                        resolved, call.data.get("code"), from_draft=True
                    )
                    self._dashboard_signature = None
                else:
                    # UniFi / Cambium X / cambium_portal local directory.
                    self._force_voucher.add(resolved)
            elif action == "revoquer_voucher" and resolved:
                if self.voucher_provider() == VOUCHER_PROVIDER_MANUAL:
                    self._revoke_manual_voucher(resolved)
                    self._dashboard_signature = None
                else:
                    self._force_revoke_voucher.add(resolved)
            elif action == "regenerer_nuki" and resolved:
                self._force_nuki.add(resolved)
            elif action == "revoquer_nuki" and resolved:
                self._force_revoke_nuki.add(resolved)
            elif action == "regenerer_acces" and resolved:
                self._force_access.add(resolved)
            elif action == "revoquer_acces" and resolved:
                self._force_revoke_access.add(resolved)
            elif action == "renvoyer_notification" and resolved:
                self._resend.add(resolved)
            elif action == "imprimer_voucher" and resolved:
                self._print.add(resolved)
            elif action == "appliquer_tableau":
                self._dashboard_signature = None
            elif action == "relire_calendrier":
                self._dashboard_signature = None
            snapshot, result = await self._sync_locked()
            printed = self._stays.get(resolved) if resolved else None
        await self._emit(result)
        if self.coordinator is not None:
            self.coordinator.async_set_updated_data(snapshot)
        if action == "exporter_journal":
            return {"path": str(self.journal.path)}
        if action == "appliquer_tableau":
            return {
                "delivered": True,
                **(self._last_dashboard or {}),
            }
        if action == "relire_calendrier":
            return {
                "delivered": True,
                "stay_count": snapshot.get("stay_count"),
                "guest": snapshot.get("guest"),
            }
        if action == "imprimer_voucher":
            return {
                "reservation_id": resolved,
                "guest": None if printed is None else printed.get("guest"),
                "code": None if printed is None else printed.get("voucher_code"),
            }
        stay = printed or {}
        payload = {
            "reservation_id": resolved or snapshot.get("reservation_id"),
            "guest": stay.get("guest") or snapshot.get("guest"),
            "delivered": True,
        }
        if action in {"regenerer_acces", "revoquer_acces"}:
            payload["username"] = stay.get("username")
            payload["password"] = stay.get("password")
        if action in {"regenerer_voucher", "revoquer_voucher", "definir_voucher"}:
            payload["code"] = set_code if set_code is not None else stay.get(
                "voucher_code"
            )
        return payload

    def diagnostics(self) -> dict[str, Any]:
        """Redacted diagnostics. Codes, passwords and the API key are removed."""
        return redact(
            {
                "entry_data": dict(self.entry.data),
                "options": dict(self.entry.options),
                "stay_count": len(self._stays),
                "stays": list(self._stays.values()),
                "stay_history": self._history,
                "demo_mode": self._demo_on,
                "shared_user": self._shared,
                "snapshot": None
                if self.coordinator is None
                else self.coordinator.data,
            }
        )


def _scrub_secrets(record: dict[str, Any]) -> dict[str, Any]:
    """Keep the owner password on the private stay store; drop aliases."""
    cleaned = dict(record)
    if not cleaned.get("password"):
        alias = cleaned.get("mot_de_passe") or cleaned.get("code_compte")
        if alias:
            cleaned["password"] = alias
    cleaned.pop("mot_de_passe", None)
    cleaned.pop("code_compte", None)
    return cleaned


def _issued_rows(
    runtime: UsvegliuRuntime,
    stays: dict[str, dict[str, Any]],
    shared: dict[str, Any] | None,
    now: object,
) -> list[dict[str, Any]]:
    """Admin roster: every issued stay still open, plus a live preview."""
    rows: list[dict[str, Any]] = []
    extra = runtime._option_int(CONF_EXTRA_DAYS, DEFAULT_EXTRA_DAYS)
    for record in open_issued_records(stays, runtime._preview, now, extra):  # type: ignore[arg-type]
        link = runtime.guest_link(record)
        username = (shared or {}).get("username") or record.get("username")
        password = (shared or {}).get("password") or record.get("password")
        view_record = dict(record)
        if shared and shared.get("access_revoked"):
            view_record["access_revoked"] = True
            password = None
        brand = runtime.guest_brand()
        rows.append(
            issued_account_view(
                view_record,
                username=None if username is None else str(username),
                password=None if password is None else str(password),
                lien_maison=str(link.get("url") or ""),
                path=str(link.get("path") or ""),
                tableau=f"/{DASHBOARD_URL}",
                wifi_ssid=runtime.wifi_ssid(),
                nuki_pins=runtime.nuki_pin_option(),
                now=now,  # type: ignore[arg-type]
                house_name=brand["welcome_house"],
                team_name=brand["team"],
                locale=str(brand.get("locale") or "fr"),
                wifi_code_fallback=runtime.manual_wifi_code(),
            )
        )
    return rows


def _snapshot(
    stays: dict[str, dict[str, Any]],
    shared: dict[str, Any] | None,
    now: object,
    runtime: UsvegliuRuntime,
) -> dict[str, Any]:
    rows = _issued_rows(runtime, stays, shared, now)
    extra = runtime._option_int(CONF_EXTRA_DAYS, DEFAULT_EXTRA_DAYS)
    current = select_current(stays, now, extra)  # type: ignore[arg-type]
    lien_maison = None
    password = None
    if current is not None:
        key = str(current.get("key") or "")
        for row in rows:
            if row.get("reservation_id") == key:
                lien_maison = row.get("lien_maison")
                password = row.get("password")
                break
    common = {
        "stays": rows,
        "stay_count": len(rows),
        "historique": list(runtime._history),
        "journal": runtime.journal_preview(),
        "lien_maison": lien_maison,
        "password": password,
        "devices": runtime._option_int(CONF_DEVICE_LIMIT, DEFAULT_DEVICE_LIMIT),
        "download_mbps": runtime._option_int(CONF_DOWNLOAD_MBPS, DEFAULT_DOWNLOAD_MBPS),
        "upload_mbps": runtime._option_int(CONF_UPLOAD_MBPS, DEFAULT_UPLOAD_MBPS),
    }
    if current is None:
        return {
            "voucher_code": None,
            "guest": None,
            "check_in": None,
            "check_out": None,
            "voucher_id": None,
            "username": None,
            "reservation_id": None,
            **common,
        }
    return {
        "voucher_code": runtime.stay_wifi_code(current),
        "guest": current.get("guest"),
        "check_in": current.get("check_in"),
        "check_out": current.get("check_out"),
        "voucher_id": current.get("voucher_id"),
        "username": (shared or {}).get("username") or current.get("username"),
        "reservation_id": current.get("key"),
        **common,
    }


def _notify_service_name(target: str) -> str:
    """Accept ``notify.mobile_app_phone`` or ``mobile_app_phone``."""
    if target.startswith("notify."):
        return target.split(".", 1)[1]
    return target


async def _async_require_manager(hass: HomeAssistant, call: ServiceCall) -> None:
    """Allow admins and Users with control rights; refuse tenant logins."""
    user_id = call.context.user_id
    if not user_id:
        return
    user = await hass.auth.async_get_user(user_id)
    if user is None or not user_can_manage_stays(user):
        raise Unauthorized()


def _event_text(event: Any, name: str) -> str:
    value = getattr(event, name, None)
    if value:
        return str(value)
    if isinstance(event, dict):
        return str(event.get(name) or "")
    return ""


async def _async_calendar_events(
    hass: HomeAssistant,
    entity_id: str | None,
    start: object,
    end: object,
) -> list[Any]:
    if not entity_id:
        raise UpdateFailed("calendar_missing")
    component = hass.data.get("calendar")
    entity = None
    if component is not None:
        getter = getattr(component, "get_entity", None)
        if callable(getter):
            entity = getter(entity_id)
    if entity is None:
        raise UpdateFailed("calendar_missing")
    try:
        return list(await entity.async_get_events(hass, start, end))
    except Exception as err:  # noqa: BLE001
        raise UpdateFailed("calendar_unavailable") from err


def build_client(
    hass: HomeAssistant, entry: ConfigEntry, session: object
) -> UnifiClient | None:
    """Build the UniFi client, or None for a Cambium-only entry."""
    from .branding import unifi_configured

    data = entry.data
    if not unifi_configured(data):
        return None
    return UnifiClient(
        session,  # type: ignore[arg-type]
        host=str(data[CONF_HOST]),
        port=int(data.get(CONF_PORT, 443)),
        api_key=str(data[CONF_API_KEY]),
        verify_ssl=bool(data.get(CONF_VERIFY_SSL, False)),
        base_path=str(data.get(CONF_BASE_PATH) or ""),
        site_id=str(data.get(CONF_SITE_ID) or ""),
    )


def build_journal(hass: HomeAssistant, entry: ConfigEntry) -> Journal:
    """Resolve the journal path inside the config or media directories."""
    media: list[Path] = []
    media_dirs = getattr(hass.config, "media_dirs", None) or {}
    if isinstance(media_dirs, dict):
        media = [Path(path) for path in media_dirs.values()]
    try:
        path = resolve_journal_path(
            Path(hass.config.config_dir),
            str(entry.options.get(CONF_JOURNAL_PATH) or DEFAULT_JOURNAL_PATH),
            media,
        )
    except JournalPathError as err:
        raise UpdateFailed("journal_path") from err
    return Journal(path)


def coordinator_interval() -> object:
    """Expose the poll interval for tests."""
    return UPDATE_INTERVAL


# Re-exported so service registration can name the response support without
# importing it from two places.
SERVICE_RESPONSE = SupportsResponse
