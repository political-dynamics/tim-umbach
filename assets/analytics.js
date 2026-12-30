(() => {
  const id = "G-1CTG51C363";
  const key = "analytics-choice";
  const lifetime = 180 * 86400;
  let active = false;

  function readChoice() {
    try {
      const choice = JSON.parse(localStorage.getItem(key));
      if (choice?.until > Date.now()) return choice.allow;
      localStorage.removeItem(key);
    } catch { /* Storage may be disabled. Ask again on the next page. */ }
  }

  function gtag() {
    window.dataLayer.push(arguments);
  }

  function start() {
    if (active) return;
    active = true;
    window["ga-disable-" + id] = false;
    window.dataLayer = window.dataLayer || [];
    gtag("consent", "default", {
      analytics_storage: "granted", ad_storage: "denied",
      ad_user_data: "denied", ad_personalization: "denied"
    });
    gtag("js", new Date());
    const options = {
      allow_google_signals: false,
      allow_ad_personalization_signals: false,
      cookie_expires: lifetime,
      cookie_update: false
    };
    const params = new URLSearchParams(location.search);
    const ref = params.get("ref");
    if (ref && /^[a-z0-9_-]{1,48}$/i.test(ref) && !params.has("utm_source")) {
      options.campaign_source = ref;
      options.campaign_medium = "referral";
    }
    gtag("config", id, options);
    const script = document.createElement("script");
    script.async = true;
    script.src = "https://www.googletagmanager.com/gtag/js?id=" + id;
    document.head.append(script);
  }

  function stop() {
    window["ga-disable-" + id] = true;
    for (const name of ["_ga", "_ga_" + id.slice(2)]) {
      for (const domain of ["", "; Domain=tim-umbach.de"]) {
        document.cookie = name + "=; Max-Age=0; Path=/" + domain;
      }
    }
    if (active) location.reload();
  }

  document.addEventListener("click", event => {
    if (!active) return;
    const link = event.target.closest("a[href]");
    if (!link) return;
    const cv = link.pathname.match(/\/tim-umbach-cv-(en|de)\.pdf$/);
    if (cv) {
      gtag("event", "cv_click", {
        cv_language: cv[1], cv_action: link.hasAttribute("download") ? "download" : "open"
      });
    } else if (link.protocol === "mailto:" || link.matches(".contact-card, [href='contact.html']")) {
      const method = link.protocol === "mailto:" ? "email" :
        link.hostname === location.hostname ? "contact_page" : link.hostname;
      gtag("event", "contact_click", { method });
    }
  });

  const settings = document.createElement("button");
  settings.className = "analytics-settings";
  settings.textContent = "Analytics settings";
  document.querySelector(".site-footer").append(settings);
  const panel = document.createElement("section");
  panel.className = "analytics-panel";
  panel.lang = settings.lang = "en";
  panel.setAttribute("aria-label", "Analytics settings");
  panel.innerHTML = `
    <p>May I use Google Analytics cookies to see where visitors come from and which pages and links they use?
      <a href="impressum.html#analytics-info" target="_blank" rel="noopener">Privacy details ↗</a></p>
    <div><button type="button">Decline</button><button type="button">Accept</button></div>`;
  document.body.append(panel);
  const [decline, accept] = panel.querySelectorAll("button");
  settings.onclick = () => {
    panel.hidden = false;
    decline.focus();
  };

  function apply(allow) {
    panel.hidden = typeof allow === "boolean";
    if (allow === true) start();
    else if (allow === false || active) stop();
  }

  function choose(allow) {
    try {
      localStorage.setItem(key, JSON.stringify({ allow, until: Date.now() + lifetime * 1000 }));
    } catch { /* The choice applies to this page only. */ }
    if (panel.matches(":focus-within")) settings.focus({ preventScroll: true });
    apply(allow);
  }
  decline.onclick = () => choose(false);
  accept.onclick = () => choose(true);
  window.addEventListener("storage", event => {
    if (event.key === key || event.key === null) apply(readChoice());
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted) apply(readChoice());
  });
  apply(readChoice());
})();
