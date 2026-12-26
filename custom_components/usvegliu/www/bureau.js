(function () {
  const root = document.getElementById("app");
  const boot = window.__USVEGLIU_BUREAU__ || {};
  const locale = boot.locale === "en" ? "en" : "fr";
  const copy = {
    fr: {
      title: "Bureau",
      lede: "Séjours, lien Maison et message à envoyer.",
      password: "Mot de passe",
      enter: "Entrer",
      bad: "Mot de passe incorrect.",
      locked: "Trop d'essais. Réessayez dans un quart d'heure.",
      refresh: "Relire le calendrier",
      logout: "Quitter",
      empty: "Aucun séjour ouvert. Ajoutez-le au calendrier, puis relisez.",
      back: "Tous les séjours",
      link: "Lien Maison",
      open: "Ouvrir",
      copy: "Copier",
      copied: "Copié",
      wifi: "Wi-Fi",
      door: "Porte",
      revoked: "révoqué",
      message: "Message à envoyer",
      resend: "Renvoyer le message",
      resent: "Message renvoyé.",
      early: "Le lien s'ouvre le jour d'arrivée. Les codes sont déjà dans le message.",
      mailOff: "Aucun envoi automatique. Copiez le message.",
      sent: "Mail déjà envoyé.",
      busy: "Lecture du calendrier…",
      fail: "Action impossible pour le moment.",
    },
    en: {
      title: "Desk",
      lede: "Stays, home app link, and the message to send.",
      password: "Password",
      enter: "Enter",
      bad: "Wrong password.",
      locked: "Too many tries. Try again in fifteen minutes.",
      refresh: "Reload calendar",
      logout: "Sign out",
      empty: "No open stay. Add it to the calendar, then reload.",
      back: "All stays",
      link: "Home app link",
      open: "Open",
      copy: "Copy",
      copied: "Copied",
      wifi: "Wi-Fi",
      door: "Door",
      revoked: "revoked",
      message: "Message to send",
      resend: "Send the message again",
      resent: "Message sent again.",
      early: "The link opens on arrival day. The codes are already in the message.",
      mailOff: "No automatic send. Copy the message.",
      sent: "Mail already sent.",
      busy: "Reading the calendar…",
      fail: "This action is not available right now.",
    },
  }[locale];

  let stays = [];
  let mailConfigured = false;
  let openId = "";
  let note = "";
  let error = "";
  let busy = false;

  function t(key) {
    return copy[key] || key;
  }

  function api(path, options) {
    return fetch(path, {
      ...options,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-Usvegliu-Bureau": "1",
        ...(options && options.headers),
      },
    }).then(async (res) => {
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const err = new Error(body.error || "error");
        err.status = res.status;
        throw err;
      }
      return body;
    });
  }

  function esc(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function stayById(id) {
    return stays.find((item) => item.reservation_id === id) || null;
  }

  function loginView() {
    root.innerHTML = `<main class="wrap">
      <h1>${esc(boot.brand || t("title"))}</h1>
      <p class="lede">${esc(t("lede"))}</p>
      <form class="card" id="login">
        <label for="password">${esc(t("password"))}</label>
        <input id="password" name="password" type="password" autocomplete="current-password" />
        ${error ? `<p class="error">${esc(error)}</p>` : ""}
        <p><button class="primary" type="submit">${esc(t("enter"))}</button></p>
      </form>
    </main>`;
    root.querySelector("#login").addEventListener("submit", (event) => {
      event.preventDefault();
      const password = root.querySelector("#password").value;
      api("/api/usvegliu/bureau/login", {
        method: "POST",
        body: JSON.stringify({ password }),
      })
        .then(() => load())
        .catch((err) => {
          error = err.status === 429 ? t("locked") : t("bad");
          loginView();
        });
    });
  }

  function listView() {
    const cards = stays
      .map(
        (stay) => `<article class="card">
          <button class="stay" type="button" data-open="${esc(stay.reservation_id)}">
            <div class="role">${esc(stay.role_label || "")}</div>
            <div class="name">${esc(stay.guest || "—")}</div>
            <div class="meta">${esc(stay.sejour_libelle || "")}</div>
          </button>
        </article>`
      )
      .join("");
    root.innerHTML = `<main class="wrap">
      <div class="top">
        <div>
          <h1>${esc(boot.brand || t("title"))}</h1>
          <p class="lede">${esc(t("lede"))}</p>
        </div>
        <div class="actions">
          <button type="button" data-act="refresh" ${busy ? "disabled" : ""}>${esc(busy ? t("busy") : t("refresh"))}</button>
          <button type="button" data-act="logout">${esc(t("logout"))}</button>
        </div>
      </div>
      ${note ? `<p class="hint">${esc(note)}</p>` : ""}
      ${error ? `<p class="error">${esc(error)}</p>` : ""}
      ${cards || `<p class="hint">${esc(t("empty"))}</p>`}
    </main>`;
    bind();
  }

  function detailView(stay) {
    const wifi = stay.voucher_revoked ? t("revoked") : stay.voucher_code || "—";
    const door = stay.nuki_revoked ? t("revoked") : stay.nuki_code || "—";
    const mailNote = !mailConfigured
      ? t("mailOff")
      : stay.welcome_mail_sent
        ? t("sent")
        : "";
    root.innerHTML = `<main class="wrap">
      <button class="back" type="button" data-act="back">${esc(t("back"))}</button>
      <div class="role">${esc(stay.role_label || "")}</div>
      <h1>${esc(stay.guest || "—")}</h1>
      <p class="lede">${esc(stay.sejour_libelle || "")}</p>
      ${stay.acces_actif ? "" : `<p class="hint">${esc(t("early"))}</p>`}
      ${note ? `<p class="hint">${esc(note)}</p>` : ""}
      ${error ? `<p class="error">${esc(error)}</p>` : ""}
      <section class="card">
        <div class="row"><span>${esc(t("link"))}</span>
          <span class="actions">
            ${stay.lien_maison ? `<a href="${esc(stay.lien_maison)}">${esc(t("open"))}</a>` : ""}
            <button type="button" data-copy="${esc(stay.lien_maison || "")}">${esc(t("copy"))}</button>
          </span>
        </div>
        <div class="row"><span>${esc(t("wifi"))}</span><code>${esc(stay.wifi_ssid || "")} · ${esc(wifi)}</code></div>
        <div class="row"><span>${esc(t("door"))}</span><code>${esc(door)}</code></div>
      </section>
      <section class="card">
        <div class="row"><strong>${esc(t("message"))}</strong>
          <button type="button" data-copy-message="1">${esc(t("copy"))}</button>
        </div>
        ${mailNote ? `<p class="hint">${esc(mailNote)}</p>` : ""}
        <textarea readonly>${esc(stay.message_invite || "")}</textarea>
        <p><button type="button" data-act="resend" ${busy ? "disabled" : ""}>${esc(t("resend"))}</button></p>
      </section>
    </main>`;
    bind();
  }

  function render() {
    const stay = openId ? stayById(openId) : null;
    if (stay) detailView(stay);
    else listView();
  }

  function bind() {
    root.querySelectorAll("[data-open]").forEach((button) => {
      button.addEventListener("click", () => {
        openId = button.getAttribute("data-open") || "";
        note = "";
        error = "";
        render();
      });
    });
    root.querySelectorAll("[data-act]").forEach((button) => {
      button.addEventListener("click", () => onAction(button.getAttribute("data-act") || ""));
    });
    root.querySelectorAll("[data-copy]").forEach((button) => {
      button.addEventListener("click", () => copyText(button.getAttribute("data-copy") || ""));
    });
    const messageBtn = root.querySelector("[data-copy-message]");
    if (messageBtn) {
      messageBtn.addEventListener("click", () => {
        const stay = stayById(openId);
        copyText((stay && stay.message_invite) || "");
      });
    }
  }

  function copyText(value) {
    if (!value) return;
    const done = () => {
      note = t("copied");
      render();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(value).then(done).catch(() => {});
      return;
    }
    done();
  }

  function onAction(act) {
    error = "";
    note = "";
    if (act === "back") {
      openId = "";
      render();
      return;
    }
    if (act === "logout") {
      api("/api/usvegliu/bureau/logout", { method: "POST", body: "{}" }).finally(() => {
        stays = [];
        openId = "";
        loginView();
      });
      return;
    }
    if (act === "refresh") {
      busy = true;
      render();
      api("/api/usvegliu/bureau/refresh", { method: "POST", body: "{}" })
        .then((body) => {
          stays = body.stays || [];
          mailConfigured = Boolean(body.mail_configured);
          busy = false;
          render();
        })
        .catch(() => {
          busy = false;
          error = t("fail");
          render();
        });
      return;
    }
    if (act === "resend") {
      busy = true;
      render();
      api("/api/usvegliu/bureau/resend", {
        method: "POST",
        body: JSON.stringify({ reservation_id: openId }),
      })
        .then((body) => {
          stays = body.stays || [];
          mailConfigured = Boolean(body.mail_configured);
          busy = false;
          note = t("resent");
          render();
        })
        .catch(() => {
          busy = false;
          error = t("fail");
          render();
        });
    }
  }

  function load() {
    return api("/api/usvegliu/bureau/state")
      .then((body) => {
        stays = body.stays || [];
        mailConfigured = Boolean(body.mail_configured);
        error = "";
        render();
      })
      .catch((err) => {
        if (err.status === 401) {
          loginView();
          return;
        }
        error = t("fail");
        loginView();
      });
  }

  load();
})();
