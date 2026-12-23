(function () {
  const root = document.getElementById("app");
  const token = readToken();
  function readScreen() {
    const tab = new URLSearchParams(window.location.search).get("tab");
    if (
      tab === "climate" ||
      tab === "lights" ||
      tab === "access" ||
      tab === "info" ||
      tab === "pool" ||
      tab === "sound" ||
      tab === "tv"
    ) {
      return tab;
    }
    return "home";
  }

  let state = null;
  let screen = readScreen();
  let listMode = "reglage";
  let roomId = null;
  let tvId = null;
  /** Latest source the guest asked for, kept until the matrix snapshot agrees. */
  const tvSourceHolds = {};
  let tvSourceQueue = Promise.resolve();
  let error = "";
  let arrivalNote = "";
  /** Pending arm/disarm confirmation: { id, cmd } or null. */
  let alarmConfirm = null;
  /** Active light dim drag: { id, listKey, lastSent, pointerId } or null. */
  let dimDrag = null;
  /** Open now-playing sheet: speaker entity_id or null. */
  let nowPlayingId = null;
  /** Active seek drag: { id, pointerId } or null. */
  let seekDrag = null;
  let nowTick = null;

  function readToken() {
    const path = window.location.pathname.replace(/\/+$/, "");
    const parts = path.split("/").filter(Boolean);
    const houseIdx = parts.lastIndexOf("house");
    if (houseIdx >= 0 && parts[houseIdx + 1]) return parts[houseIdx + 1];
    const idx = parts.lastIndexOf("s");
    if (idx >= 0 && parts[idx + 1]) return parts[idx + 1];
    return new URLSearchParams(window.location.search).get("token") || "";
  }

  function api(path, options) {
    return fetch(path, {
      ...options,
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-Usvegliu-Token": token,
        ...(options && options.headers),
      },
    }).then(async (res) => {
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const err = new Error(body.error || "error");
        err.status = res.status;
        err.opensOn = body.opens_on || "";
        throw err;
      }
      return body;
    });
  }

  function formatTemp(value) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
    const n = Number(value);
    return n % 1 === 0 ? String(n) : n.toFixed(1);
  }

  function speakerMuteIcon(muted) {
    const mark = muted
      ? '<path d="M16.4 8.6 L21.2 15.4 M21.2 8.6 L16.4 15.4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'
      : '<path d="M15.4 9.2 C16.8 10.4 16.8 13.6 15.4 14.8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><path d="M17.4 7.2 C19.8 9.2 19.8 14.8 17.4 16.8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>';
    return `<svg class="sound-mute-icon" width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path d="M3.8 9 H7.6 L12.4 4.6 V19.4 L7.6 15 H3.8 Z" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linejoin="round"/>${mark}</svg>`;
  }

  function speakerMuteButton(item, act) {
    const muted = Boolean(item && item.muted);
    const label = muted ? t("unmute") : t("mute");
    return `<button class="sound-mute${muted ? " is-muted" : ""}" type="button" data-act="${escapeAttr(act)}" data-id="${escapeAttr(item.entity_id)}" data-cmd="${muted ? "unmute" : "mute"}" aria-label="${escapeAttr(label)}" aria-pressed="${muted ? "true" : "false"}">${speakerMuteIcon(muted)}</button>`;
  }

  function icon(kind) {
    const icons = {
      home: '<path d="M4 11.2 L12 4.4 L20 11.2 V20 H14.4 V14.2 H9.6 V20 H4 Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>',
      climate:
        '<path d="M12 3.6 V8.2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><circle cx="12" cy="14.4" r="4.4" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M12 8.2 V10" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>',
      lights:
        '<path d="M12 3.6 a6 6 0 0 1 3.4 10.9 V16.6 H8.6 V14.5 A6 6 0 0 1 12 3.6 Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M9.4 19.2 H14.6" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>',
      access:
        '<circle cx="9.2" cy="12" r="3.4" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M12.4 12 H20 V14.6 H17.4 V17" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>',
      info: '<path d="M4.6 16.6 L7.2 9.2 H9.8 L7.2 16.6 Z M12.2 7.4 H19.4 M12.2 12 H19.4 M12.2 16.6 H17.2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>',
      pool: '<path d="M4 16.6 C6.2 14.8 8.4 14.8 10.6 16.6 C12.8 18.4 15 18.4 17.2 16.6 C18.2 15.8 19.2 15.6 20 15.8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><path d="M4 12.4 C6.2 10.6 8.4 10.6 10.6 12.4 C12.8 14.2 15 14.2 17.2 12.4 C18.2 11.6 19.2 11.4 20 11.6" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><path d="M8.4 7.2 C9.2 5.6 10.6 5 12 5.8 C13.4 6.6 13.8 8.2 13 9.6" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>',
      sound: '<path d="M4.6 9 H8.4 L13 4.8 V19.2 L8.4 15 H4.6 Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M15.4 9.2 C16.8 10.4 16.8 13.6 15.4 14.8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><path d="M17.4 7.2 C19.8 9.2 19.8 14.8 17.4 16.8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>',
      tv: '<rect x="3.5" y="5.5" width="17" height="11.5" rx="1.6" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M8.5 19.2 H15.5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/><path d="M12 17 V19.2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>',
    };
    return `<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">${icons[kind] || ""}</svg>`;
  }

  function backArrow() {
    return `<button class="back" type="button" data-act="back" aria-label="${escapeHtml(t("back"))}">
      <svg width="28" height="12" viewBox="0 0 28 12" aria-hidden="true">
        <path d="M6 1 L1 6 L6 11" fill="none" stroke="currentColor" stroke-width="1.15" stroke-linecap="round" stroke-linejoin="round"/>
        <path d="M1.6 6 H27" fill="none" stroke="currentColor" stroke-width="1.15" stroke-linecap="round"/>
      </svg>
    </button>`;
  }

  function powerGlyph(size) {
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 3.2 v8.2" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>
      <path d="M7.6 6.2 a7 7 0 1 0 8.8 0" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>
    </svg>`;
  }

  function windGlyph(size) {
    return `<svg class="wind" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M3.6 8.1 H13.8 C15.7 8.1 17 6.9 17 5.7 C17 4.5 15.9 3.7 14.8 4.1" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
      <path d="M3.6 12.2 H18.2 C20 12.2 21.3 13.4 21.3 14.8 C21.3 16.2 19.9 17.2 18.5 16.7" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
      <path d="M3.6 16.3 H12.2 C13.6 16.3 14.6 17.2 14.6 18.3 C14.6 19.3 13.7 20.1 12.7 19.7" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
    </svg>`;
  }

  function greeting() {
    const hour = new Date().getHours();
    if (hour >= 22 || hour < 6) return t("hello_night");
    if (hour < 12) return t("hello_morning");
    if (hour < 18) return t("hello_afternoon");
    return t("hello_evening");
  }

  function formatStayDates(checkIn, checkOut) {
    const months = t("months");
    const start = checkIn ? new Date(checkIn) : null;
    const end = checkOut ? new Date(checkOut) : null;
    if (!start || !end || Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
      return "";
    }
    if (start.getMonth() === end.getMonth() && start.getFullYear() === end.getFullYear()) {
      return `${start.getDate()} – ${end.getDate()} ${months[start.getMonth()]}`;
    }
    if (start.getFullYear() === end.getFullYear()) {
      return `${start.getDate()} ${months[start.getMonth()]} – ${end.getDate()} ${months[end.getMonth()]}`;
    }
    return `${start.getDate()} ${months[start.getMonth()]} ${start.getFullYear()} – ${end.getDate()} ${months[end.getMonth()]} ${end.getFullYear()}`;
  }

  function modeLabel() {
    if (brandInfo().heatOnly) return t("heating");
    if (state && state.mode === "heat") return t("heating");
    if (state && state.mode === "cool") return t("cooling");
    if (state && state.mode_label) {
      // Prefer localized labels over server French strings.
      if (state.mode_label === "Chauffage") return t("heating");
      if (state.mode_label === "Climatisation") return t("cooling");
      return state.mode_label;
    }
    return t("cooling");
  }

  function modeTabLabel() {
    if (brandInfo().heatOnly) return t("heating");
    if (state && (state.mode === "heat" || state.mode_label === "Chauffage")) {
      return t("heating");
    }
    return t("cool_short");
  }

  function activityOf(room) {
    const mode = (state && state.mode) || "cool";
    if (!room || !room.on) return "off";
    const measured = Number(room.measured);
    const setpoint = Number(room.setpoint);
    if (!Number.isFinite(measured) || !Number.isFinite(setpoint)) return "idle";
    if (mode === "heat" && setpoint > measured) return "heating";
    if (mode === "cool" && setpoint < measured) return "cooling";
    return "idle";
  }

  function activityClass(room) {
    const activity = activityOf(room);
    if (activity === "heating") return " heating";
    if (activity === "cooling") return " cooling";
    return "";
  }

  function hasAccess() {
    return Boolean(
      ((state && state.locks) || []).length ||
        ((state && state.garages) || []).length ||
        ((state && state.gates) || []).length ||
        ((state && state.shutters) || []).length ||
        ((state && state.alarms) || []).length ||
        ((state && state.doorbells) || []).length ||
        ((state && state.chargers) || []).length
    );
  }

  function stayShareUrl() {
    const info = (state && state.informations) || {};
    const fromState = String(info.lien_maison || "").trim();
    try {
      const page = new URL(window.location.href);
      page.search = "";
      page.hash = "";
      if (page.pathname.indexOf("/s/") !== -1) return page.toString();
    } catch (err) {
      /* ignore */
    }
    return fromState;
  }

  function hasInfo() {
    const info = (state && state.informations) || {};
    const ssid = String(info.wifi_ssid || "").trim();
    const revoked = Boolean(info.voucher_revoked);
    const code = revoked ? "" : String(info.voucher_code || "").trim();
    const nukiRevoked = Boolean(info.nuki_revoked);
    const nuki = nukiRevoked ? "" : String(info.nuki_code || "").trim();
    return Boolean(
      ssid || code || revoked || nuki || nukiRevoked || stayShareUrl() || info.qr_svg
    );
  }

  function metricByKind(kind) {
    return ((state && state.metrics) || []).find((item) => item.kind === kind) || null;
  }

  function hasPool() {
    return Boolean(
      metricByKind("pool_temp") ||
        metricByKind("pool_ph") ||
        ((state && state.pool_lights) || []).length
    );
  }

  function tabItems() {
    const items = [{ id: "home", label: t("home"), icon: "home" }];
    if (((state && state.climates) || []).length) {
      items.push({ id: "climate", label: modeTabLabel(), icon: "climate" });
    }
    if (hasPool()) items.push({ id: "pool", label: t("pool"), icon: "pool" });
    if (((state && state.lights) || []).length || ((state && state.scenes) || []).length) {
      items.push({ id: "lights", label: t("lights"), icon: "lights" });
    }
    if (hasAccess()) items.push({ id: "access", label: t("access"), icon: "access" });
    if (((state && state.speakers) || []).length) {
      items.push({ id: "sound", label: t("sound"), icon: "sound" });
    }
    if (((state && state.tvs) || []).length) {
      items.push({ id: "tv", label: t("tv"), icon: "tv" });
    }
    if (hasInfo()) items.push({ id: "info", label: t("info"), icon: "info" });
    return items;
  }

  function normalizeScreen() {
    if (screen === "room" || screen === "tv-remote") return;
    const allowed = new Set(tabItems().map((item) => item.id));
    if (!allowed.has(screen)) screen = "home";
  }

  function dock() {
    if (screen === "room" || screen === "tv-remote") return "";
    return `<nav class="dock" aria-label="${escapeHtml(t("nav"))}">
      ${tabItems()
        .map(
          (item) => `<button class="dock-item${screen === item.id ? " on" : ""}" type="button" data-act="tab" data-id="${item.id}">
          ${icon(item.icon)}
          <span>${escapeHtml(item.label)}</span>
        </button>`
        )
        .join("")}
    </nav>`;
  }

  function brandInfo() {
    // Prefer live state, then the HTML-injected bootstrap (Ledbury must not
    // flash Usvegliu icons — macOS/Safari snapshot apple-touch on first paint).
    const brand = (state && state.brand) || window.__USVEGLIU_BRAND__ || {};
    const id = brand.id || "usvegliu";
    return {
      id,
      name: brand.name || (id === "ledbury" ? "49 Ledbury" : "U Svegliu"),
      tagline:
        brand.tagline ||
        (id === "ledbury" ? "Notting Hill · Portobello" : "Villa Lumio, Corse"),
      place: brand.place || (id === "ledbury" ? "London" : "Lumio"),
      banner:
        brand.banner ||
        (id === "ledbury"
          ? "/usvegliu/static/logo-banner-ledbury.png"
          : "/usvegliu/static/logo-banner.png"),
      logo:
        brand.logo ||
        (id === "ledbury"
          ? "/usvegliu/static/logo-ledbury.png"
          : "/usvegliu/static/logo.png"),
      themeColor:
        brand.theme_color || (id === "ledbury" ? "#F2F6F3" : "#F1EBE2"),
      climateFans: !(
        brand.climate_fans === "0" ||
        brand.climate_fans === false ||
        id === "ledbury"
      ),
      heatOnly: Boolean(
        brand.climate_heat_only === "1" ||
          brand.climate_heat_only === true ||
          id === "ledbury"
      ),
      locale: brand.locale === "en" || brand.locale === "fr"
        ? brand.locale
        : id === "ledbury"
          ? "en"
          : "fr",
    };
  }

  function roomHasFan(room) {
    if (!brandInfo().climateFans) return false;
    if (room && room.supports_fan === false) return false;
    return true;
  }


  function locale() {
    const brand = brandInfo();
    if (brand.locale === "en") return "en";
    if (brand.locale === "fr") return "fr";
    return brand.id === "ledbury" ? "en" : "fr";
  }

  const I18N = {
    fr: {
      home: "Maison",
      heating: "Chauffage",
      cooling: "Climatisation",
      cool_short: "Clim",
      lights: "Lumière",
      access: "Accès",
      sound: "Son",
      tv: "TV",
      info: "Infos",
      pool: "Pool",
      nav: "Navigation",
      back: "Retour",
      tv_on: "Allumer",
      tv_off: "Éteindre",
      tv_remote: "Télécommande",
      tv_menu: "Menu",
      tv_home: "Home",
      tv_ok: "OK",
      tv_vol: "Volume",
      tv_status_on: "Allumée",
      tv_status_off: "Éteinte",
      tv_source: "Source",
      tv_source_atv: "Apple TV",
      tv_source_cameras: "Caméras",
      tv_cameras_hint: "Les caméras s’affichent sur cet écran.",
      welcome: "Bienvenue",
      hello_night: "Bonne nuit",
      hello_morning: "Bonjour",
      hello_afternoon: "Bon après-midi",
      hello_evening: "Bonsoir",
      demo: "Mode démo",
      preview_stay: "Visite d'essai",
      adjust: "Régler",
      overview: "Aperçu",
      off: "Éteint",
      turn_off: "Éteindre",
      turn_on: "Allumer",
      less: "Moins",
      more: "Plus",
      fan: "Ventilation",
      air: "Air",
      soft: "Doux",
      medium: "Moyen",
      strong: "Fort",
      it_is: "Il fait",
      outdoor: "Extérieur",
      outdoor_temp: "Température extérieure",
      weather_at: "Météo à",
      wind: "vent",
      copy: "Copier",
      copied: "Copié",
      share_app: "Partager l'app",
      share_qr: "QR code de l'app Maison",
      share_hint: "Scannez pour ouvrir la maison sur un autre téléphone.",
      share_link: "Lien Maison",
      install_app: "Installer l'app",
      install_hint_ios: "Sur iPhone : ouvrez le lien du séjour, puis Partager → Sur l'écran d'accueil (garder l'URL avec le code).",
      install_hint_android: "Installez Maison sur l'écran d'accueil pour un accès rapide.",
      install_hint_manual: "Menu du navigateur ⋮ → Installer l'application (ou Ajouter à l'écran d'accueil).",
      install_dismiss: "Plus tard",
      wifi_network: "Réseau Wi-Fi",
      wifi_code: "Code Wi-Fi",
      door_code: "Code porte",
      revoked: "Révoqué",
      vehicle: "Véhicule",
      free: "Libre",
      charging: "En charge",
      charge_done: "Charge terminée",
      plugged: "Branché",
      fault: "Hors service",
      someone_ringing: "Quelqu'un sonne",
      waiting: "En attente",
      open_gate: "Ouvrir le portail",
      intercom: "Interphone",
      close: "Fermer",
      open: "Ouvrir",
      stop: "Stop",
      locked: "Fermée",
      unlocked: "Ouverte",
      cover_open: "Ouvert",
      cover_closed: "Fermé",
      opening: "Ouverture…",
      closing: "Fermeture…",
      alarm: "Alarme",
      home_alarm: "Home Alarm",
      arming: "Armement…",
      armed: "Armée",
      disarmed: "Désarmée",
      arm: "Armer",
      disarm: "Désarmer",
      cancel: "Annuler",
      confirm_arm: "Armer l'alarme ?",
      confirm_disarm: "Désarmer l'alarme ?",
      confirm_arm_hint: "L'alarme passera en mode absence.",
      confirm_disarm_hint: "Les capteurs ne déclencheront plus l'alarme.",
      light_on: "Allumée",
      light_off: "Éteinte",
      lights_on_section: "Éclairages allumés",
      lights_on_empty: "Aucun éclairage allumé.",
      lights_all_off: "Tout éteindre",
      water: "Eau",
      mute_all: "Tout couper",
      mute: "Muet",
      unmute: "Son",
      sound_playing: "En lecture",
      sound_paused: "En pause",
      sound_idle: "Libre",
      sound_now: "En lecture",
      sound_open_now: "Voir la lecture",
      sound_seek_back: "−15 s",
      sound_seek_fwd: "+15 s",
      sound_seek_unavailable: "Cette source ne permet pas de se déplacer dans le morceau.",
      sound_join: "Ajouter",
      sound_join_all: "Toute la maison",
      sound_separate: "Séparer",
      sound_with: "Avec {name}",
      sound_group: "Ensemble",
      empty_climate: "Aucun thermostat pour ce séjour.",
      empty_lights: "Aucune lumière pour ce séjour.",
      other_room: "Autre",
      scenes: "Scènes",
      empty_access: "Aucun accès pour ce séjour.",
      empty_info: "Aucune information pour ce séjour.",
      empty_pool: "Aucune donnée piscine pour ce séjour.",
      empty_sound: "Aucune zone son pour ce séjour.",
      empty_tv: "Aucune TV pour ce séjour.",
      link_incomplete: "Ce lien est incomplet. Demandez-en un à l’accueil.",
      stay_closed: "Ce séjour est clos. Demandez un nouveau lien à l’accueil.",
      opens_on: "Disponible le jour de votre arrivée",
      opens_prefix: "La maison s’ouvre le",
      lan_only: "Tablettes : ouvrez cette page sur le Wi‑Fi de la maison.",
      house_unavailable: "La maison est momentanément indisponible.",
      opens_on_day: "jour de votre arrivée",
      opens_on_date: "",
      opens_from: "La maison s’ouvre le {date}.",
      opens_arrival: "La maison s’ouvre le jour de votre arrivée.",
      loading: "La maison s’ouvre…",
      months: ["janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"],
    },
    en: {
      home: "Home",
      heating: "Heating",
      cooling: "Cooling",
      cool_short: "Cool",
      lights: "Lights",
      access: "Access",
      sound: "Sound",
      tv: "TV",
      info: "Info",
      pool: "Pool",
      nav: "Navigation",
      back: "Back",
      tv_on: "Turn on",
      tv_off: "Turn off",
      tv_remote: "Remote",
      tv_menu: "Menu",
      tv_home: "Home",
      tv_ok: "OK",
      tv_vol: "Volume",
      tv_status_on: "On",
      tv_status_off: "Off",
      tv_source: "Source",
      tv_source_atv: "Apple TV",
      tv_source_cameras: "Cameras",
      tv_cameras_hint: "Cameras are showing on this screen.",
      welcome: "Welcome",
      hello_night: "Good night",
      hello_morning: "Good morning",
      hello_afternoon: "Good afternoon",
      hello_evening: "Good evening",
      demo: "Demo mode",
      preview_stay: "Preview visit",
      adjust: "Adjust",
      overview: "Overview",
      off: "Off",
      turn_off: "Turn off",
      turn_on: "Turn on",
      less: "Lower",
      more: "Raise",
      fan: "Fan",
      air: "Air",
      soft: "Soft",
      medium: "Medium",
      strong: "Strong",
      it_is: "Now",
      outdoor: "Outside",
      outdoor_temp: "Outdoor temperature",
      weather_at: "Weather in",
      wind: "wind",
      copy: "Copy",
      copied: "Copied",
      share_app: "Share the app",
      share_qr: "Home app QR code",
      share_hint: "Scan to open the house on another phone.",
      share_link: "Home link",
      install_app: "Install app",
      install_hint_ios: "On iPhone: open the stay link, then Share → Add to Home Screen (keep the URL with the code).",
      install_hint_android: "Install Maison on your home screen for quick access.",
      install_hint_manual: "Browser menu ⋮ → Install app (or Add to Home screen).",
      install_dismiss: "Not now",
      wifi_network: "Wi-Fi network",
      wifi_code: "Wi-Fi code",
      door_code: "Door code",
      revoked: "Revoked",
      vehicle: "Vehicle",
      free: "Available",
      charging: "Charging",
      charge_done: "Charged",
      plugged: "Plugged in",
      fault: "Out of service",
      someone_ringing: "Someone is at the door",
      waiting: "Waiting",
      open_gate: "Open the gate",
      intercom: "Door entry",
      close: "Close",
      open: "Open",
      stop: "Stop",
      locked: "Locked",
      unlocked: "Unlocked",
      cover_open: "Open",
      cover_closed: "Closed",
      opening: "Opening…",
      closing: "Closing…",
      alarm: "Alarm",
      home_alarm: "Home Alarm",
      arming: "Arming…",
      armed: "Armed",
      disarmed: "Disarmed",
      arm: "Arm",
      disarm: "Disarm",
      cancel: "Cancel",
      confirm_arm: "Arm the alarm?",
      confirm_disarm: "Disarm the alarm?",
      confirm_arm_hint: "The alarm will switch to away mode.",
      confirm_disarm_hint: "Sensors will no longer trigger the alarm.",
      light_on: "On",
      light_off: "Off",
      lights_on_section: "Lights on",
      lights_on_empty: "No lights are on.",
      lights_all_off: "Turn all off",
      water: "Water",
      mute_all: "Stop all",
      mute: "Mute",
      unmute: "Sound",
      sound_playing: "Playing",
      sound_paused: "Paused",
      sound_idle: "Idle",
      sound_now: "Now playing",
      sound_open_now: "Open now playing",
      sound_seek_back: "−15 s",
      sound_seek_fwd: "+15 s",
      sound_seek_unavailable: "This source cannot skip within the track.",
      sound_join: "Add",
      sound_join_all: "Whole house",
      sound_separate: "Separate",
      sound_with: "With {name}",
      sound_group: "Together",
      empty_climate: "No thermostat for this stay.",
      empty_lights: "No lights for this stay.",
      other_room: "Other",
      scenes: "Scenes",
      empty_access: "No access controls for this stay.",
      empty_info: "No information for this stay.",
      empty_pool: "No pool data for this stay.",
      empty_sound: "No sound zones for this stay.",
      empty_tv: "No TVs for this stay.",
      link_incomplete: "This link is incomplete. Please ask the host for a new one.",
      stay_closed: "This stay has ended. Please ask the host for a new link.",
      opens_on: "Available on your arrival day",
      opens_prefix: "Available from",
      lan_only: "Tablets: open this page on the house Wi‑Fi.",
      house_unavailable: "The house is temporarily unavailable.",
      opens_on_day: "your arrival day",
      opens_on_date: "",
      opens_from: "Available from {date}.",
      opens_arrival: "Available on your arrival day.",
      loading: "Opening the house…",
      months: ["January","February","March","April","May","June","July","August","September","October","November","December"],
    },
  };

  function t(key) {
    const pack = I18N[locale()] || I18N.fr;
    return pack[key] != null ? pack[key] : (I18N.fr[key] != null ? I18N.fr[key] : key);
  }


  let deferredInstallPrompt = null;
  let installBannerDismissed = false;

  function isStandaloneApp() {
    return (
      window.matchMedia("(display-mode: standalone)").matches ||
      window.navigator.standalone === true
    );
  }

  function isIosSafari() {
    const ua = window.navigator.userAgent || "";
    const iOS = /iPad|iPhone|iPod/.test(ua) || (window.navigator.platform === "MacIntel" && window.navigator.maxTouchPoints > 1);
    const webkit = /WebKit/.test(ua);
    const chrome = /CriOS|FxiOS|EdgiOS/.test(ua);
    return iOS && webkit && !chrome;
  }

  function pwaIconBase() {
    return brandInfo().id === "ledbury"
      ? "/usvegliu/static/logo-ledbury"
      : "/usvegliu/static/logo";
  }

  function publishWebManifest() {
    // Real HTTPS URL required — Chrome ignores blob: manifests for install.
    let link = document.getElementById("maison-manifest");
    if (!link) {
      link = document.createElement("link");
      link.id = "maison-manifest";
      link.rel = "manifest";
      document.head.appendChild(link);
    }
    if (link.dataset.blobUrl) {
      URL.revokeObjectURL(link.dataset.blobUrl);
      delete link.dataset.blobUrl;
    }
    const params = new URLSearchParams();
    if (token) params.set("token", token);
    // Exact path the guest opened (keeps /s/<token> or /usvegliu/s/<token>).
    params.set("start", window.location.pathname + (window.location.search || ""));
    params.set("v", String(Date.now()));
    link.setAttribute("href", `/usvegliu/manifest.webmanifest?${params.toString()}`);
  }

  function registerMaisonServiceWorker() {
    if (!("serviceWorker" in navigator)) return;
    if (!window.isSecureContext) return;
    navigator.serviceWorker.register("/usvegliu/sw.js", { scope: "/" }).catch(() => {});
  }

  function setupPwaInstall() {
    publishWebManifest();
    registerMaisonServiceWorker();
    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      deferredInstallPrompt = event;
      render();
    });
    window.addEventListener("appinstalled", () => {
      deferredInstallPrompt = null;
      installBannerDismissed = true;
      render();
    });
  }

  function installBanner() {
    if (isStandaloneApp() || installBannerDismissed || !token) return "";
    if (!window.isSecureContext) return "";
    const canPrompt = Boolean(deferredInstallPrompt);
    const ios = isIosSafari();
    let hint = t("install_hint_manual");
    if (ios) hint = t("install_hint_ios");
    else if (canPrompt) hint = t("install_hint_android");
    const action = canPrompt
      ? `<button type="button" class="install-action" data-act="install-app">${escapeHtml(t("install_app"))}</button>`
      : "";
    return `<aside class="install-banner" role="note">
      <p>${escapeHtml(hint)}</p>
      <div class="install-actions">
        ${action}
        <button type="button" class="install-dismiss" data-act="install-dismiss">${escapeHtml(t("install_dismiss"))}</button>
      </div>
    </aside>`;
  }

  async function promptInstallApp() {
    if (!deferredInstallPrompt) return;
    const prompt = deferredInstallPrompt;
    deferredInstallPrompt = null;
    try {
      await prompt.prompt();
      await prompt.userChoice;
    } catch (_err) {
      /* user dismissed */
    }
    render();
  }

  function applyBrandChrome() {
    const brand = brandInfo();
    document.documentElement.dataset.theme = brand.id;
    document.body.dataset.theme = brand.id;
    document.documentElement.lang = locale();
    document.title = brand.name;
    const themeMeta = document.querySelector('meta[name="theme-color"]');
    if (themeMeta) themeMeta.setAttribute("content", brand.themeColor);
    const appTitle = document.querySelector('meta[name="apple-mobile-web-app-title"]');
    if (appTitle) appTitle.setAttribute("content", brand.name);
    const appName = document.querySelector('meta[name="application-name"]');
    if (appName) appName.setAttribute("content", brand.name);
    const iconHref =
      brand.id === "ledbury"
        ? "/usvegliu/static/logo-ledbury.png"
        : brand.logo;
    const touchHref =
      brand.id === "ledbury"
        ? "/usvegliu/static/logo-ledbury-180.png"
        : brand.logo;
    const icon = document.querySelector('link[rel="icon"]');
    if (icon && !String(icon.getAttribute("href") || "").includes(iconHref)) {
      icon.setAttribute("href", `${iconHref}?v=${Date.now()}`);
    }
    const touch = document.querySelector('link[rel="apple-touch-icon"]');
    if (touch && !String(touch.getAttribute("href") || "").includes(touchHref)) {
      touch.setAttribute("href", `${touchHref}?v=${Date.now()}`);
      touch.setAttribute("sizes", "180x180");
    }
    publishWebManifest();
  }

  function brandBar(withBack) {
    const brand = brandInfo();
    // Empty alt — iOS WebKit flashes alt text when <img> is recreated via innerHTML.
    return `<header class="brand${withBack ? " brand-room" : ""}" aria-label="${escapeAttr(brand.name)}">
      ${withBack ? backArrow() : ""}
      <img class="brand-logo" src="${escapeHtml(brand.banner)}" alt="" draggable="false" />
    </header>`;
  }

  function dockEl() {
    return root.querySelector(".dock") || document.body.querySelector(":scope > nav.dock");
  }

  function syncDock() {
    const dock = dockEl();
    if (!dock) return;
    dock.querySelectorAll(".dock-item").forEach((btn) => {
      const on = btn.getAttribute("data-id") === screen;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-current", on ? "page" : "false");
    });
    pinDockFlush();
  }

  function readSafeAreaBottom() {
    const probe = document.createElement("div");
    probe.setAttribute("aria-hidden", "true");
    probe.style.cssText =
      "position:fixed;left:0;bottom:0;width:0;height:env(safe-area-inset-bottom,0px);visibility:hidden;pointer-events:none;";
    document.body.appendChild(probe);
    const value = probe.getBoundingClientRect().height || 0;
    probe.remove();
    return value;
  }

  function pinDockFlush() {
    const dock = dockEl();
    if (!dock) return;
    if (window.matchMedia("(min-width: 700px)").matches) {
      // Desktop: keep the dock in the shell under the brand.
      const shell = root.querySelector(".shell");
      const stage = root.querySelector("main.stage");
      if (shell && stage && dock.parentElement !== shell) {
        shell.insertBefore(dock, stage);
      }
      dock.style.cssText = "";
      return;
    }
    // Mobile: dock on <body>, flush to the real screen bottom.
    if (dock.parentElement !== document.body) {
      document.body.appendChild(dock);
    }
    dock.style.position = "fixed";
    dock.style.left = "0px";
    dock.style.right = "0px";
    dock.style.width = "100%";
    dock.style.margin = "0px";
    dock.style.top = "auto";
    dock.style.bottom = "0px";
    // Cap safe-area padding — some iOS builds report an oversized inset.
    const sab = Math.min(40, Math.max(0, readSafeAreaBottom()));
    dock.style.paddingBottom = `${Math.max(8, sab)}px`;

    window.requestAnimationFrame(() => {
      const live = dockEl();
      if (!live || window.matchMedia("(min-width: 700px)").matches) return;
      const rect = live.getBoundingClientRect();
      let viewBottom = window.innerHeight;
      if (window.visualViewport) {
        viewBottom = Math.max(
          viewBottom,
          window.visualViewport.offsetTop + window.visualViewport.height
        );
      }
      viewBottom = Math.max(viewBottom, document.documentElement.clientHeight || 0);
      let gap = viewBottom - rect.bottom;
      // iOS PWA: layout viewport can be shorter than the screen (~50–70px).
      if (window.screen && screen.height) {
        const shortfall = screen.height - viewBottom;
        if (shortfall > 2 && shortfall < 100) gap = Math.max(gap, shortfall);
      }
      if (gap > 2 && gap < 120) {
        live.style.bottom = `${-Math.round(gap)}px`;
      } else {
        live.style.bottom = "0px";
      }
    });
  }

  function takeBrandLogo() {
    const logo = root.querySelector("img.brand-logo");
    if (!logo) return null;
    logo.remove();
    return logo;
  }

  function restoreBrandLogo(previous) {
    if (!previous) return;
    const next = root.querySelector("img.brand-logo");
    if (next) {
      next.replaceWith(previous);
      return;
    }
    const header = root.querySelector(".brand");
    if (header) header.appendChild(previous);
  }

  function syncBrandMode(withBack) {
    const header = root.querySelector(".brand");
    if (!header) return false;
    header.classList.toggle("brand-room", withBack);
    const back = header.querySelector(".back");
    if (withBack && !back) {
      header.insertAdjacentHTML("afterbegin", backArrow());
      bind(header);
    } else if (!withBack && back) {
      back.remove();
    }
    return true;
  }

  function stageHtml(withBack) {
    if (withBack) {
      if (screen === "tv-remote") {
        const tv = ((state && state.tvs) || []).find((item) => item.entity_id === tvId);
        if (!tv) return null;
        return tvRemoteView(tv);
      }
      const room = (state.climates || []).find((item) => item.entity_id === roomId);
      if (!room) return null;
      return `${pageHead(room.name, modeLabel())}${dialView(room)}`;
    }
    return pageView();
  }

  function welcomeHead() {
    const guest = String((state && state.guest) || "").trim();
    const dates = state && state.preview
      ? t("preview_stay")
      : formatStayDates(state && state.check_in, state && state.check_out);
    const demo = Boolean(state && state.demo);
    const meta = dates || demo
      ? `<p class="stay-dates">${dates ? `<span>${escapeHtml(dates)}</span>` : ""}${
          demo ? `<span class="demo-flag">${escapeHtml(t("demo"))}</span>` : ""
        }</p>`
      : "";
    return `<div class="hero">
      <p class="kicker">${greeting()}</p>
      <h1 class="welcome">${guest ? escapeHtml(guest) : t("welcome")}</h1>
      ${meta}
    </div>`;
  }

  function pageHead(title, kicker) {
    return `<div class="hero hero-page">
      ${kicker ? `<p class="kicker">${escapeHtml(kicker)}</p>` : ""}
      <h1 class="welcome">${escapeHtml(title)}</h1>
    </div>`;
  }

  function copyText(text) {
    if (!text) return;
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).catch(() => copyFallback(text));
      return;
    }
    copyFallback(text);
  }

  function copyFallback(text) {
    const el = document.createElement("textarea");
    el.value = text;
    el.setAttribute("readonly", "");
    el.style.position = "fixed";
    el.style.left = "-9999px";
    document.body.appendChild(el);
    el.select();
    try {
      document.execCommand("copy");
    } catch (err) {
      /* ignore */
    }
    document.body.removeChild(el);
  }

  let copiedKey = "";
  let copiedTimer = null;

  function markCopied(key) {
    copiedKey = key;
    if (copiedTimer) clearTimeout(copiedTimer);
    copiedTimer = setTimeout(() => {
      copiedKey = "";
      render();
    }, 1600);
    render();
  }

  function infoRow(label, value, copyable, key) {
    const done = copyable && copiedKey === key;
    return `<div class="info-row">
      <div class="info-copy">
        <div class="info-label">${escapeHtml(label)}</div>
        <div class="info-value">${escapeHtml(value)}</div>
      </div>
      ${
        copyable
          ? `<button class="copy-btn${done ? " done" : ""}" type="button" data-act="copy" data-copy="${escapeAttr(value)}" data-id="${escapeAttr(key)}" aria-label="${escapeAttr(t("copy"))} ${escapeAttr(label)}">${done ? escapeHtml(t("copied")) : escapeHtml(t("copy"))}</button>`
          : ""
      }
    </div>`;
  }

  function safeQrSvg(raw) {
    const text = String(raw || "").trim();
    if (!text.startsWith("<svg") || text.indexOf("</svg>") === -1) return "";
    if (/<script/i.test(text) || /on[a-z]+=/i.test(text)) return "";
    return text;
  }

  function shareSection() {
    const info = (state && state.informations) || {};
    const url = stayShareUrl();
    const qr = safeQrSvg(info.qr_svg);
    if (!url && !qr) return "";
    return `<section class="sheet info-sheet share-sheet">
      <div class="info-label">${escapeHtml(t("share_app"))}</div>
      ${qr ? `<div class="qr-frame" aria-label="${escapeAttr(t("share_qr"))}">${qr}</div>` : ""}
      <p class="share-hint">${escapeHtml(t("share_hint"))}</p>
      ${url ? infoRow(t("share_link"), url, true, "lien") : ""}
    </section>`;
  }

  function infoSection() {
    const info = (state && state.informations) || {};
    const ssid = String(info.wifi_ssid || "").trim();
    const revoked = Boolean(info.voucher_revoked);
    const code = revoked ? "" : String(info.voucher_code || "").trim();
    const rows = [];
    if (ssid) rows.push(infoRow(t("wifi_network"), ssid, true, "ssid"));
    if (revoked) rows.push(infoRow(t("wifi_code"), t("revoked"), false, "code"));
    else if (code) rows.push(infoRow(t("wifi_code"), code, true, "code"));
    const nukiRevoked = Boolean(info.nuki_revoked);
    const nuki = nukiRevoked ? "" : String(info.nuki_code || "").trim();
    if (nukiRevoked) rows.push(infoRow(t("door_code"), t("revoked"), false, "nuki"));
    else if (nuki) rows.push(infoRow(t("door_code"), nuki, true, "nuki"));
    const wifi = rows.length ? `<section class="sheet info-sheet">${rows.join("")}</section>` : "";
    const share = shareSection();
    if (!wifi && !share) return "";
    return `${wifi}${share}`;
  }

  function weatherGlyph(kind) {
    const marks = {
      sun: '<circle cx="48" cy="48" r="14" fill="none" stroke="currentColor" stroke-width="2.2"/><g stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M48 12 V22"/><path d="M48 74 V84"/><path d="M12 48 H22"/><path d="M74 48 H84"/><path d="M22.4 22.4 L29.5 29.5"/><path d="M66.5 66.5 L73.6 73.6"/><path d="M73.6 22.4 L66.5 29.5"/><path d="M29.5 66.5 L22.4 73.6"/></g>',
      sun_cloud:
        '<circle cx="36" cy="34" r="11" fill="none" stroke="currentColor" stroke-width="2"/><g stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M36 14 V20"/><path d="M18 34 H24"/><path d="M22.2 20.2 L26.4 24.4"/><path d="M49.8 20.2 L45.6 24.4"/></g><path d="M28 62 H70 C78 62 82 54 76 48 C80 36 64 30 58 40 C50 28 34 34 36 48 C28 48 24 56 28 62 Z" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"/>',
      cloud:
        '<path d="M24 64 H72 C82 64 86 54 80 48 C84 34 66 26 58 38 C50 24 30 30 32 46 C22 46 16 56 24 64 Z" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"/>',
      fog: '<path d="M24 46 H72 C82 46 86 36 80 30 C84 16 66 8 58 20 C50 6 30 12 32 28 C22 28 16 38 24 46 Z" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"/><g stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M22 60 H74"/><path d="M28 72 H68"/></g>',
      drizzle:
        '<path d="M24 48 H72 C82 48 86 38 80 32 C84 18 66 10 58 22 C50 8 30 14 32 30 C22 30 16 40 24 48 Z" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"/><g stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M36 62 V68"/><path d="M48 64 V70"/><path d="M60 62 V68"/></g>',
      rain: '<path d="M24 46 H72 C82 46 86 36 80 30 C84 16 66 8 58 20 C50 6 30 12 32 28 C22 28 16 38 24 46 Z" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"/><g stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M34 58 L28 76"/><path d="M48 60 L42 78"/><path d="M62 58 L56 76"/></g>',
      snow: '<path d="M24 44 H72 C82 44 86 34 80 28 C84 14 66 6 58 18 C50 4 30 10 32 26 C22 26 16 36 24 44 Z" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"/><g stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M36 58 V74"/><path d="M30 64 H42"/><path d="M32 60 L40 72"/><path d="M40 60 L32 72"/><path d="M60 58 V74"/><path d="M54 64 H66"/></g>',
      storm:
        '<path d="M24 42 H70 C80 42 84 32 78 26 C82 12 64 6 56 16 C48 4 30 10 32 24 C22 24 16 34 24 42 Z" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"/><path d="M50 46 L38 64 H50 L42 82 L66 58 H52 Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>',
    };
    return `<svg class="weather-mark" width="96" height="96" viewBox="0 0 96 96" aria-hidden="true">${marks[kind] || marks.cloud}</svg>`;
  }

  function weatherCard() {
    const weather = state && state.weather;
    if (!weather || weather.temperature === undefined || weather.temperature === null) {
      return "";
    }
    const high = weather.high === null || weather.high === undefined ? "" : `${weather.high}°`;
    const low = weather.low === null || weather.low === undefined ? "" : `${weather.low}°`;
    const range = low && high ? `${low} — ${high}` : high || low;
    const wind =
      weather.wind === null || weather.wind === undefined
        ? ""
        : `${t("wind")} ${weather.wind} km/h`;
    const meta = [range, wind].filter(Boolean).join(" · ");
    const place = brandInfo().place;
    return `<section class="weather" aria-label="${escapeAttr(t("weather_at"))} ${escapeAttr(place)}">
      <div class="weather-icon">${weatherGlyph(weather.icon || "cloud")}</div>
      <div class="weather-copy">
        <p class="weather-place">${escapeHtml(place || weather.place || "")}</p>
        <p class="weather-label">${escapeHtml(weather.label || "")}</p>
        <p class="weather-temp">${escapeHtml(String(weather.temperature))}°</p>
        ${meta ? `<p class="weather-range">${escapeHtml(meta)}</p>` : ""}
      </div>
    </section>`;
  }

  function outdoorChip() {
    const outdoor = metricByKind("outdoor");
    if (!outdoor) return "";
    return `<aside class="outdoor-chip" aria-label="${escapeAttr(t("outdoor_temp"))}">
      <span class="outdoor-value">${escapeHtml(formatTemp(outdoor.value))}°</span>
      <span class="outdoor-label">${escapeHtml(t("outdoor"))}</span>
    </aside>`;
  }

  function poolGlyph() {
    return `<svg class="pool-mark" width="72" height="72" viewBox="0 0 72 72" aria-hidden="true">
      <path d="M10 44 C18 38 26 38 34 44 C42 50 50 50 58 44 C61 42 64 41 66 42" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
      <path d="M10 32 C18 26 26 26 34 32 C42 38 50 38 58 32 C61 30 64 29 66 30" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
      <path d="M28 16 C31 11 36 10 40 13 C44 16 45 22 42 26" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
    </svg>`;
  }

  function carGlyph(item) {
    const plugged = chargerIsPlugged(item);
    const post = plugged
      ? `<path d="M8 56 V18 H20 V24 H14 V56" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
         <path d="M20 22 C28 22 26 34 24 40" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>`
      : "";
    return `<svg class="car-mark" width="96" height="64" viewBox="0 0 96 64" aria-hidden="true">
      ${post}
      <path d="M24 40 C24 36 26 34 30 32 L36 22 C38 18 42 17 48 17 H68 C74 17 78 22 82 32 L90 34 V46 H82 A8 8 0 0 1 66 46 H50 A8 8 0 0 1 34 46 H24 Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>
      <path d="M38 32 L44 21 H66 L76 32" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/>
      <circle cx="41" cy="47" r="7" fill="none" stroke="currentColor" stroke-width="2"/>
      <circle cx="74" cy="47" r="7" fill="none" stroke="currentColor" stroke-width="2"/>
      <circle cx="41" cy="47" r="2.2" fill="none" stroke="currentColor" stroke-width="1.5"/>
      <circle cx="74" cy="47" r="2.2" fill="none" stroke="currentColor" stroke-width="1.5"/>
    </svg>`;
  }

  function accessGlyph(kind, item) {
    const locked = Boolean(item && item.locked);
    const open = Boolean(item && item.open);
    const ringing = Boolean(item && (item.ringing || item.state === "ringing"));
    const armed =
      item &&
      (item.state === "armed" || item.state === "pending" || item.state === "triggered");
    const marks = {
      lock: locked
        ? `<path d="M8 11.2 V8.1 a4 4 0 0 1 8 0 v3.1" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>
           <rect x="6.4" y="11" width="11.2" height="8.8" rx="1.8" fill="none" stroke="currentColor" stroke-width="1.4"/>
           <circle cx="12" cy="15.4" r="1.05" fill="currentColor"/>`
        : `<path d="M8 11.2 V8.1 a4 4 0 0 1 6.8-2.8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>
           <rect x="6.4" y="11" width="11.2" height="8.8" rx="1.8" fill="none" stroke="currentColor" stroke-width="1.4"/>
           <circle cx="12" cy="15.4" r="1.05" fill="none" stroke="currentColor" stroke-width="1.4"/>`,
      garage: open
        ? `<path d="M4.2 11.2 L12 4.6 L19.8 11.2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round"/>
           <path d="M6.4 11.2 V20 H17.6 V11.2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>
           <path d="M6.4 13.2 H17.6" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>`
        : `<path d="M4.2 11.2 L12 4.6 L19.8 11.2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round"/>
           <path d="M6.4 11.2 V20 H17.6 V11.2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>
           <path d="M6.4 14.2 H17.6 M6.4 17.2 H17.6" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>`,
      gate: open
        ? `<path d="M5 20 V8 M19 20 V8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>
           <path d="M5 8 C5 4.4 19 4.4 19 8" fill="none" stroke="currentColor" stroke-width="1.4"/>
           <path d="M5 8 L8.5 20 M19 8 L15.5 20" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>`
        : `<path d="M5 20 V8 M19 20 V8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>
           <path d="M5 8 C5 4.4 19 4.4 19 8" fill="none" stroke="currentColor" stroke-width="1.4"/>
           <path d="M12 8 V20 M5 13.5 H19" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>`,
      shutter: open
        ? `<rect x="6" y="4.2" width="12" height="15.6" rx="1.4" fill="none" stroke="currentColor" stroke-width="1.4"/>
           <path d="M6 8.2 H18" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>
           <path d="M12 8.2 V19.8" fill="none" stroke="currentColor" stroke-width="1.4"/>`
        : `<rect x="6" y="4.2" width="12" height="15.6" rx="1.4" fill="none" stroke="currentColor" stroke-width="1.4"/>
           <path d="M6 8.2 H18 M6 12 H18 M6 15.8 H18" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>`,
      alarm: armed
        ? `<path class="alarm-shield" d="M12 3.4 L19.2 6.4 V12.4 C19.2 16.6 15.8 19.6 12 20.6 C8.2 19.6 4.8 16.6 4.8 12.4 V6.4 Z" fill="currentColor" fill-opacity="0.22" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>
           <circle class="alarm-armed-dot" cx="12" cy="12.2" r="2.2" fill="currentColor"/>`
        : `<path d="M12 3.4 L19.2 6.4 V12.4 C19.2 16.6 15.8 19.6 12 20.6 C8.2 19.6 4.8 16.6 4.8 12.4 V6.4 Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>`,
      doorbell: `<path d="M7.6 10.4 C7.6 7.2 9.5 5.2 12 5.2 C14.5 5.2 16.4 7.2 16.4 10.4 V13.6 L18 16 H6 L7.6 13.6 Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>
        <path d="M10.2 16.2 C10.2 17.6 13.8 17.6 13.8 16.2" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>
        ${
          ringing
            ? `<path d="M18.4 8.4 C19.6 9.8 19.6 12.8 18.4 14.2 M20.2 7.2 C22 9.2 22 13.4 20.2 15.4" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/>`
            : ""
        }`,
    };
    return `<svg class="access-mark" width="32" height="32" viewBox="0 0 24 24" aria-hidden="true">${marks[kind] || ""}</svg>`;
  }

  function chargerLevel(item) {
    const level = Number(item && item.level);
    if (!Number.isFinite(level) || level < 0 || level > 100) return "";
    return `${Math.round(level)} %`;
  }

  function chargerStatus(item) {
    let text = t("free");
    if (item.state === "charging") text = t("charging");
    else if (item.state === "finished") text = t("charge_done");
    else if (item.state === "plugged") text = t("plugged");
    else if (item.state === "fault") text = t("fault");
    const level = chargerLevel(item);
    return level ? `${text} · ${level}` : text;
  }

  function chargerIsPlugged(item) {
    return (
      item.state === "charging" ||
      item.state === "plugged" ||
      item.state === "finished"
    );
  }

  function doorbellStatus(item) {
    return item.ringing || item.state === "ringing" ? t("someone_ringing") : t("waiting");
  }

  let snapshotStamp = Date.now();
  let snapshotTimer = null;
  let visioOpen = false;
  let visioDismissed = false;

  function snapshotSrc(entityId) {
    return (
      `/api/usvegliu/guest/snapshot?entity_id=${encodeURIComponent(entityId)}` +
      `&token=${encodeURIComponent(token)}&t=${snapshotStamp}`
    );
  }

  function anyRinging() {
    return ((state && state.doorbells) || []).some(
      (item) => item.ringing || item.state === "ringing"
    );
  }

  function scheduleSnapshotRefresh() {
    if (snapshotTimer) {
      clearInterval(snapshotTimer);
      snapshotTimer = null;
    }
    if (!visioOpen || !((state && state.cameras) || []).length) return;
    snapshotTimer = setInterval(() => {
      snapshotStamp = Date.now();
      render();
    }, 4000);
  }

  function gateTarget() {
    const gates = (state && state.gates) || [];
    const garages = (state && state.garages) || [];
    return gates[0] || garages[0] || null;
  }

  function visioPopup() {
    if (!visioOpen) return "";
    const cam = ((state && state.cameras) || [])[0];
    const gate = gateTarget();
    const photo = cam
      ? `<div class="visio-frame">
          <img alt="${escapeAttr(cam.name)}" src="${escapeAttr(snapshotSrc(cam.entity_id))}" />
        </div>`
      : "";
    const openBtn = gate
      ? `<button class="access-action filled visio-open${cam ? "" : " solo"}" type="button" data-act="visio-open" data-id="${escapeAttr(gate.entity_id)}" data-cmd="open">${escapeHtml(t("open_gate"))}</button>`
      : "";
    return `<aside class="visio-pop" role="dialog" aria-modal="true" aria-label="${escapeAttr(t("intercom"))}">
      <div class="visio-pop-card">
        <p class="visio-pop-kicker">${escapeHtml(t("someone_ringing"))}</p>
        <div class="visio-pop-row">${photo}${openBtn}</div>
        <button class="visio-pop-close" type="button" data-act="visio-close">${escapeHtml(t("close"))}</button>
      </div>
    </aside>`;
  }

  function alarmConfirmPopup() {
    if (!alarmConfirm) return "";
    const alarm = ((state && state.alarms) || []).find(
      (item) => item.entity_id === alarmConfirm.id
    );
    if (!alarm) return "";
    const arming = alarmConfirm.cmd === "arm";
    return `<aside class="confirm-pop" role="dialog" aria-modal="true" aria-label="${escapeAttr(t("alarm"))}">
      <div class="confirm-pop-card">
        <p class="confirm-pop-kicker">${escapeHtml(alarm.name || t("alarm"))}</p>
        <h2 class="confirm-pop-title">${escapeHtml(arming ? t("confirm_arm") : t("confirm_disarm"))}</h2>
        <p class="confirm-pop-text">${escapeHtml(arming ? t("confirm_arm_hint") : t("confirm_disarm_hint"))}</p>
        <div class="confirm-pop-actions">
          <button class="confirm-pop-cancel" type="button" data-act="alarm-cancel">${escapeHtml(t("cancel"))}</button>
          <button class="confirm-pop-go${arming ? "" : " danger"}" type="button" data-act="alarm-confirm" data-id="${escapeAttr(alarm.entity_id)}" data-cmd="${escapeAttr(alarmConfirm.cmd)}">${escapeHtml(arming ? t("arm") : t("disarm"))}</button>
        </div>
      </div>
    </aside>`;
  }

  function alarmTone(alarm) {
    if (alarm.state === "triggered") return "triggered";
    if (alarm.state === "pending") return "pending";
    if (alarm.state === "armed") return "armed";
    return "disarmed";
  }

  function alarmHomeCards() {
    const alarms = (state && state.alarms) || [];
    if (!alarms.length) return "";
    return alarms
      .map((alarm) => {
        const tone = alarmTone(alarm);
        return `<section class="status-sheet alarm-sheet ${tone}" aria-label="${escapeAttr(t("home_alarm"))}">
        ${accessGlyph("alarm", alarm)}
        <div class="charger-copy">
          <div class="status-name">${escapeHtml(t("home_alarm"))}</div>
          <div class="status-value">${escapeHtml(alarmStatus(alarm))}</div>
        </div>
      </section>`;
      })
      .join("");
  }

  function statusCards() {
    const chargers = ((state && state.chargers) || []).filter(chargerIsPlugged);
    const chargerCards = chargers
      .map(
        (item) => `<section class="status-sheet charger-sheet${item.state === "charging" ? " live" : ""}">
        ${carGlyph(item)}
        <div class="charger-copy">
          <div class="status-label">${escapeHtml(t("vehicle"))}</div>
          <div class="status-name">${escapeHtml(item.name)}</div>
          <div class="status-value">${escapeHtml(chargerStatus(item))}</div>
        </div>
      </section>`
      )
      .join("");
    return `${alarmHomeCards()}${chargerCards}`;
  }

  function lampGlyph(on) {
    const rays = on
      ? `<g stroke="currentColor" stroke-width="1.4" stroke-linecap="round">
          <path d="M12 1.8 V3.8"/>
          <path d="M4.2 5.8 L5.8 7.4"/>
          <path d="M19.8 5.8 L18.2 7.4"/>
        </g>`
      : "";
    return `<svg class="lamp-mark" width="28" height="28" viewBox="0 0 24 24" aria-hidden="true">
      ${rays}
      <path d="M12 4.4 a5.2 5.2 0 0 1 3 9.4 V16.2 H9 V13.8 A5.2 5.2 0 0 1 12 4.4 Z" fill="${on ? "currentColor" : "none"}" fill-opacity="${on ? "0.2" : "0"}" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>
      <path d="M9.4 18.4 H14.6" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>
      <path d="M10.2 20.6 H13.8" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>
    </svg>`;
  }

  function lightBrightnessPct(light) {
    if (!light) return null;
    if (light.brightness_pct != null && light.brightness_pct !== "") {
      const pct = Number(light.brightness_pct);
      if (Number.isFinite(pct)) return Math.max(0, Math.min(100, Math.round(pct)));
    }
    if (light.brightness == null || light.brightness === "") return null;
    const raw = Number(light.brightness);
    if (!Number.isFinite(raw)) return null;
    return Math.max(0, Math.min(100, Math.round((raw / 255) * 100)));
  }

  function lightIsDimmable(light) {
    if (light && light.dimmable === false) return false;
    return lightBrightnessPct(light) != null || light.dimmable === true;
  }

  function lightDimFillWidth(pct) {
    const value = Math.max(0, Math.min(100, Number(pct) || 0));
    // On + min → fill reaches ~start of the name; 100% → full row.
    return 8 + value * 0.92;
  }

  function lightRow(light, act) {
    const on = Boolean(light.on);
    const dimmable = lightIsDimmable(light);
    const pct = lightBrightnessPct(light);
    const shown = on && dimmable ? Math.max(0, pct == null ? 100 : pct) : 0;
    const fill = on && dimmable ? lightDimFillWidth(shown) : 0;
    const listKey = act === "pool-light" ? "pool_lights" : "lights";
    return `<div class="row light-row${on ? " on" : ""}${dimmable ? " dimmable" : ""}" data-light-id="${escapeAttr(light.entity_id)}" data-light-list="${escapeAttr(listKey)}" data-brightness="${pct == null ? "" : String(pct)}" aria-pressed="${on}">
      ${dimmable ? `<span class="light-dim-fill" style="width:${fill}%" aria-hidden="true"></span>` : ""}
      <span class="light-name">${escapeHtml(light.name)}</span>
      <button class="lamp${on ? " on" : " off"}" type="button" data-act="${escapeAttr(act)}" data-id="${escapeAttr(light.entity_id)}" aria-label="${on ? escapeAttr(t("light_on")) : escapeAttr(t("light_off"))}">${lampGlyph(on)}</button>
    </div>`;
  }

  function poolLights() {
    const lights = (state && state.pool_lights) || [];
    if (!lights.length) return "";
    return `<div class="light-list pool-lights">${lights
      .map((light) => lightRow(light, "pool-light"))
      .join("")}</div>`;
  }

  function poolSection() {
    const water = metricByKind("pool_temp");
    const ph = metricByKind("pool_ph");
    const lights = poolLights();
    if (!water && !ph && !lights) return "";
    const temp = water
      ? `<div class="pool-temp">
          <div class="metric-value">${escapeHtml(formatTemp(water.value))}°</div>
          <div class="metric-label">${escapeHtml(t("water"))}</div>
        </div>`
      : "";
    const hero = water || ph
      ? `<section class="pool-sheet">
      <div class="pool-hero">${poolGlyph()}${temp}</div>
      ${
        ph
          ? `<div class="pool-ph"><span class="metric-label">pH</span><span class="metric-value">${escapeHtml(formatTemp(ph.value))}</span></div>`
          : ""
      }
    </section>`
      : "";
    return `${hero}${lights}`;
  }

  function modeSwitch() {
    return `<div class="segment" role="tablist">
      <button type="button" data-act="mode" data-id="reglage" class="${listMode === "reglage" ? "on" : ""}">${escapeHtml(t("adjust"))}</button>
      <button type="button" data-act="mode" data-id="pieces" class="${listMode === "pieces" ? "on" : ""}">${escapeHtml(t("overview"))}</button>
    </div>`;
  }

  function piecesView() {
    const rooms = (state && state.climates) || [];
    if (!rooms.length) return "";
    return `<div class="climate-list">${rooms
      .map(
        (room) => `<button class="room-card${activityClass(room)}" type="button" data-act="open" data-id="${escapeAttr(room.entity_id)}">
        <span class="room-card-name">${escapeHtml(room.name)}</span>
        <span class="room-card-temp${room.on ? "" : " off"}">${room.on ? `${formatTemp(room.measured)}°` : escapeHtml(t("off"))}</span>
      </button>`
      )
      .join("")}</div>`;
  }

  function adjustView() {
    const rooms = (state && state.climates) || [];
    if (!rooms.length) return "";
    return `<div class="climate-list">${rooms
      .map((room) => {
        const dim = room.on ? "" : " muted";
        return `<div class="adjust${activityClass(room)}">
          <div class="adjust-top">
            <button class="name${dim}" type="button" data-act="open" data-id="${escapeAttr(room.entity_id)}">${escapeHtml(room.name)}</button>
            <span class="measured${dim}">${formatTemp(room.measured)}°</span>
          </div>
          <div class="adjust-controls">
            <button class="power ${room.on ? "on" : ""}" type="button" data-act="on" data-id="${escapeAttr(room.entity_id)}" aria-label="${room.on ? escapeAttr(t("turn_off")) : escapeAttr(t("turn_on"))}">${powerGlyph(14)}</button>
            ${
              roomHasFan(room)
                ? `<button class="fan-chip" type="button" data-act="fan" data-id="${escapeAttr(room.entity_id)}" ${room.on ? "" : "disabled"} aria-label="${escapeAttr(t("fan"))}">${windGlyph(18)}<span>${room.fan || 2}</span></button>`
                : ""
            }
            <div class="setpoint">
              <button class="chevron" type="button" data-act="minus" data-id="${escapeAttr(room.entity_id)}" ${room.on ? "" : "disabled"} aria-label="${escapeAttr(t("less"))}">
                <svg width="10" height="16" viewBox="0 0 10 16"><path d="M8 1 L2 8 L8 15" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg>
              </button>
              <span class="${dim}">${formatTemp(room.setpoint)}°</span>
              <button class="chevron" type="button" data-act="plus" data-id="${escapeAttr(room.entity_id)}" ${room.on ? "" : "disabled"} aria-label="${escapeAttr(t("more"))}">
                <svg width="10" height="16" viewBox="0 0 10 16"><path d="M2 1 L8 8 L2 15" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg>
              </button>
            </div>
          </div>
        </div>`;
      })
      .join("")}</div>`;
  }

  function polar(cx, cy, r, angle) {
    const rad = ((angle - 90) * Math.PI) / 180;
    return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
  }

  function arcPath(cx, cy, r, start, sweep) {
    const a = polar(cx, cy, r, start);
    const b = polar(cx, cy, r, start + sweep);
    const large = sweep > 180 ? 1 : 0;
    return `M ${a.x} ${a.y} A ${r} ${r} 0 ${large} 1 ${b.x} ${b.y}`;
  }

  function dialView(room) {
    const min = room.min || 16;
    const max = room.max || 28;
    const setpoint = Number(room.setpoint);
    const progress = Number.isFinite(setpoint) ? (setpoint - min) / (max - min) : 0.5;
    const sweep = 42 + Math.max(0, Math.min(1, progress)) * 118;
    const activity = activityClass(room);
    return `<div class="dial-wrap${activity}">
      <svg width="268" height="268" viewBox="0 0 268 268">
        <circle cx="134" cy="134" r="122" fill="none" stroke="rgba(43,36,28,0.12)" stroke-width="1.5"/>
        ${
          room.on
            ? `<path class="progress" d="${arcPath(134, 134, 122, -8, sweep)}" fill="none" stroke-width="7" stroke-linecap="round"/>`
            : ""
        }
      </svg>
      <div class="dial-center ${room.on ? "" : "off"}">
        <div class="dial-temp">${formatTemp(room.setpoint)}°</div>
        <div class="dial-hint">${room.on ? `${escapeHtml(t("it_is"))} ${formatTemp(room.measured)}°` : escapeHtml(t("off"))}</div>
      </div>
    </div>
    <div class="circles">
      <button class="circle" type="button" data-act="minus" data-id="${escapeAttr(room.entity_id)}" ${room.on ? "" : "disabled"} aria-label="${escapeAttr(t("less"))}">−</button>
      <button class="circle ${room.on ? "filled" : ""}" type="button" data-act="on" data-id="${escapeAttr(room.entity_id)}" aria-label="${room.on ? escapeAttr(t("turn_off")) : escapeAttr(t("turn_on"))}">${powerGlyph(20)}</button>
      <button class="circle" type="button" data-act="plus" data-id="${escapeAttr(room.entity_id)}" ${room.on ? "" : "disabled"} aria-label="${escapeAttr(t("more"))}">+</button>
    </div>
    ${
      roomHasFan(room)
        ? `<div class="fan-line">
      <span class="label">${windGlyph(20)} ${escapeHtml(t("air"))}</span>
      <div class="fan-row">
        ${[1, 2, 3]
          .map((n) => {
            const labels = { 1: t("soft"), 2: t("medium"), 3: t("strong") };
            return `<button type="button" data-act="fan-set" data-id="${escapeAttr(room.entity_id)}" data-fan="${n}" class="${room.fan === n ? "on" : ""}" ${room.on ? "" : "disabled"}>${labels[n]}</button>`;
          })
          .join("")}
      </div>
    </div>`
        : ""
    }`;
  }

  function climateSection() {
    const rooms = (state && state.climates) || [];
    if (!rooms.length) return "";
    return `${modeSwitch()}${listMode === "pieces" ? piecesView() : adjustView()}`;
  }

  function groupLightsByRoom(lights) {
    const order = [];
    const buckets = {};
    lights.forEach((light) => {
      const room = String((light && light.group) || "").trim() || t("other_room");
      if (!buckets[room]) {
        buckets[room] = [];
        order.push(room);
      }
      buckets[room].push(light);
    });
    // Keep named rooms first; push the fallback bucket last.
    const other = t("other_room");
    order.sort((a, b) => {
      if (a === other && b !== other) return 1;
      if (b === other && a !== other) return -1;
      return a.localeCompare(b, locale() === "en" ? "en" : "fr", { sensitivity: "base" });
    });
    return order.map((room) => ({ room, lights: buckets[room] }));
  }

  function lightsOnNow() {
    return ((state && state.lights) || []).filter((light) => Boolean(light && light.on));
  }

  function lightsOnSection() {
    const lights = (state && state.lights) || [];
    if (!lights.length) return "";
    const onNow = lightsOnNow();
    const cut =
      onNow.length > 0
        ? `<button class="access-action filled lights-cut" type="button" data-act="lights-cut">${escapeHtml(t("lights_all_off"))}</button>`
        : "";
    const body = onNow.length
      ? `<div class="light-list">${onNow
          .map((light) => lightRow(light, "light"))
          .join("")}</div>`
      : `<p class="lights-on-empty">${escapeHtml(t("lights_on_empty"))}</p>`;
    return `${cut}<section class="light-room lights-on-block">
      <p class="light-room-title">${escapeHtml(t("lights_on_section"))}</p>
      ${body}
    </section>`;
  }

  function lightsSection() {
    const lights = (state && state.lights) || [];
    const scenes = (state && state.scenes) || [];
    if (!lights.length && !scenes.length) return "";
    const rooms = groupLightsByRoom(lights);
    const showRoomTitles = rooms.length > 1 || (rooms[0] && rooms[0].room !== t("other_room"));
    const lightBlocks = rooms
      .map((bucket) => {
        const title = showRoomTitles
          ? `<p class="light-room-title">${escapeHtml(bucket.room)}</p>`
          : "";
        return `<section class="light-room">${title}<div class="light-list">${bucket.lights
          .map((light) => lightRow(light, "light"))
          .join("")}</div></section>`;
      })
      .join("");
    const sceneRow = scenes.length
      ? `<section class="light-room scenes-block">
          <p class="light-room-title">${escapeHtml(t("scenes"))}</p>
          <div class="scenes">${scenes
            .map(
              (scene) =>
                `<button type="button" data-act="scene" data-id="${escapeAttr(scene.entity_id)}">${escapeHtml(scene.name)}</button>`
            )
            .join("")}</div>
        </section>`
      : "";
    return `${lightsOnSection()}${sceneRow}${lightBlocks}`;
  }

  function coverStatus(item) {
    if (item.moving) return item.open ? t("opening") : t("closing");
    return item.open ? t("cover_open") : t("cover_closed");
  }

  function coverAction(item) {
    if (item.moving) return { action: "stop", label: t("stop") };
    return item.open
      ? { action: "close", label: t("close") }
      : { action: "open", label: t("open") };
  }

  function accessRow(item, status, action, act, extraClass, kind) {
    return `<div class="access${extraClass || ""}">
      ${accessGlyph(kind, item)}
      <div class="access-copy">
        <div class="access-name">${escapeHtml(item.name)}</div>
        <div class="access-status">${escapeHtml(status)}</div>
      </div>
      <button class="access-action ${action.filled ? "filled" : ""}" type="button" data-act="${escapeAttr(act)}" data-id="${escapeAttr(item.entity_id)}" data-cmd="${escapeAttr(action.cmd)}">${escapeHtml(action.label)}</button>
    </div>`;
  }

  function alarmStatus(alarm) {
    if (alarm.state === "triggered") return t("alarm");
    if (alarm.state === "pending") return t("arming");
    if (alarm.state === "armed") return t("armed");
    return t("disarmed");
  }

  function accessSection() {
    const locks = (state && state.locks) || [];
    const garages = (state && state.garages) || [];
    const gates = (state && state.gates) || [];
    const shutters = (state && state.shutters) || [];
    const alarms = (state && state.alarms) || [];
    const doorbells = (state && state.doorbells) || [];
    const chargers = (state && state.chargers) || [];
    if (
      !locks.length &&
      !garages.length &&
      !gates.length &&
      !alarms.length &&
      !shutters.length &&
      !doorbells.length &&
      !chargers.length
    ) {
      return "";
    }
    const lockRows = locks.map((lock) =>
      accessRow(
        lock,
        lock.locked ? t("locked") : t("unlocked"),
        lock.locked
          ? { label: t("open"), cmd: "unlock", filled: false }
          : { label: t("close"), cmd: "lock", filled: true },
        "lock",
        "",
        "lock"
      )
    );
    const coverRows = [...garages, ...gates].map((item) => {
      const next = coverAction(item);
      const kind = item.kind === "gate" ? "gate" : "garage";
      return accessRow(
        item,
        coverStatus(item),
        { label: next.label, cmd: next.action, filled: item.open },
        "cover",
        "",
        kind
      );
    });
    const shutterBlock = shutters.length
      ? shutters
          .map((item) => {
            const next = coverAction(item);
            return accessRow(
              item,
              coverStatus(item),
              { label: next.label, cmd: next.action, filled: item.open },
              "cover",
              "",
              "shutter"
            );
          })
          .join("")
      : "";
    const alarmRows = alarms.map((alarm) =>
      accessRow(
        alarm,
        alarmStatus(alarm),
        alarm.state === "disarmed"
          ? { label: t("arm"), cmd: "arm", filled: false }
          : { label: t("disarm"), cmd: "disarm", filled: true },
        "alarm",
        ` ${alarmTone(alarm)}`,
        "alarm"
      )
    );
    const doorbellRows = doorbells.map(
      (item) =>
        `<div class="access${item.ringing || item.state === "ringing" ? " ringing" : ""}">
        ${accessGlyph("doorbell", item)}
        <div class="access-copy">
          <div class="access-name">${escapeHtml(item.name)}</div>
          <div class="access-status">${escapeHtml(doorbellStatus(item))}</div>
        </div>
      </div>`
    );
    const chargerRows = chargers.map(
      (item) =>
        `<div class="access charger-access${item.state === "charging" ? " live" : ""}">
        ${carGlyph(item)}
        <div class="access-copy">
          <div class="access-name">${escapeHtml(item.name)}</div>
          <div class="access-status">${escapeHtml(chargerStatus(item))}</div>
        </div>
      </div>`
    );
    return `<div class="access-list">${doorbellRows.join("")}${lockRows.join("")}${coverRows.join("")}${shutterBlock}${alarmRows.join("")}${chargerRows.join("")}</div>`;
  }

  function speakerStatus(item) {
    if (item.state === "playing") return t("sound_playing");
    if (item.state === "paused") return t("sound_paused");
    return t("sound_idle");
  }

  function speakerStatusControl(item) {
    const label = escapeHtml(speakerStatus(item));
    if (item.state === "playing") {
      return `<button class="sound-status" type="button" data-act="sound" data-id="${escapeAttr(item.entity_id)}" data-cmd="pause">${label}</button>`;
    }
    if (item.state === "paused") {
      return `<button class="sound-status" type="button" data-act="sound" data-id="${escapeAttr(item.entity_id)}" data-cmd="play">${label}</button>`;
    }
    return `<span class="sound-status">${label}</span>`;
  }

  function soundArtSrc(item) {
    if (!item || !item.has_artwork || !token) return "";
    return (
      `/api/usvegliu/guest/media-art?entity_id=${encodeURIComponent(item.entity_id)}` +
      `&token=${encodeURIComponent(token)}&v=${encodeURIComponent(item.artwork_id || "")}`
    );
  }

  function soundNowPlaying(item) {
    if (!item || (item.state !== "playing" && item.state !== "paused")) return "";
    const title = String(item.media_title || "").trim();
    const artist = String(item.media_artist || "").trim();
    if (artist && title) return `${artist} — ${title}`;
    return title || artist;
  }

  function speakerIsLive(item) {
    return Boolean(item && (item.state === "playing" || item.state === "paused"));
  }

  function speakerDuration(item) {
    const duration = Number(item && item.media_duration);
    return Number.isFinite(duration) && duration > 0 ? duration : 0;
  }

  function speakerPosition(item) {
    if (!item) return 0;
    let pos = Number(item.media_position);
    if (!Number.isFinite(pos) || pos < 0) pos = 0;
    if (item.state === "playing") {
      const stamped = Number(item.media_position_updated_at);
      if (Number.isFinite(stamped) && stamped > 0) {
        pos += Math.max(0, Date.now() / 1000 - stamped);
      }
    }
    const duration = speakerDuration(item);
    if (duration) pos = Math.min(duration, pos);
    return pos;
  }

  function formatClock(seconds) {
    const total = Math.max(0, Math.floor(Number(seconds) || 0));
    const mins = Math.floor(total / 60);
    const secs = total % 60;
    return `${mins}:${String(secs).padStart(2, "0")}`;
  }

  function soundArtMarkup(item) {
    const art = soundArtSrc(item);
    if (art) {
      return `<img class="sound-art" alt="" src="${escapeAttr(art)}" />`;
    }
    return `<span class="sound-art sound-art-fallback" aria-hidden="true"></span>`;
  }

  function nowPlayingPopup() {
    if (!nowPlayingId) return "";
    const item = ((state && state.speakers) || []).find(
      (row) => row.entity_id === nowPlayingId
    );
    if (!speakerIsLive(item)) return "";
    const now = soundNowPlaying(item) || item.name;
    const duration = speakerDuration(item);
    const position = speakerPosition(item);
    const ratio = duration ? Math.max(0, Math.min(1, position / duration)) : 0;
    const canSeek = Boolean(item.can_seek && duration);
    const seekBlock = duration
      ? `<div class="now-seek${canSeek ? " can-seek" : ""}" data-seek-id="${escapeAttr(item.entity_id)}">
          <div class="now-seek-track" role="${canSeek ? "slider" : "progressbar"}" ${
            canSeek
              ? `tabindex="0" aria-valuemin="0" aria-valuemax="${Math.round(duration)}" aria-valuenow="${Math.round(position)}" aria-label="${escapeAttr(t("sound_now"))}"`
              : `aria-valuemin="0" aria-valuemax="${Math.round(duration)}" aria-valuenow="${Math.round(position)}"`
          }>
            <span class="now-seek-fill" style="width:${(ratio * 100).toFixed(2)}%"></span>
          </div>
          <div class="now-seek-times">
            <span class="now-seek-pos">${escapeHtml(formatClock(position))}</span>
            <span class="now-seek-dur">${escapeHtml(formatClock(duration))}</span>
          </div>
        </div>`
      : "";
    const skips = canSeek
      ? `<div class="now-skips">
          <button class="now-skip" type="button" data-act="sound-seek" data-id="${escapeAttr(item.entity_id)}" data-cmd="back">${escapeHtml(t("sound_seek_back"))}</button>
          <button class="now-skip" type="button" data-act="sound-seek" data-id="${escapeAttr(item.entity_id)}" data-cmd="fwd">${escapeHtml(t("sound_seek_fwd"))}</button>
        </div>`
      : duration
        ? `<p class="now-seek-note">${escapeHtml(t("sound_seek_unavailable"))}</p>`
        : "";
    return `<aside class="now-pop" role="dialog" aria-modal="true" aria-label="${escapeAttr(t("sound_now"))}">
      <div class="now-pop-card">
        <p class="now-pop-kicker">${escapeHtml(item.name)}</p>
        <div class="now-pop-art">${soundArtMarkup(item)}</div>
        <p class="now-pop-title">${escapeHtml(now)}</p>
        ${seekBlock}
        ${skips}
        <button class="now-pop-close" type="button" data-act="sound-now-close">${escapeHtml(t("close"))}</button>
      </div>
    </aside>`;
  }

  function speakerName(entityId) {
    const item = speakerById(entityId);
    return item ? item.name : "";
  }

  function liveSoundMaster() {
    const speakers = (state && state.speakers) || [];
    const playing = speakers.filter((item) => item.state === "playing");
    const source = playing.length
      ? playing
      : speakers.filter((item) => item.state === "paused");
    const masters = [];
    const seen = new Set();
    source.forEach((item) => {
      const masterId = item.group_master || item.entity_id;
      if (seen.has(masterId)) return;
      seen.add(masterId);
      masters.push(speakerById(masterId) || item);
    });
    return masters.length === 1 ? masters[0] : null;
  }

  function idleFormedGroupMaster() {
    const speakers = (state && state.speakers) || [];
    if (speakers.some((item) => item.state === "playing" || item.state === "paused")) {
      return null;
    }
    const masters = speakers.filter(
      (item) =>
        item.group_role === "master" &&
        (item.group_members || []).length > 1 &&
        item.can_group !== false
    );
    return masters.length === 1 ? masters[0] : null;
  }

  function joinSoundMaster() {
    return liveSoundMaster() || idleFormedGroupMaster();
  }

  function soundGroupLine(item) {
    if (!item || item.group_role === "solo" || !item.group_role) return "";
    if (item.group_role === "member") {
      return t("sound_with").replace("{name}", speakerName(item.group_master) || "");
    }
    const others = (item.group_members || [])
      .filter((id) => id !== item.entity_id)
      .map((id) => speakerName(id))
      .filter(Boolean);
    return others.length ? `${t("sound_group")} · ${others.join(", ")}` : "";
  }

  function soundGroupActions(item) {
    if (!item || item.can_group === false) return "";
    const buttons = [];
    if (item.group_role === "member" || item.group_role === "master") {
      buttons.push(
        `<button class="sound-group-btn" type="button" data-act="sound-unjoin" data-id="${escapeAttr(item.entity_id)}">${escapeHtml(t("sound_separate"))}</button>`
      );
    }
    const master = joinSoundMaster();
    if (
      master &&
      master.entity_id !== item.entity_id &&
      item.group_master !== master.entity_id &&
      master.can_group !== false
    ) {
      buttons.push(
        `<button class="sound-group-btn" type="button" data-act="sound-join" data-id="${escapeAttr(master.entity_id)}" data-member="${escapeAttr(item.entity_id)}">${escapeHtml(t("sound_join"))}</button>`
      );
    }
    return buttons.length ? `<div class="sound-group">${buttons.join("")}</div>` : "";
  }

  function commandGroup(entityId, action, value) {
    api("/api/usvegliu/guest/command", {
      method: "POST",
      body: JSON.stringify({
        entity_id: entityId,
        action,
        ...(value !== undefined ? { value } : {}),
      }),
    })
      .then(() => refresh())
      .catch(() => refresh());
  }

  function soundSection() {
    const speakers = (state && state.speakers) || [];
    if (!speakers.length) return "";
    const master = liveSoundMaster();
    const canSpread =
      master &&
      master.can_group !== false &&
      speakers.some(
        (item) =>
          item.entity_id !== master.entity_id &&
          item.group_master !== master.entity_id
      );
    const zones = speakers
      .map((item) => {
        const live = item.state === "playing" && !item.muted;
        const now = soundNowPlaying(item);
        const group = soundGroupLine(item);
        const openable = speakerIsLive(item);
        const art = openable
          ? `<button class="sound-art-btn" type="button" data-act="sound-now" data-id="${escapeAttr(item.entity_id)}" aria-label="${escapeAttr(t("sound_open_now"))}">${soundArtMarkup(item)}</button>`
          : "";
        return `<section class="sound-zone${live ? " live" : ""}">
          <div class="sound-top">
            ${art}
            <div class="sound-copy">
              <div class="sound-name">${escapeHtml(item.name)}</div>
              ${
                now
                  ? `<button class="sound-now" type="button" data-act="sound-now" data-id="${escapeAttr(item.entity_id)}">${escapeHtml(now)}</button>`
                  : ""
              }
              ${group ? `<div class="sound-group-line">${escapeHtml(group)}</div>` : ""}
            </div>
            ${speakerStatusControl(item)}
          </div>
          <div class="sound-vol">
            <button class="chevron" type="button" data-act="sound-vol" data-id="${escapeAttr(item.entity_id)}" data-cmd="down" aria-label="${escapeAttr(t("less"))}">
              <svg width="10" height="16" viewBox="0 0 10 16"><path d="M8 1 L2 8 L8 15" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg>
            </button>
            <span>${escapeHtml(String(item.volume || 0))} %</span>
            <button class="chevron" type="button" data-act="sound-vol" data-id="${escapeAttr(item.entity_id)}" data-cmd="up" aria-label="${escapeAttr(t("more"))}">
              <svg width="10" height="16" viewBox="0 0 10 16"><path d="M2 1 L8 8 L2 15" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg>
            </button>
            ${speakerMuteButton(item, "sound")}
          </div>
          ${soundGroupActions(item)}
        </section>`;
      })
      .join("");
    const spread = canSpread
      ? `<button class="access-action sound-spread" type="button" data-act="sound-join-all" data-id="${escapeAttr(master.entity_id)}">${escapeHtml(t("sound_join_all"))}</button>`
      : "";
    return `<button class="access-action filled sound-cut" type="button" data-act="sound-cut">${escapeHtml(t("mute_all"))}</button>
      ${spread}
      <div class="sound-list">${zones}</div>`;
  }

  function homePage() {
    return `${welcomeHead()}${statusCards()}${weatherCard()}`;
  }

  function climateHead() {
    return `<div class="hero hero-page hero-climate">
      ${outdoorChip()}
      <h1 class="welcome">${escapeHtml(modeLabel())}</h1>
    </div>`;
  }

  function climatePage() {
    const body = climateSection();
    if (!body) return `${climateHead()}<p class="empty">${escapeHtml(t("empty_climate"))}</p>`;
    return `${climateHead()}${body}`;
  }

  function lightsPage() {
    const body = lightsSection();
    if (!body) return `${pageHead(t("lights"))}<p class="empty">${escapeHtml(t("empty_lights"))}</p>`;
    return `${pageHead(t("lights"))}${body}`;
  }

  function accessPage() {
    const body = accessSection();
    if (!body) return `${pageHead(t("access"))}<p class="empty">${escapeHtml(t("empty_access"))}</p>`;
    return `${pageHead(t("access"))}${body}`;
  }

  function infoPage() {
    const install = installBanner();
    const body = infoSection();
    if (!body && !install) {
      return `${pageHead(t("info"))}<p class="empty">${escapeHtml(t("empty_info"))}</p>`;
    }
    return `${pageHead(t("info"))}${install}${body || ""}`;
  }

  function poolPage() {
    const body = poolSection();
    if (!body) return `${pageHead(t("pool"))}<p class="empty">${escapeHtml(t("empty_pool"))}</p>`;
    return `${pageHead(t("pool"))}${body}`;
  }

  function soundPage() {
    const body = soundSection();
    if (!body) return `${pageHead(t("sound"))}<p class="empty">${escapeHtml(t("empty_sound"))}</p>`;
    return `${pageHead(t("sound"))}${body}`;
  }

  function syncNowPlayingChrome() {
    if (nowPlayingId) {
      const item = ((state && state.speakers) || []).find(
        (row) => row.entity_id === nowPlayingId
      );
      if (!speakerIsLive(item) || screen !== "sound") nowPlayingId = null;
    }
    syncShellOverlay(".now-pop", nowPlayingPopup());
    bindSeekBars(root);
    bindArtFallbacks(root);
    scheduleNowTick();
  }

  function tvStatus(item) {
    return item && item.state === "on" ? t("tv_status_on") : t("tv_status_off");
  }

  function tvSection() {
    const tvs = (state && state.tvs) || [];
    if (!tvs.length) return "";
    return `<div class="tv-list">${tvs
      .map((item) => {
        const on = item.state === "on";
        return `<button class="tv-card${on ? " live" : ""}" type="button" data-act="open-tv" data-id="${escapeAttr(item.entity_id)}">
          <div class="tv-card-copy">
            <div class="tv-name">${escapeHtml(item.name)}</div>
            <div class="tv-status">${escapeHtml(tvStatus(item))}</div>
          </div>
          <span class="tv-open">${escapeHtml(t("tv_remote"))}</span>
        </button>`;
      })
      .join("")}</div>`;
  }

  function tvPage() {
    const body = tvSection();
    if (!body) return `${pageHead(t("tv"))}<p class="empty">${escapeHtml(t("empty_tv"))}</p>`;
    return `${pageHead(t("tv"))}${body}`;
  }

  function tvPadButton(cmd, label, extraClass) {
    return `<button class="tv-pad-btn${extraClass ? ` ${extraClass}` : ""}" type="button" data-act="tv" data-id="${escapeAttr(tvId)}" data-cmd="${escapeAttr(cmd)}" aria-label="${escapeAttr(label)}">${escapeHtml(label)}</button>`;
  }

  function tvSource(item) {
    return item && item.source === "cameras" ? "cameras" : "apple_tv";
  }

  function tvSourceSwitch(item) {
    if (!item || !item.can_cameras) return "";
    const source = tvSource(item);
    return `<div class="segment tv-source" role="tablist" aria-label="${escapeAttr(t("tv_source"))}">
      <button type="button" data-act="tv" data-id="${escapeAttr(item.entity_id)}" data-cmd="source" data-source="apple_tv" class="${source === "apple_tv" ? "on" : ""}">${escapeHtml(t("tv_source_atv"))}</button>
      <button type="button" data-act="tv" data-id="${escapeAttr(item.entity_id)}" data-cmd="source" data-source="cameras" class="${source === "cameras" ? "on" : ""}">${escapeHtml(t("tv_source_cameras"))}</button>
    </div>`;
  }

  function tvRemoteView(item) {
    const on = item.state === "on";
    const powerCmd = on ? "off" : "on";
    const powerLabel = on ? t("tv_off") : t("tv_on");
    const cameras = tvSource(item) === "cameras";
    const remoteDisabled = item.supports_remote === false;
    const remote = cameras
      ? `<p class="tv-cameras-hint">${escapeHtml(t("tv_cameras_hint"))}</p>`
      : `<div class="tv-pad${remoteDisabled ? " disabled" : ""}" aria-label="${escapeAttr(t("tv_remote"))}">
          <div class="tv-pad-spacer"></div>
          ${tvPadButton("up", "▲", "tv-pad-dir")}
          <div class="tv-pad-spacer"></div>
          ${tvPadButton("left", "◀", "tv-pad-dir")}
          ${tvPadButton("select", t("tv_ok"), "tv-pad-ok")}
          ${tvPadButton("right", "▶", "tv-pad-dir")}
          <div class="tv-pad-spacer"></div>
          ${tvPadButton("down", "▼", "tv-pad-dir")}
          <div class="tv-pad-spacer"></div>
        </div>
        <div class="tv-soft">
          ${tvPadButton("menu", t("tv_menu"), "tv-soft-btn")}
          ${tvPadButton("home", t("tv_home"), "tv-soft-btn")}
          ${tvPadButton("play", "▶", "tv-soft-btn")}
          ${tvPadButton("pause", "❚❚", "tv-soft-btn")}
        </div>
        <div class="tv-vol">
          <span class="tv-vol-label">${escapeHtml(t("tv_vol"))}</span>
          <button class="chevron" type="button" data-act="tv" data-id="${escapeAttr(item.entity_id)}" data-cmd="volume_down" aria-label="${escapeAttr(t("less"))}">
            <svg width="10" height="16" viewBox="0 0 10 16"><path d="M8 1 L2 8 L8 15" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </button>
          <span>${escapeHtml(String(item.volume || 0))} %</span>
          <button class="chevron" type="button" data-act="tv" data-id="${escapeAttr(item.entity_id)}" data-cmd="volume_up" aria-label="${escapeAttr(t("more"))}">
            <svg width="10" height="16" viewBox="0 0 10 16"><path d="M2 1 L8 8 L2 15" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </button>
          ${speakerMuteButton(item, "tv")}
        </div>`;
    return `${pageHead(item.name, cameras ? t("tv_source_cameras") : t("tv_remote"))}
      <div class="tv-remote${on ? " live" : ""}">
        ${tvSourceSwitch(item)}
        <div class="tv-power-row">
          <button class="access-action tv-power${on ? " filled" : ""}" type="button" data-act="tv" data-id="${escapeAttr(item.entity_id)}" data-cmd="${powerCmd}">${powerGlyph(18)}<span>${escapeHtml(powerLabel)}</span></button>
          <div class="tv-status-chip">${escapeHtml(tvStatus(item))}</div>
        </div>
        ${remote}
      </div>`;
  }

  function pageView() {
    if (screen === "climate") return climatePage();
    if (screen === "pool") return poolPage();
    if (screen === "lights") return lightsPage();
    if (screen === "access") return accessPage();
    if (screen === "sound") return soundPage();
    if (screen === "tv") return tvPage();
    if (screen === "info") return infoPage();
    return homePage();
  }

  function appChrome(inner, withBack) {
    return `<div class="shell${withBack ? " shell-room" : ""}">${brandBar(withBack)}<main class="stage">${inner}</main>${withBack ? "" : dock()}${visioPopup()}${alarmConfirmPopup()}${nowPlayingPopup()}</div>`;
  }

  function syncShellOverlay(selector, html) {
    const shell = root.querySelector(".shell");
    if (!shell) return;
    const existing = root.querySelector(selector);
    if (existing && !html) {
      existing.remove();
      return;
    }
    if (!existing && html) {
      shell.insertAdjacentHTML("beforeend", html);
      const next = root.querySelector(selector);
      if (next) bind(next);
      return;
    }
    if (existing && html) {
      existing.outerHTML = html;
      const next = root.querySelector(selector);
      if (next) bind(next);
    }
  }

  function statusPage(message, kind) {
    return `<div class="status">${brandBar(false)}<p class="${kind || "error"}">${message}</p></div>`;
  }

  function clearOrphanDock() {
    // Older builds portaled the dock onto <body>; drop any leftover.
    document.body.querySelectorAll(":scope > nav.dock").forEach((node) => node.remove());
  }

  function render() {
    applyBrandChrome();
    clearOrphanDock();
    if (!token) {
      const keep = takeBrandLogo();
      root.innerHTML = statusPage(escapeHtml(t("link_incomplete")));
      restoreBrandLogo(keep);
      return;
    }
    if (error === "invalid_token") {
      const keep = takeBrandLogo();
      root.innerHTML = statusPage(escapeHtml(t("stay_closed")));
      restoreBrandLogo(keep);
      return;
    }
    if (error === "lan_only") {
      const keep = takeBrandLogo();
      root.innerHTML = statusPage(escapeHtml(t("lan_only")));
      restoreBrandLogo(keep);
      return;
    }
    if (error === "too_early") {
      const message = arrivalNote
        ? t("opens_from").replace("{date}", arrivalNote)
        : t("opens_arrival");
      const keep = takeBrandLogo();
      root.innerHTML = statusPage(escapeHtml(message));
      restoreBrandLogo(keep);
      return;
    }
    if (!state) {
      const keep = takeBrandLogo();
      root.innerHTML = statusPage(escapeHtml(t("loading")), "empty");
      restoreBrandLogo(keep);
      return;
    }
    normalizeScreen();
    let withBack = false;
    if (screen === "room") {
      const room = (state.climates || []).find((item) => item.entity_id === roomId);
      if (!room) {
        screen = "climate";
      } else {
        withBack = true;
      }
    } else if (screen === "tv-remote") {
      const tv = ((state && state.tvs) || []).find((item) => item.entity_id === tvId);
      if (!tv) {
        screen = "tv";
      } else {
        withBack = true;
      }
    }
    const inner = stageHtml(withBack);
    if (inner == null) {
      screen = screen === "tv-remote" ? "tv" : "climate";
      withBack = false;
    }
    const body = inner != null ? inner : stageHtml(false);
    const shell = root.querySelector(".shell");
    const stage = root.querySelector("main.stage");
    const hasDock = Boolean(dockEl());
    // Same shell mode (tabs ↔ tabs, or room ↔ room): never touch the logo node.
    // All iOS browsers are WebKit — recreating <img> flashes title text for ~500ms.
    if (shell && stage && shell.classList.contains("shell-room") === withBack) {
      if (withBack || hasDock) {
        syncBrandMode(withBack);
        stage.innerHTML = body;
        if (!withBack) syncDock();
        bind(stage);
        syncShellOverlay(".visio-pop", visioPopup());
        syncShellOverlay(".confirm-pop", alarmConfirmPopup());
        syncNowPlayingChrome();
        pinDockFlush();
        return;
      }
    }

    const keepLogo = takeBrandLogo();
    root.innerHTML = appChrome(body, withBack);
    restoreBrandLogo(keepLogo);
    bind();
    syncNowPlayingChrome();
    pinDockFlush();
  }

  function bindPressFeedback(scope) {
    const target = scope || root;
    target.querySelectorAll(".tv-remote button, .tv-card").forEach((el) => {
      if (el.dataset.pressBound === "1") return;
      el.dataset.pressBound = "1";
      const press = () => el.classList.add("is-pressed");
      const release = () => el.classList.remove("is-pressed");
      el.addEventListener("pointerdown", (event) => {
        if (event.button != null && event.button !== 0) return;
        press();
      });
      el.addEventListener("pointerup", release);
      el.addEventListener("pointercancel", release);
      el.addEventListener("pointerleave", release);
      el.addEventListener("lostpointercapture", release);
    });
  }

  function bind(scope) {
    const target = scope || root;
    target.querySelectorAll("[data-act]").forEach((el) => {
      if (el.dataset.bound === "1") return;
      el.dataset.bound = "1";
      el.addEventListener("click", onAction);
      el.addEventListener("mousedown", (event) => event.preventDefault());
    });
    bindPressFeedback(target);
    bindLightDimmers(target);
    bindSeekBars(target);
    bindArtFallbacks(target);
  }

  function speakerById(id) {
    return ((state && state.speakers) || []).find((item) => item.entity_id === id) || null;
  }

  function paintSeek(track, position, duration) {
    if (!track || !duration) return;
    const ratio = Math.max(0, Math.min(1, position / duration));
    const fill = track.querySelector(".now-seek-fill");
    if (fill) fill.style.width = `${(ratio * 100).toFixed(2)}%`;
    track.setAttribute("aria-valuenow", String(Math.round(position)));
    const pop = track.closest(".now-pop");
    const posEl = pop && pop.querySelector(".now-seek-pos");
    if (posEl) posEl.textContent = formatClock(position);
  }

  function seekRatio(track, clientX) {
    const rect = track.getBoundingClientRect();
    if (rect.width <= 0) return 0;
    return Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
  }

  function commitSeek(id, position) {
    const speaker = speakerById(id);
    if (!speaker || !speaker.can_seek) return;
    const duration = speakerDuration(speaker);
    if (!duration) return;
    const next = Math.max(0, Math.min(duration, position));
    commandEntity(
      "speakers",
      id,
      "seek",
      {
        media_position: next,
        media_position_updated_at: Date.now() / 1000,
      },
      { value: next }
    );
  }

  function bindArtFallbacks(scope) {
    const target = scope || root;
    target.querySelectorAll("img.sound-art").forEach((img) => {
      if (img.dataset.artBound === "1") return;
      img.dataset.artBound = "1";
      img.addEventListener("error", () => {
        const fallback = document.createElement("span");
        fallback.className = "sound-art sound-art-fallback";
        fallback.setAttribute("aria-hidden", "true");
        img.replaceWith(fallback);
      });
    });
  }

  function bindSeekBars(scope) {
    const target = scope || root;
    target.querySelectorAll(".now-seek.can-seek .now-seek-track").forEach((track) => {
      if (track.dataset.seekBound === "1") return;
      track.dataset.seekBound = "1";
      track.addEventListener("pointerdown", onSeekPointerDown);
    });
    const pop = target.querySelector ? target.querySelector(".now-pop") : root.querySelector(".now-pop");
    const overlay = pop || root.querySelector(".now-pop");
    if (overlay && overlay.dataset.backdropBound !== "1") {
      overlay.dataset.backdropBound = "1";
      overlay.addEventListener("click", (event) => {
        if (event.target === overlay) {
          nowPlayingId = null;
          render();
        }
      });
    }
  }

  function onSeekPointerDown(event) {
    if (event.button != null && event.button !== 0) return;
    const track = event.currentTarget;
    const wrap = track.closest(".now-seek");
    const id = wrap && wrap.getAttribute("data-seek-id");
    const speaker = speakerById(id);
    const duration = speakerDuration(speaker);
    if (!id || !speaker || !speaker.can_seek || !duration) return;
    event.preventDefault();
    seekDrag = { id, pointerId: event.pointerId, track, duration };
    track.setPointerCapture(event.pointerId);
    paintSeek(track, seekRatio(track, event.clientX) * duration, duration);
    track.addEventListener("pointermove", onSeekPointerMove);
    track.addEventListener("pointerup", onSeekPointerUp);
    track.addEventListener("pointercancel", onSeekPointerUp);
  }

  function onSeekPointerMove(event) {
    if (!seekDrag || seekDrag.pointerId !== event.pointerId) return;
    paintSeek(
      seekDrag.track,
      seekRatio(seekDrag.track, event.clientX) * seekDrag.duration,
      seekDrag.duration
    );
  }

  function onSeekPointerUp(event) {
    if (!seekDrag || seekDrag.pointerId !== event.pointerId) return;
    const track = seekDrag.track;
    const id = seekDrag.id;
    const duration = seekDrag.duration;
    const next = seekRatio(track, event.clientX) * duration;
    track.removeEventListener("pointermove", onSeekPointerMove);
    track.removeEventListener("pointerup", onSeekPointerUp);
    track.removeEventListener("pointercancel", onSeekPointerUp);
    seekDrag = null;
    commitSeek(id, next);
  }

  function scheduleNowTick() {
    if (nowTick) {
      clearInterval(nowTick);
      nowTick = null;
    }
    if (!nowPlayingId) return;
    const item = speakerById(nowPlayingId);
    if (!item || item.state !== "playing" || !speakerDuration(item)) return;
    nowTick = setInterval(() => {
      if (seekDrag) return;
      const current = speakerById(nowPlayingId);
      if (!current || current.state !== "playing") return;
      const pop = root.querySelector(".now-pop");
      const track = pop && pop.querySelector(".now-seek-track");
      paintSeek(track, speakerPosition(current), speakerDuration(current));
    }, 500);
  }

  function stepBrightness(pct) {
    return Math.max(0, Math.min(100, Math.round(Number(pct) / 10) * 10));
  }

  function pctFromPointer(row, clientX) {
    const rect = row.getBoundingClientRect();
    if (rect.width <= 0) return 0;
    const ratio = (clientX - rect.left) / rect.width;
    return Math.max(0, Math.min(100, ratio * 100));
  }

  function paintLightFill(row, pct) {
    if (!row) return;
    const fill = row.querySelector(".light-dim-fill");
    if (fill) fill.style.width = `${lightDimFillWidth(pct)}%`;
    row.dataset.brightness = String(Math.round(pct));
  }

  function commitBrightness(listKey, entityId, pct) {
    const stepped = stepBrightness(pct);
    const optimistic = {
      on: stepped > 0,
      brightness: Math.round((stepped / 100) * 255),
      brightness_pct: stepped,
      dimmable: true,
    };
    patchList(listKey, entityId, optimistic);
    return api("/api/usvegliu/guest/command", {
      method: "POST",
      body: JSON.stringify({ entity_id: entityId, action: "brightness", value: stepped }),
    })
      .then((updated) => {
        patchList(listKey, entityId, updated);
        return stepped;
      })
      .catch(() => {
        refresh();
        return stepped;
      });
  }

  function bindLightDimmers(scope) {
    const target = scope || root;
    target.querySelectorAll(".light-row.dimmable").forEach((row) => {
      if (row.dataset.dimBound === "1") return;
      row.dataset.dimBound = "1";
      row.addEventListener("pointerdown", onDimPointerDown);
    });
  }

  function clearDimListeners(row) {
    row.removeEventListener("pointermove", onDimPointerMove);
    row.removeEventListener("pointerup", onDimPointerUp);
    row.removeEventListener("pointercancel", onDimPointerUp);
  }

  function onDimPointerDown(event) {
    if (event.button != null && event.button !== 0) return;
    if (event.target.closest && event.target.closest("[data-act]")) return;
    const row = event.currentTarget;
    // Dim only when already on (toggle stays on the lamp button).
    if (!row.classList.contains("on") || !row.classList.contains("dimmable")) return;
    const id = row.getAttribute("data-light-id");
    const listKey = row.getAttribute("data-light-list") || "lights";
    if (!id) return;
    const startPct = stepBrightness(
      lightBrightnessPct(((state && state[listKey]) || []).find((item) => item.entity_id === id)) || 0
    );
    dimDrag = {
      id,
      listKey,
      lastSent: startPct,
      visual: startPct,
      pointerId: event.pointerId,
      row,
      startX: event.clientX,
      startY: event.clientY,
      locked: false,
      moved: false,
    };
    row.addEventListener("pointermove", onDimPointerMove);
    row.addEventListener("pointerup", onDimPointerUp);
    row.addEventListener("pointercancel", onDimPointerUp);
  }

  function onDimPointerMove(event) {
    if (!dimDrag || dimDrag.pointerId !== event.pointerId) return;
    const row = dimDrag.row;
    const dx = event.clientX - dimDrag.startX;
    const dy = event.clientY - dimDrag.startY;
    if (!dimDrag.locked) {
      // Vertical intent → leave the gesture to page scroll.
      if (Math.abs(dy) > 8 && Math.abs(dy) >= Math.abs(dx)) {
        clearDimListeners(row);
        dimDrag = null;
        return;
      }
      // Horizontal intent → lock dimming and capture the pointer.
      if (Math.abs(dx) > 8 && Math.abs(dx) > Math.abs(dy)) {
        dimDrag.locked = true;
        row.classList.add("dimming");
        try {
          row.setPointerCapture(event.pointerId);
        } catch (err) {
          /* ignore */
        }
      } else {
        return;
      }
    }
    event.preventDefault();
    dimDrag.moved = true;
    const visual = pctFromPointer(row, event.clientX);
    dimDrag.visual = visual;
    paintLightFill(row, visual);
  }

  function onDimPointerUp(event) {
    if (!dimDrag || dimDrag.pointerId !== event.pointerId) return;
    const row = dimDrag.row;
    const { id, listKey, lastSent, locked, moved, visual } = dimDrag;
    clearDimListeners(row);
    row.classList.remove("dimming");
    try {
      if (row.hasPointerCapture && row.hasPointerCapture(event.pointerId)) {
        row.releasePointerCapture(event.pointerId);
      }
    } catch (err) {
      /* already released */
    }
    dimDrag = null;
    if (!locked || !moved) return;
    const stepped = stepBrightness(visual);
    paintLightFill(row, stepped);
    if (stepped === lastSent) return;
    commitBrightness(listKey, id, stepped).then(() => {
      if (!dimDrag) render();
    });
  }

  function patchList(key, entityId, patch) {
    state[key] = (state[key] || []).map((item) =>
      item.entity_id === entityId ? { ...item, ...patch } : item
    );
  }

  function patchLocal(entityId, patch) {
    patchList("climates", entityId, patch);
  }

  const pendingClimate = {};
  let climateSeq = 0;
  const HOLD_MS = 8000;
  const DEBOUNCE_MS = 280;

  function climateMatches(remote, patch) {
    if (!remote || !patch) return false;
    if ("setpoint" in patch && Number(remote.setpoint) !== Number(patch.setpoint)) {
      return false;
    }
    if ("on" in patch && Boolean(remote.on) !== Boolean(patch.on)) return false;
    if ("fan" in patch && Number(remote.fan) !== Number(patch.fan)) return false;
    return true;
  }

  function holdClimate(entityId, patch) {
    climateSeq += 1;
    const prev = pendingClimate[entityId];
    if (prev && prev.timer) clearTimeout(prev.timer);
    pendingClimate[entityId] = {
      seq: climateSeq,
      patch: { ...(prev && prev.patch), ...patch },
      since: Date.now(),
      timer: null,
    };
    return pendingClimate[entityId];
  }

  function mergeClimateHolds(rooms) {
    return (rooms || []).map((room) => {
      const hold = pendingClimate[room.entity_id];
      if (!hold) return room;
      if (Date.now() - hold.since > HOLD_MS || climateMatches(room, hold.patch)) {
        if (hold.timer) clearTimeout(hold.timer);
        delete pendingClimate[room.entity_id];
        return room;
      }
      return { ...room, ...hold.patch };
    });
  }

  function onAction(event) {
    const button = event.currentTarget;
    const act = button.getAttribute("data-act");
    const id = button.getAttribute("data-id");
    if (act === "back") {
      screen = screen === "tv-remote" ? "tv" : "climate";
      render();
      return;
    }
    if (act === "tab") {
      screen = id;
      window.scrollTo(0, 0);
      render();
      return;
    }
    if (act === "copy") {
      copyText(button.getAttribute("data-copy") || "");
      markCopied(button.getAttribute("data-id") || "");
      return;
    }
    if (act === "install-app") {
      promptInstallApp();
      return;
    }
    if (act === "install-dismiss") {
      installBannerDismissed = true;
      render();
      return;
    }
    if (act === "mode") {
      listMode = id;
      render();
      return;
    }
    if (act === "open") {
      roomId = id;
      screen = "room";
      render();
      return;
    }
    if (act === "open-tv") {
      tvId = id;
      screen = "tv-remote";
      const opened = ((state && state.tvs) || []).find((item) => item.entity_id === id);
      render();
      if (opened && opened.can_cameras) {
        commandTvSource(id, "apple_tv");
      }
      return;
    }
    if (act === "tv") {
      const tv = ((state && state.tvs) || []).find((item) => item.entity_id === id);
      if (!tv) return;
      const cmd = button.getAttribute("data-cmd") || "";
      if (cmd === "source") {
        const next = button.getAttribute("data-source") || "";
        if (next !== "apple_tv" && next !== "cameras") return;
        if (!tv.can_cameras || tvSource(tv) === next) return;
        commandTvSource(id, next);
        return;
      }
      if (cmd === "on" || cmd === "off") {
        const patch = { state: cmd === "on" ? "on" : "off" };
        if (cmd === "on" && tv.can_cameras) patch.source = "apple_tv";
        commandEntity("tvs", id, cmd, patch);
        return;
      }
      if (cmd === "mute") {
        commandEntity("tvs", id, "mute", { muted: true });
        return;
      }
      if (cmd === "unmute") {
        commandEntity("tvs", id, "unmute", { muted: false });
        return;
      }
      if (cmd === "volume_up" || cmd === "volume_down") {
        const delta = cmd === "volume_up" ? 5 : -5;
        const next = Math.max(0, Math.min(100, Number(tv.volume || 0) + delta));
        commandEntity(
          "tvs",
          id,
          cmd,
          { volume: next, muted: next === 0 ? tv.muted : false, state: "on" }
        );
        return;
      }
      if (tvSource(tv) === "cameras") {
        return;
      }
      if (tv.supports_remote === false && !["play", "pause", "stop"].includes(cmd)) {
        return;
      }
      commandEntity("tvs", id, cmd, { state: "on" });
      return;
    }
    const room = (state.climates || []).find((item) => item.entity_id === id);
    if (act === "on" && room) {
      commandClimate(id, { on: !room.on });
      return;
    }
    if (act === "minus" && room) {
      commandClimate(id, { setpoint: clamp(room, Number(room.setpoint) - 1) });
      return;
    }
    if (act === "plus" && room) {
      commandClimate(id, { setpoint: clamp(room, Number(room.setpoint) + 1) });
      return;
    }
    if (act === "fan" && room) {
      if (!roomHasFan(room)) return;
      const next = room.fan >= 3 ? 1 : (room.fan || 1) + 1;
      commandClimate(id, { fan: next });
      return;
    }
    if (act === "fan-set" && room) {
      if (!roomHasFan(room)) return;
      commandClimate(id, { fan: Number(button.getAttribute("data-fan")) });
      return;
    }
    if (act === "light" || act === "pool-light") {
      const listKey = act === "pool-light" ? "pool_lights" : "lights";
      const light = ((state && state[listKey]) || []).find((item) => item.entity_id === id);
      if (!light) return;
      const turningOn = !light.on;
      const pct = lightBrightnessPct(light);
      const optimistic = turningOn
        ? {
            on: true,
            brightness: pct == null || pct <= 0 ? 180 : Math.round((pct / 100) * 255),
            brightness_pct: pct == null || pct <= 0 ? 70 : pct,
          }
        : { on: false };
      commandEntity(listKey, id, turningOn ? "on" : "off", optimistic);
      return;
    }
    if (act === "scene") {
      commandEntity("scenes", id, "activate");
      return;
    }
    if (act === "lock") {
      commandEntity("locks", id, button.getAttribute("data-cmd"));
      return;
    }
    if (act === "cover") {
      commandEntity(coverListKey(id), id, button.getAttribute("data-cmd"));
      return;
    }
    if (act === "alarm") {
      const cmd = button.getAttribute("data-cmd");
      if (cmd !== "arm" && cmd !== "disarm") return;
      alarmConfirm = { id, cmd };
      render();
      return;
    }
    if (act === "alarm-cancel") {
      alarmConfirm = null;
      render();
      return;
    }
    if (act === "alarm-confirm") {
      const cmd = button.getAttribute("data-cmd");
      alarmConfirm = null;
      if (cmd === "arm" || cmd === "disarm") {
        commandEntity("alarms", id, cmd);
      } else {
        render();
      }
      return;
    }
    if (act === "visio-close") {
      visioOpen = false;
      visioDismissed = true;
      scheduleSnapshotRefresh();
      render();
      return;
    }
    if (act === "visio-open") {
      const gate = gateTarget();
      if (!gate) return;
      commandEntity(coverListKey(gate.entity_id), gate.entity_id, "open", {
        open: true,
        state: "open",
      });
      return;
    }
    if (act === "lights-cut") {
      lightsOnNow().forEach((item) => {
        commandEntity("lights", item.entity_id, "off", { on: false });
      });
      return;
    }
    if (act === "sound-now") {
      nowPlayingId = id;
      render();
      return;
    }
    if (act === "sound-now-close") {
      nowPlayingId = null;
      render();
      return;
    }
    if (act === "sound-seek") {
      const speaker = speakerById(id);
      if (!speaker || !speaker.can_seek) return;
      const delta = button.getAttribute("data-cmd") === "fwd" ? 15 : -15;
      commitSeek(id, speakerPosition(speaker) + delta);
      return;
    }
    if (act === "sound-join") {
      const member = button.getAttribute("data-member");
      if (!id || !member) return;
      commandGroup(id, "join", member);
      return;
    }
    if (act === "sound-join-all") {
      const master = speakerById(id);
      if (!master) return;
      const members = ((state && state.speakers) || [])
        .filter(
          (item) =>
            item.entity_id !== master.entity_id &&
            item.group_master !== master.entity_id
        )
        .map((item) => item.entity_id);
      if (!members.length) return;
      commandGroup(master.entity_id, "join", members);
      return;
    }
    if (act === "sound-unjoin") {
      const speaker = speakerById(id);
      if (!speaker) return;
      if (speaker.group_role === "master") {
        (speaker.group_members || [])
          .filter((member) => member !== speaker.entity_id)
          .forEach((member) => commandGroup(member, "unjoin"));
        return;
      }
      commandGroup(id, "unjoin");
      return;
    }
    if (act === "sound-cut") {
      ((state && state.speakers) || []).forEach((item) => {
        if (item.group_role === "member") commandGroup(item.entity_id, "unjoin");
        commandEntity("speakers", item.entity_id, "stop", {
          state: "idle",
          muted: false,
        });
      });
      return;
    }
    if (act === "sound") {
      const speaker = ((state && state.speakers) || []).find((item) => item.entity_id === id);
      if (!speaker) return;
      const cmd = button.getAttribute("data-cmd");
      if (cmd === "pause") {
        commandEntity("speakers", id, "pause", { state: "paused" });
        return;
      }
      if (cmd === "play") {
        if (speaker.state !== "paused") return;
        commandEntity("speakers", id, "play", { state: "playing" });
        return;
      }
      if (cmd === "mute") {
        commandEntity("speakers", id, "mute", { muted: true });
        return;
      }
      if (cmd === "unmute") {
        commandEntity("speakers", id, "unmute", { muted: false });
      }
      return;
    }
    if (act === "sound-vol") {
      const speaker = ((state && state.speakers) || []).find((item) => item.entity_id === id);
      if (!speaker) return;
      const delta = button.getAttribute("data-cmd") === "up" ? 5 : -5;
      const next = Math.max(0, Math.min(100, Number(speaker.volume || 0) + delta));
      commandEntity(
        "speakers",
        id,
        "volume",
        { volume: next, muted: next === 0 ? speaker.muted : false },
        { value: next }
      );
    }
  }

  function coverListKey(entityId) {
    if ((state.garages || []).some((item) => item.entity_id === entityId)) return "garages";
    if ((state.gates || []).some((item) => item.entity_id === entityId)) return "gates";
    return "shutters";
  }

  function clamp(room, value) {
    const min = Number(room.min || 16);
    const max = Number(room.max || 28);
    return Math.min(max, Math.max(min, value));
  }

  function commandClimate(entityId, body) {
    const hold = holdClimate(entityId, body);
    patchLocal(entityId, hold.patch);
    render();
    hold.timer = setTimeout(() => flushClimate(entityId, hold.seq), DEBOUNCE_MS);
  }

  function flushClimate(entityId, seq) {
    const hold = pendingClimate[entityId];
    if (!hold || hold.seq !== seq) return;
    hold.timer = null;
    const body = hold.patch;
    api("/api/usvegliu/guest/climate", {
      method: "POST",
      body: JSON.stringify({ entity_id: entityId, ...body }),
    })
      .then((updated) => {
        if (!pendingClimate[entityId] || pendingClimate[entityId].seq !== seq) return;
        if (updated && climateMatches(updated, body)) {
          delete pendingClimate[entityId];
          patchLocal(entityId, updated);
        } else if (updated) {
          patchLocal(entityId, { ...updated, ...body });
        }
        render();
      })
      .catch(() => {
        if (!pendingClimate[entityId] || pendingClimate[entityId].seq !== seq) return;
        delete pendingClimate[entityId];
        refresh();
      });
  }

  function holdTvSource(entityId, source) {
    tvSourceHolds[entityId] = { source, until: Date.now() + 8000 };
  }

  function mergeTvSourceHolds(tvs) {
    const now = Date.now();
    return (tvs || []).map((item) => {
      const hold = tvSourceHolds[item.entity_id];
      if (!hold) return item;
      if (item.source === hold.source || now > hold.until) {
        delete tvSourceHolds[item.entity_id];
        return item;
      }
      return { ...item, source: hold.source };
    });
  }

  function commandTvSource(entityId, source) {
    holdTvSource(entityId, source);
    patchList("tvs", entityId, { source, state: "on" });
    render();
    tvSourceQueue = tvSourceQueue
      .catch(() => {})
      .then(() =>
        api("/api/usvegliu/guest/command", {
          method: "POST",
          body: JSON.stringify({
            entity_id: entityId,
            action: "source",
            value: source,
          }),
        })
      )
      .then((updated) => {
        const hold = tvSourceHolds[entityId];
        if (hold && hold.source !== source) return;
        if (updated) patchList("tvs", entityId, { ...updated, source });
        render();
      })
      .catch(() => {
        delete tvSourceHolds[entityId];
        refresh();
      });
  }

  function commandEntity(listKey, entityId, action, optimistic, extra) {
    if (optimistic) {
      patchList(listKey, entityId, optimistic);
      render();
    }
    api("/api/usvegliu/guest/command", {
      method: "POST",
      body: JSON.stringify({ entity_id: entityId, action, ...(extra || {}) }),
    })
      .then((updated) => {
        if (listKey !== "scenes") patchList(listKey, entityId, updated);
        render();
      })
      .catch(() => refresh());
  }

  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function escapeAttr(value) {
    return escapeHtml(value).replace(/"/g, "&quot;");
  }

  function applyState(payload) {
    const next = payload || {};
    if (next.climates) next.climates = mergeClimateHolds(next.climates);
    if (next.tvs) next.tvs = mergeTvSourceHolds(next.tvs);
    // Keep the in-progress dim value while the finger is down (avoid SSE snap-back).
    if (dimDrag && state) {
      const key = dimDrag.listKey;
      const current = ((state[key] || []).find((item) => item.entity_id === dimDrag.id)) || null;
      if (current && next[key]) {
        next[key] = next[key].map((item) =>
          item.entity_id === dimDrag.id
            ? {
                ...item,
                on: current.on,
                brightness: current.brightness,
                brightness_pct: current.brightness_pct,
              }
            : item
        );
      }
    }
    state = next;
    error = "";
    arrivalNote = "";
    if (anyRinging()) {
      if (!visioDismissed) {
        visioOpen = true;
        screen = "home";
      }
    } else {
      visioOpen = false;
      visioDismissed = false;
    }
    scheduleSnapshotRefresh();
    if (dimDrag || seekDrag) return;
    render();
  }

  function failState(err) {
    const code = err && err.message;
    if (code === "invalid_token") {
      error = "invalid_token";
      arrivalNote = "";
      render();
      return;
    }
    if (code === "lan_only") {
      error = "lan_only";
      arrivalNote = "";
      render();
      return;
    }
    if (code === "too_early") {
      error = "too_early";
      arrivalNote = (err && err.opensOn) || "";
      render();
      return;
    }
    error = "error";
    const keep = takeBrandLogo();
    root.innerHTML = statusPage(escapeHtml(t("house_unavailable")));
    restoreBrandLogo(keep);
  }

  function refresh() {
    if (!token) {
      render();
      return;
    }
    api("/api/usvegliu/guest/state")
      .then(applyState)
      .catch(failState);
  }

  let source = null;
  let pollTimer = null;
  let retries = 0;

  function stopLive() {
    if (source) {
      source.close();
      source = null;
    }
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function startPoll() {
    if (pollTimer) return;
    pollTimer = setInterval(refresh, 8000);
  }

  function startStream() {
    if (!token || !window.EventSource) {
      startPoll();
      return;
    }
    stopLive();
    const url = "/api/usvegliu/guest/stream?token=" + encodeURIComponent(token);
    source = new EventSource(url);
    source.addEventListener("state", (event) => {
      retries = 0;
      try {
        applyState(JSON.parse(event.data));
      } catch (err) {
        refresh();
      }
    });
    source.addEventListener("expired", () => {
      stopLive();
      failState({ message: "invalid_token" });
    });
    source.onerror = () => {
      retries += 1;
      if (retries < 3) return;
      if (source) {
        source.close();
        source = null;
      }
      startPoll();
    };
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    refresh();
    pinDockFlush();
  });

  window.addEventListener("resize", pinDockFlush);
  window.addEventListener("orientationchange", () => {
    window.setTimeout(pinDockFlush, 50);
    window.setTimeout(pinDockFlush, 350);
  });
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", pinDockFlush);
  }
  window.addEventListener("pageshow", pinDockFlush);

  setupPwaInstall();
  clearOrphanDock();
  try {
    render();
    refresh();
    startStream();
  } catch (err) {
    // Never leave a blank green frame if boot throws on iOS WebKit.
    try {
      root.textContent = "";
      root.innerHTML = statusPage(escapeHtml(t("house_unavailable")));
    } catch (err2) {
      root.textContent = "Unavailable";
    }
  }
  // Re-pin after standalone chrome settles (iOS often corrects height late).
  [0, 50, 150, 400, 1000, 2000].forEach((ms) => window.setTimeout(pinDockFlush, ms));
})();
