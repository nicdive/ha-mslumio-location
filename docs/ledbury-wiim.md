# Ledbury — WiiM Pro (AirPlay + Maison Son)

WiiM Pro / Pro Plus / Amp support **AirPlay 2** as receivers. Maison already drives `media_player` speakers (volume / pause / mute).

## Network (same idea as Apple TV)

1. Put each WiiM on **VLAN 1**, DHCP reservation.
2. UDM: mDNS between guest VLAN **15** and LAN **1**.
3. Firewall: allow guest → **WiiM IP group** only (not the whole LAN).
4. See [ledbury-airplay-vlan15.md](ledbury-airplay-vlan15.md).

## Home Assistant

1. HA **2026.4+**: add the native **WiiM** integration (ignore Cast / DLNA / LinkPlay duplicates).
2. Tick the WiiM `media_player` entities in Usvegliu **tenant entities**.
3. In **Options**, fill up to **6 sound zones** (same idea as TV slots):
   - **Nom** — label shown in Maison (e.g. Salon, Terrasse).
   - **Lecteur** — the WiiM / Sonos / Amp `media_player`.
4. When at least one zone is set, Maison **Son** lists only those named zones (in slot order). With no zones configured, Son still falls back to every allowed `media_player` speaker (excluding mapped Apple TVs).

## Guest usage

- **AirPlay**: Control Center → pick the room WiiM (after captive Wi-Fi is open).
- **Maison Son**: volume / pause / mute / mute-all on the named zones.

Optional later: multiroom `media_player.join` / stop-on-checkout.
