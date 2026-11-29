# Ledbury — Cambium EasyPass Third-Party portal (Essentials)

Use this when **cnMaestro X is not available**. Usvegliu issues stay Wi-Fi codes from the calendar; guests authenticate on the Maison captive page; cnMaestro only receives **Login** / **Logout**.

## cnMaestro

1. **Network Services → EasyPass → Add Portal** → type **Third-Party Integration**.
2. **Secret Key** tab: copy **Base URL**, **Generate Key**, store the secret in HA Options (never in git).
3. Portal / external URL: `https://<guest_base_url>/usvegliu/wifi`
4. **Allowed Domains / Walled Garden**: the Maison domain (and HA host if needed before Login).
5. Bind the portal to the **guest WLAN** (VLAN 15).

## Home Assistant (Usvegliu)

Setup → **Cambium portail — Essentials**, or Options:

| Option | Purpose |
| --- | --- |
| Nom du domicile | e.g. `49 Ledbury` |
| Base URL | from cnMaestro Secret Key page |
| Secret Key | one-time; empty on save keeps the stored value |
| Version CGU | e.g. `tos_2026-11` (logged on accept) |
| Lien CGU | optional HTML terms page |
| Max appareils | Login MAC cap per stay |

Calendar behaviour is unchanged: codes are created in the lead window and revoked at `wifi_revokes_at` (with Cambium **Logout** for remembered MACs).

## Guest flow

1. Join guest SSID → AP redirects to `/usvegliu/wifi?ga_cmac=…&…`
2. Enter stay code + accept **WI-FI TERMS OF USE – 49LEDBURY**
3. Backend checks an active stay → `POST …/ext-portals/login` → redirect
4. At check-out / revoke → `…/ext-portals/logout` for each MAC

## GDPR journal

`portal_journal.csv` next to the main journal: timestamp, action, MAC, IP, stay, ToS version. Rows older than **12 months** are purged on sync.

## Not the same as Cambium API (X)

| | API X vouchers | Essentials portal |
| --- | --- | --- |
| Provider | `cambium` | `cambium_portal` |
| Creates EasyPass vouchers in cnMaestro | yes | no (local codes) |
| Guest splash | Cambium voucher page | Maison `/wifi` |
