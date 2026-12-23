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
- **Maison Son**: volume / pause / resume / mute / stop-all on the named zones. **Idle** is a status, not a play button: guests start music from the phone (AirPlay / app). While a zone is playing or paused, Maison shows a small album thumbnail plus artist / title when the WiiM reports them. Tap the thumbnail to open now playing; if that source supports seek, drag the bar or jump ±15 s. Labels follow the house locale (English at Ledbury: Idle, Playing, Paused, Stop all). Mute is a speaker icon: waves when sound is on, a speaker with a cross when muted.
- **Multiroom in Maison**: once one zone is playing or paused, **Add** on another room joins it to that playback, and **Whole house** joins every other named zone. If a group is still formed while every zone is **Idle**, **Add** stays available so a room that is still alone can join that group. **Whole house** appears only while a zone is playing or paused. **Separate** stays visible on an Idle group and removes a room from it. This uses the WiiM group (`media_player.join` / `unjoin`), not the iPhone AirPlay picker. AirPlay multi-select on the phone still works on its own.

Optional later: stop-on-checkout ungroup.
