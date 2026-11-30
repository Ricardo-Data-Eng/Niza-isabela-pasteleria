
(() => {
  "use strict";

  const STORAGE_KEY = "niza_cookie_consent_v1";
  const GA_ID = "G-QT5RQNE6CK";

  // Pendiente: identificador real de Meta.
  // Mientras este vacío, el píxel NO se instalará.
  const META_ID = "2516173828792259";

  const PUBLIC_PAGES = new Set([
    "",
    "index.html",
    "catalogo.html",
    "cursos.html",
    "producto.html",
    "nosotros.html",
    "contacto.html"
  ]);

  const currentPage = window.location.pathname
    .split("/")
    .pop()
    .toLowerCase();

  let consent = readConsent();
  let gaStarted = false;
  let metaStarted = false;

  function readConsent() {
    try {
      const value = JSON.parse(
        localStorage.getItem(STORAGE_KEY)
      );

      if (
        value?.version === 1 &&
        typeof value.analytics === "boolean" &&
        typeof value.marketing === "boolean"
      ) {
        return value;
      }
    } catch (_) {}

    return null;
  }

  function addScript(url) {
    const script = document.createElement("script");
    script.async = true;
    script.src = url;
    document.head.appendChild(script);
  }

  function startAnalytics() {
    if (gaStarted || !PUBLIC_PAGES.has(currentPage)) {
      return;
    }

    gaStarted = true;

    window.dataLayer = window.dataLayer || [];
    window.gtag = window.gtag || function () {
      window.dataLayer.push(arguments);
    };

    // GA4 solo se carga con autorización de analítica.
    // No habilitamos cookies publicitarias de Google.
    window.gtag("consent", "default", {
      analytics_storage: "granted",
      ad_storage: "denied",
      ad_user_data: "denied",
      ad_personalization: "denied"
    });

    window.gtag("js", new Date());

    window.gtag("config", GA_ID, {
      page_location:
        location.origin + location.pathname
    });

    addScript(
      "https://www.googletagmanager.com/gtag/js?id=" +
      encodeURIComponent(GA_ID)
    );
  }

  function startMeta() {
    if (
      metaStarted ||
      !META_ID ||
      !PUBLIC_PAGES.has(currentPage)
    ) {
      return;
    }

    metaStarted = true;

    const fbq = function () {
      if (fbq.callMethod) {
        fbq.callMethod.apply(fbq, arguments);
      } else {
        fbq.queue.push(arguments);
      }
    };

    fbq.queue = [];
    fbq.loaded = true;
    fbq.version = "2.0";
    fbq.push = fbq;

    window.fbq = fbq;
    window._fbq = fbq;

    addScript(
      "https://connect.facebook.net/en_US/fbevents.js"
    );

    fbq("init", META_ID);
    fbq("track", "PageView");
  }

  function startAllowedServices() {
    if (!consent) return;

    if (consent.analytics) {
      startAnalytics();
    }

    if (consent.marketing) {
      startMeta();
    }
  }

  function saveConsent(analytics, marketing) {
    const needsReload =
      (gaStarted && !analytics) ||
      (metaStarted && !marketing);

    consent = {
      version: 1,
      analytics: Boolean(analytics),
      marketing: Boolean(marketing),
      updatedAt: new Date().toISOString()
    };

    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify(consent)
      );
    } catch (_) {}

    if (needsReload) {
      // Detiene los scripts que ya estaban cargados.
      location.reload();
      return;
    }

    startAllowedServices();
    document.getElementById("niza-cookie-banner").hidden = true;
  }

  function openPreferences() {
    const banner =
      document.getElementById("niza-cookie-banner");

    document.getElementById("niza-analytics").checked =
      consent?.analytics ?? false;

    document.getElementById("niza-marketing").checked =
      consent?.marketing ?? false;

    banner.hidden = false;
  }

  function initBanner() {
    document.body.insertAdjacentHTML("beforeend", `
      <section
        id="niza-cookie-banner"
        class="niza-cookie-banner"
        aria-labelledby="niza-cookie-title"
        hidden
      >
        <div class="niza-cookie-heading">
          <span class="niza-cookie-symbol"
            aria-hidden="true">🍪</span>
          <div>
            <h2 id="niza-cookie-title">
              Un toque dulce de privacidad
            </h2>
            <small>Niza Isabela Pastelería</small>
          </div>
        </div>

        <p>
          Usamos tecnologías necesarias para que
          nuestra tienda funcione. Con tu permiso,
          también usamos herramientas de analítica
          y publicidad para mejorar tu experiencia.
        </p>

        <a class="niza-cookie-link"
           href="aviso-privacidad.html">
          Consulta nuestro aviso de privacidad
        </a>

        <div id="niza-cookie-options"
             class="niza-cookie-options" hidden>

          <div class="niza-cookie-required">
            <span>Cookies necesarias</span>
            <strong>Siempre activas</strong>
          </div>

          <label>
            <span>Google Analytics</span>
            <input type="checkbox"
                   id="niza-analytics">
          </label>

          <label>
            <span>Publicidad de Meta</span>
            <input type="checkbox"
                   id="niza-marketing">
          </label>

          <button type="button"
                  id="niza-save-cookies">
            Guardar preferencias
          </button>
        </div>

        <div class="niza-cookie-actions">
          <button type="button"
                  id="niza-accept-cookies">
            Aceptar todas
          </button>

          <button type="button"
                  id="niza-reject-cookies">
            Rechazar opcionales
          </button>

          <button type="button"
                  id="niza-customize-cookies">
            Personalizar
          </button>
        </div>
      </section>

      <button
        type="button"
        id="niza-open-cookies"
        class="niza-cookie-trigger">
        <span aria-hidden="true">⚙</span>
        Privacidad
      </button>
    `);

    const banner =
      document.getElementById("niza-cookie-banner");

    const options =
      document.getElementById("niza-cookie-options");

    document.getElementById("niza-accept-cookies")
      .addEventListener("click", () => {
        saveConsent(true, true);
      });

    document.getElementById("niza-reject-cookies")
      .addEventListener("click", () => {
        saveConsent(false, false);
      });

    const customizeBtn =
      document.getElementById("niza-customize-cookies");

    customizeBtn.setAttribute("aria-expanded", "false");

    customizeBtn.addEventListener("click", () => {
      options.hidden = !options.hidden;

      customizeBtn.textContent = options.hidden
        ? "Personalizar"
        : "Ocultar opciones";

      customizeBtn.setAttribute(
        "aria-expanded",
        String(!options.hidden)
      );
    });

    document.getElementById("niza-save-cookies")
      .addEventListener("click", () => {
        saveConsent(
          document.getElementById("niza-analytics").checked,
          document.getElementById("niza-marketing").checked
        );
      });

    document.getElementById("niza-open-cookies")
      .addEventListener("click", openPreferences);

    if (!consent) {
      banner.hidden = false;
    } else {
      startAllowedServices();
    }
  }

  document.addEventListener(
    "DOMContentLoaded",
    initBanner
  );

  // Interfaz para eventos comerciales futuros.
  window.NizaConsent = {
    getPreferences: () => consent
      ? { ...consent }
      : null,

    trackMetaEvent: (eventName, parameters = {}) => {
      // Nunca registrar eventos sin consentimiento.
      if (
        !consent?.marketing ||
        !metaStarted ||
        typeof window.fbq !== "function"
      ) {
        return false;
      }

      try {
        window.fbq("track", eventName, parameters);
        return true;
      } catch (error) {
        console.warn("No se pudo registrar el evento de Meta.");
        return false;
      }
    }
  };
})();
