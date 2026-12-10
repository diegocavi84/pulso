/* Pulso — interfaz sin frameworks. */

const SECTION_ORDER = [
  { slug: "internacional", title: "Internacional", kicker: "Mundo" },
  { slug: "politica", title: "Política", kicker: "Poder" },
  { slug: "deportes", title: "Deportes", kicker: "Cancha" },
  { slug: "economia", title: "Economía", kicker: "Negocios" },
  { slug: "finanzas", title: "Finanzas", kicker: "Mercados" },
];

const FALLBACK_COUNTRIES = [
  { code: "mx", name: "México", flag: "🇲🇽" },
  { code: "ar", name: "Argentina", flag: "🇦🇷" },
  { code: "co", name: "Colombia", flag: "🇨🇴" },
  { code: "cl", name: "Chile", flag: "🇨🇱" },
  { code: "es", name: "España", flag: "🇪🇸" },
  { code: "us", name: "Estados Unidos", flag: "🇺🇸" },
  { code: "pe", name: "Perú", flag: "🇵🇪" },
  { code: "ve", name: "Venezuela", flag: "🇻🇪" },
  { code: "ec", name: "Ecuador", flag: "🇪🇨" },
  { code: "uy", name: "Uruguay", flag: "🇺🇾" },
  { code: "bo", name: "Bolivia", flag: "🇧🇴" },
  { code: "py", name: "Paraguay", flag: "🇵🇾" },
  { code: "cr", name: "Costa Rica", flag: "🇨🇷" },
  { code: "pa", name: "Panamá", flag: "🇵🇦" },
  { code: "do", name: "Rep. Dominicana", flag: "🇩🇴" },
  { code: "gt", name: "Guatemala", flag: "🇬🇹" },
];

const storage = {
  get(key) {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch {
      /* almacenamiento no disponible */
    }
  },
};

const state = {
  sections: new Map(),
  countries: FALLBACK_COUNTRIES,
  countryCode: storage.get("pulso-country") || "mx",
  countryData: null,
  pending: 0,
  refreshing: false,
  lastUpdated: null,
};

const els = {
  root: document.getElementById("sections-root"),
  marketTrack: document.getElementById("market-track"),
  marketTime: document.getElementById("market-time"),
  headerDate: document.getElementById("header-date"),
  headerUpdated: document.getElementById("header-updated"),
  mastheadDate: document.getElementById("masthead-date"),
  navLinks: document.getElementById("nav-links"),
  countryPills: document.getElementById("country-pills"),
  countryContent: document.getElementById("country-content"),
  countryCount: document.getElementById("country-count"),
  themeToggle: document.getElementById("theme-toggle"),
  refresh: document.getElementById("refresh"),
  searchOpen: document.getElementById("search-open"),
  searchDialog: document.getElementById("search-dialog"),
  searchInput: document.getElementById("search-input"),
  searchClose: document.getElementById("search-close"),
  searchMeta: document.getElementById("search-meta"),
  searchResults: document.getElementById("search-results"),
  footerYear: document.getElementById("footer-year"),
};

/* --------------------------------------------------------------------------
   Utilidades
   -------------------------------------------------------------------------- */

const escapeHtml = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));

const safeHref = (value) => {
  if (!value) return "#";
  try {
    const url = new URL(value, window.location.href);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : "#";
  } catch {
    return "#";
  }
};

const safeImage = (value) => {
  try {
    const url = new URL(value, window.location.href);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : "";
  } catch {
    return "";
  }
};

const fold = (value) =>
  String(value ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();

const dateFmt = new Intl.DateTimeFormat("es-ES", {
  day: "numeric",
  month: "short",
});

const clockFmt = new Intl.DateTimeFormat("es-ES", {
  hour: "2-digit",
  minute: "2-digit",
});

const relativeTime = (value) => {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const diff = date.getTime() - Date.now();
  if (diff > 0) return "ahora";
  const abs = Math.abs(diff);
  if (abs < 60_000) return "ahora";
  if (abs < 3_600_000) return `hace ${Math.round(abs / 60_000)} min`;
  if (abs < 86_400_000) return `hace ${Math.round(abs / 3_600_000)} h`;
  if (abs < 172_800_000) return "ayer";
  if (abs < 604_800_000) return `hace ${Math.round(abs / 86_400_000)} d`;
  return dateFmt.format(date);
};

const initials = (source) => {
  const words = String(source || "Pulso")
    .replace(/[^\p{L}\p{N}\s]/gu, "")
    .split(/\s+/)
    .filter(Boolean);
  return (words.slice(0, 2).map((word) => word[0]).join("") || "P").toUpperCase();
};

const toneFor = (value) => {
  let hash = 0;
  for (const char of String(value || "")) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return hash % 6;
};

const capitalize = (value) => value ? value.charAt(0).toUpperCase() + value.slice(1) : value;

const formatMarketValue = (item) => {
  const decimals = item.kind === "crypto"
    ? (item.value >= 1000 ? 0 : 2)
    : Number(item.decimals ?? 2);
  return new Intl.NumberFormat("es-ES", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(item.value);
};

/* --------------------------------------------------------------------------
   Tema
   -------------------------------------------------------------------------- */

const applyTheme = (theme) => {
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute(
    "content",
    theme === "dark" ? "#11100e" : "#f5f2ea",
  );
  els.themeToggle.setAttribute(
    "aria-label",
    theme === "dark" ? "Cambiar a modo claro" : "Cambiar a modo oscuro",
  );
};

const initTheme = () => {
  const stored = storage.get("pulso-theme");
  const preferred = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  applyTheme(stored || preferred);

  els.themeToggle.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    storage.set("pulso-theme", next);
    applyTheme(next);
  });
};

/* --------------------------------------------------------------------------
   Fecha y estado
   -------------------------------------------------------------------------- */

const setDates = () => {
  const now = new Date();
  const long = new Intl.DateTimeFormat("es-ES", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(now);
  const short = new Intl.DateTimeFormat("es-ES", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(now).replace(/\.$/, "");

  els.headerDate.textContent = capitalize(short);
  els.mastheadDate.textContent = capitalize(long);
  els.footerYear.textContent = String(now.getFullYear());
};

const setStatusLoading = () => {
  els.headerUpdated.textContent = "Actualizando…";
  els.headerUpdated.classList.add("is-loading");
};

const setStatusUpdated = () => {
  state.lastUpdated = new Date();
  els.headerUpdated.textContent = `Actualizado ${clockFmt.format(state.lastUpdated)}`;
  els.headerUpdated.classList.remove("is-loading");
};

const beginTask = () => {
  state.pending += 1;
  setStatusLoading();
};

const endTask = () => {
  state.pending = Math.max(0, state.pending - 1);
  if (state.pending === 0) setStatusUpdated();
};

const api = async (path) => {
  const response = await fetch(path, {
    headers: { Accept: "application/json" },
    cache: "no-store",
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
};

/* --------------------------------------------------------------------------
   Esqueletos
   -------------------------------------------------------------------------- */

const skeletonCard = (featured = false) => `
  <div class="story-skeleton ${featured ? "story-skeleton--featured" : ""}" aria-hidden="true">
    <div class="story-skeleton__media skeleton-block"></div>
    <div class="story-skeleton__body">
      <div class="story-skeleton__line story-skeleton__line--short skeleton-block"></div>
      <div class="story-skeleton__line story-skeleton__line--title skeleton-block"></div>
      <div class="story-skeleton__line story-skeleton__line--title2 skeleton-block"></div>
      <div class="story-skeleton__line skeleton-block"></div>
    </div>
  </div>`;

const skeletonGrid = () => `
  <div class="stories-grid" aria-hidden="true">
    ${skeletonCard(true)}
    ${[1, 2, 3, 4, 5, 6].map(() => skeletonCard()).join("")}
  </div>`;

const renderShells = () => {
  els.root.innerHTML = "";

  SECTION_ORDER.forEach((section, index) => {
    const element = document.createElement("section");
    element.className = "news-section";
    element.id = section.slug;
    element.setAttribute("aria-labelledby", `${section.slug}-title`);
    element.innerHTML = `
      <header class="section-head">
        <div class="section-head__title">
          <span class="section-index" aria-hidden="true">${String(index + 1).padStart(2, "0")}</span>
          <h2 id="${section.slug}-title">${escapeHtml(section.title)}</h2>
          <span class="section-kicker">${escapeHtml(section.kicker)}</span>
        </div>
        <span class="section-count">Cargando…</span>
      </header>
      ${skeletonGrid()}
    `;
    els.root.appendChild(element);
  });
};

/* --------------------------------------------------------------------------
   Tarjetas
   -------------------------------------------------------------------------- */

const storyCard = (article, featured = false) => {
  const image = safeImage(article.image);
  const hasImage = Boolean(image);
  const tone = toneFor(article.id || article.link || article.title);
  const source = escapeHtml(article.source);
  const title = escapeHtml(article.title);
  const summary = article.summary ? escapeHtml(article.summary) : "";
  const href = safeHref(article.link);
  const time = escapeHtml(relativeTime(article.published));

  return `
    <article class="story ${featured ? "story--featured" : ""}">
      <a class="story__link" href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">
        <div class="story__media tone-${tone} ${hasImage ? "" : "is-missing"}">
          ${hasImage ? `<img src="${escapeHtml(image)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.closest('.story__media').classList.add('is-missing')">` : ""}
          <div class="story__fallback" aria-hidden="true">${escapeHtml(initials(article.source))}</div>
        </div>
        <div class="story__body">
          <div class="story__meta">
            <span class="story__source">${source}</span>
            <span class="story__dot" aria-hidden="true"></span>
            <time datetime="${escapeHtml(article.published)}" data-iso="${escapeHtml(article.published)}">${time}</time>
          </div>
          <h3 class="story__title">${title}</h3>
          ${summary ? `<p class="story__summary">${summary}</p>` : ""}
          <span class="story__cta">Leer en ${source}
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h13M13 6l6 6-6 6"></path></svg>
          </span>
        </div>
      </a>
    </article>`;
};

const ensureSectionGrid = (element) => {
  element.querySelector(".section-empty")?.remove();
  let grid = element.querySelector(".stories-grid");
  if (!grid) {
    grid = document.createElement("div");
    grid.className = "stories-grid";
    element.appendChild(grid);
  }
  return grid;
};

const renderSectionData = (element, data) => {
  const articles = Array.isArray(data.articles) ? data.articles : [];
  const count = element.querySelector(".section-count");
  const section = SECTION_ORDER.find((item) => item.slug === element.id);
  const title = data.title || section?.title || "Noticias";
  const heading = element.querySelector("h2");
  if (heading) heading.textContent = title;

  element.removeAttribute("aria-busy");

  if (!articles.length) {
    if (count) count.textContent = "Sin resultados";
    element.querySelector(".stories-grid")?.remove();
    const empty = document.createElement("div");
    empty.className = "section-empty";
    empty.setAttribute("role", "status");
    empty.innerHTML = `
      <p>No hay noticias disponibles en este momento. Puede que la fuente esté limitando el acceso.</p>
      <button class="text-button" type="button" data-retry="${escapeHtml(element.id)}">Reintentar</button>`;
    element.appendChild(empty);
    bindRetry(element);
    return;
  }

  const sources = Array.isArray(data.sources) ? data.sources.length : 0;
  if (count) {
    count.innerHTML = `${articles.length} historias${sources
      ? ` <span class="count-sources">· ${sources} fuentes</span>`
      : ""}`;
    count.title = sources
      ? `${articles.length} historias de ${sources} fuentes`
      : `${articles.length} historias`;
  }
  const grid = ensureSectionGrid(element);
  grid.innerHTML = articles.map((article, index) => storyCard(article, index === 0)).join("");
};

const renderSectionError = (element) => {
  const count = element.querySelector(".section-count");
  if (count) count.textContent = "No disponible";
  element.removeAttribute("aria-busy");
  element.querySelector(".stories-grid")?.remove();
  const empty = document.createElement("div");
  empty.className = "section-empty";
  empty.setAttribute("role", "status");
  empty.innerHTML = `
    <p>No se pudo conectar con las fuentes de esta sección.</p>
    <button class="text-button" type="button" data-retry="${escapeHtml(element.id)}">Reintentar</button>`;
  element.appendChild(empty);
  bindRetry(element);
};

const bindRetry = (element) => {
  element.querySelector("[data-retry]")?.addEventListener("click", (event) => {
    const slug = event.currentTarget.dataset.retry;
    const config = SECTION_ORDER.find((item) => item.slug === slug);
    if (config) loadSection(config, { refresh: true });
  });
};

/* --------------------------------------------------------------------------
   Secciones
   -------------------------------------------------------------------------- */

const loadSection = async (config, { refresh = false } = {}) => {
  const element = document.getElementById(config.slug);
  if (!element) return;
  beginTask();
  element.setAttribute("aria-busy", "true");
  try {
    const suffix = refresh ? "?refresh=1" : "";
    const data = await api(`/api/section/${config.slug}${suffix}`);
    state.sections.set(config.slug, data);
    renderSectionData(element, data);
    refreshSearchIfOpen();
  } catch (error) {
    console.error(`[pulso] ${config.slug}:`, error);
    renderSectionError(element);
  } finally {
    endTask();
  }
};

const loadSections = async ({ refresh = false } = {}) => {
  await Promise.allSettled(SECTION_ORDER.map((config) => loadSection(config, { refresh })));
};

/* --------------------------------------------------------------------------
   Mercados
   -------------------------------------------------------------------------- */

const renderMarketsSkeleton = () => {
  els.marketTrack.innerHTML = Array.from({ length: 5 }, () => '<div class="market-skeleton"></div>').join("");
};

const loadMarkets = async ({ refresh = false } = {}) => {
  beginTask();
  try {
    const suffix = refresh ? "?refresh=1" : "";
    const data = await api(`/api/markets${suffix}`);
    const items = Array.isArray(data.items) ? data.items : [];

    if (!items.length) {
      els.marketTrack.innerHTML = '<span class="market-item__name">Datos de mercado no disponibles</span>';
      els.marketTime.textContent = "Sin datos";
      return;
    }

    els.marketTrack.innerHTML = items.map((item) => {
      const change = Number(item.changePct);
      const hasChange = item.changePct !== null && Number.isFinite(change);
      const direction = !hasChange ? "" : change > 0 ? "is-up" : change < 0 ? "is-down" : "";
      const sign = hasChange && change > 0 ? "+" : "";
      const changeText = hasChange
        ? `${sign}${new Intl.NumberFormat("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(change)} %`
        : "";
      return `
        <span class="market-item" title="${escapeHtml(item.label)}">
          <span class="market-item__name">${escapeHtml(item.label)}</span>
          <span class="market-item__value">${formatMarketValue(item)}</span>
          ${hasChange ? `<span class="market-item__change ${direction}">${changeText}</span>` : ""}
        </span>`;
    }).join("");

    els.marketTime.textContent = data.generatedAt
      ? `Actualizado ${clockFmt.format(new Date(data.generatedAt))}`
      : "Datos con retraso";
  } catch (error) {
    console.error("[pulso] markets:", error);
    els.marketTrack.innerHTML = '<span class="market-item__name">Datos de mercado no disponibles</span>';
    els.marketTime.textContent = "Sin datos";
  } finally {
    endTask();
  }
};

/* --------------------------------------------------------------------------
   Países
   -------------------------------------------------------------------------- */

const getCountry = (code) => state.countries.find((country) => country.code === code);

const renderCountryPills = () => {
  if (!state.countries.some((country) => country.code === state.countryCode)) {
    state.countryCode = state.countries[0]?.code || "mx";
  }
  els.countryPills.innerHTML = state.countries.map((country) => `
    <button
      class="country-pill ${country.code === state.countryCode ? "is-active" : ""}"
      type="button"
      data-code="${escapeHtml(country.code)}"
      aria-pressed="${country.code === state.countryCode}"
    >
      <span class="country-code" aria-hidden="true">${escapeHtml(String(country.code).toUpperCase())}</span>
      ${escapeHtml(country.name)}
    </button>`).join("");
};

const updatePillState = () => {
  els.countryPills.querySelectorAll(".country-pill").forEach((button) => {
    const active = button.dataset.code === state.countryCode;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
  });
};

const countrySkeleton = () => `
  <div class="country-list" aria-hidden="true">
    ${Array.from({ length: 6 }, () => '<div class="country-row skeleton-row"></div>').join("")}
  </div>`;

const renderCountry = (data) => {
  const articles = Array.isArray(data.articles) ? data.articles : [];
  const country = getCountry(data.country) || {
    name: data.name,
    flag: data.flag,
  };

  if (!articles.length) {
    els.countryCount.textContent = "Sin resultados";
    els.countryContent.innerHTML = `
      <div class="section-empty" role="status">
        <p>No hay titulares disponibles para esta edición ahora mismo.</p>
        <button class="text-button" type="button" id="country-retry">Reintentar</button>
      </div>`;
    document.getElementById("country-retry")?.addEventListener("click", () => {
      loadCountry(state.countryCode, { refresh: true });
    });
    return;
  }

  els.countryCount.textContent = `${articles.length} historias`;

  const rows = articles.map((article, index) => {
    const image = safeImage(article.image);
    const summary = article.summary ? `<p class="country-row__summary">${escapeHtml(article.summary)}</p>` : "";
    return `
      <a class="country-row" href="${escapeHtml(safeHref(article.link))}" target="_blank" rel="noopener noreferrer">
        <span class="country-row__rank" aria-hidden="true">${String(index + 1).padStart(2, "0")}</span>
        <span class="country-row__content">
          <span class="country-row__meta">
            <span class="country-row__source">${escapeHtml(article.source)}</span>
            <span class="country-row__dot" aria-hidden="true"></span>
            <time datetime="${escapeHtml(article.published)}" data-iso="${escapeHtml(article.published)}">${escapeHtml(relativeTime(article.published))}</time>
          </span>
          <h3 class="country-row__title">${escapeHtml(article.title)}</h3>
          ${summary}
        </span>
        ${image ? `<img class="country-row__thumb" src="${escapeHtml(image)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.hidden=true">` : ""}
      </a>`;
  }).join("");

  els.countryContent.innerHTML = `
    <div class="country-title">
      <span class="country-code" aria-hidden="true">${escapeHtml(String(data.country || "").toUpperCase())}</span>
      <h3>Titulares de ${escapeHtml(country.name)}</h3>
      <span class="country-title__meta">Actualizado ${data.generatedAt ? clockFmt.format(new Date(data.generatedAt)) : "ahora"}</span>
    </div>
    <div class="country-list">${rows}</div>`;
};

const loadCountry = async (code, { refresh = false } = {}) => {
  const country = getCountry(code);
  if (!country) return;
  state.countryCode = code;
  storage.set("pulso-country", code);
  updatePillState();
  els.countryCount.textContent = "Cargando…";
  els.countryContent.innerHTML = countrySkeleton();
  beginTask();

  try {
    const suffix = refresh ? "?refresh=1" : "";
    const data = await api(`/api/country/${code}${suffix}`);
    state.countryData = data;
    renderCountry(data);
    refreshSearchIfOpen();
  } catch (error) {
    console.error(`[pulso] country ${code}:`, error);
    els.countryCount.textContent = "No disponible";
    els.countryContent.innerHTML = `
      <div class="section-empty" role="status">
        <p>No se pudo cargar la edición de ${escapeHtml(country.name)}.</p>
        <button class="text-button" type="button" id="country-retry">Reintentar</button>
      </div>`;
    document.getElementById("country-retry")?.addEventListener("click", () => loadCountry(code, { refresh: true }));
  } finally {
    endTask();
  }
};

const initCountries = async () => {
  try {
    const meta = await api("/api/meta");
    if (Array.isArray(meta.countries) && meta.countries.length) {
      state.countries = meta.countries;
    }
  } catch (error) {
    console.warn("[pulso] meta:", error);
  }

  renderCountryPills();
  const code = getCountry(state.countryCode) ? state.countryCode : (state.countries[0]?.code || "mx");
  loadCountry(code);

  els.countryPills.addEventListener("click", (event) => {
    const button = event.target.closest(".country-pill");
    if (!button) return;
    const code = button.dataset.code;
    if (code && code !== state.countryCode) loadCountry(code);
  });
};

/* --------------------------------------------------------------------------
   Buscador
   -------------------------------------------------------------------------- */

const collectArticles = () => {
  const articles = [];
  for (const [slug, data] of state.sections.entries()) {
    const section = SECTION_ORDER.find((item) => item.slug === slug);
    for (const article of data.articles || []) {
      articles.push({ ...article, _section: section?.title || slug });
    }
  }
  if (state.countryData?.articles) {
    for (const article of state.countryData.articles) {
      articles.push({ ...article, _section: getCountry(state.countryData.country)?.name || state.countryData.name });
    }
  }
  return articles.sort((a, b) => new Date(b.published) - new Date(a.published));
};

const renderSearch = (query = "") => {
  const term = fold(query).trim();
  const all = collectArticles();
  let results;

  if (!all.length) {
    const loading = state.pending > 0;
    els.searchMeta.textContent = loading ? "Cargando titulares…" : "Sin titulares";
    els.searchResults.innerHTML = `
      <div class="search-empty">
        <p><strong>${loading ? "Un momento" : "Nada por aquí"}</strong>${
          loading
            ? "Los titulares están llegando. Prueba de nuevo en unos segundos."
            : "No hay titulares cargados para buscar."
        }</p>
      </div>`;
    return;
  }

  if (!term) {
    results = all.slice(0, 6);
    els.searchMeta.textContent = "Titulares recientes";
  } else {
    const words = term.split(/\s+/).filter(Boolean);
    results = all.filter((article) => {
      const haystack = fold(`${article.title} ${article.summary} ${article.source} ${article._section}`);
      return words.every((word) => haystack.includes(word));
    }).slice(0, 30);
    els.searchMeta.textContent = `${results.length} ${results.length === 1 ? "resultado" : "resultados"}`;
  }

  if (!results.length) {
    els.searchResults.innerHTML = `
      <div class="search-empty">
        <p><strong>Sin coincidencias</strong>Prueba con otra palabra o revisa las secciones mientras terminan de cargar.</p>
      </div>`;
    return;
  }

  els.searchResults.innerHTML = results.map((article) => `
    <a class="search-result" href="${escapeHtml(safeHref(article.link))}" target="_blank" rel="noopener noreferrer">
      <span class="search-result__meta">
        <span class="search-result__section">${escapeHtml(article._section)}</span>
        <span class="search-result__dot" aria-hidden="true"></span>
        <span class="search-result__source">${escapeHtml(article.source)}</span>
        <span class="search-result__dot" aria-hidden="true"></span>
        <time datetime="${escapeHtml(article.published)}">${escapeHtml(relativeTime(article.published))}</time>
      </span>
      <span class="search-result__title">${escapeHtml(article.title)}</span>
    </a>`).join("");
};

const refreshSearchIfOpen = () => {
  if (els.searchDialog.open) renderSearch(els.searchInput.value);
};

const openSearch = () => {
  if (typeof els.searchDialog.showModal === "function") {
    if (!els.searchDialog.open) els.searchDialog.showModal();
  } else {
    els.searchDialog.setAttribute("open", "");
  }
  els.searchInput.value = "";
  renderSearch("");
  window.setTimeout(() => els.searchInput.focus(), 30);
};

const closeSearch = () => {
  if (typeof els.searchDialog.close === "function" && els.searchDialog.open) {
    els.searchDialog.close();
  } else {
    els.searchDialog.removeAttribute("open");
  }
};

const initSearch = () => {
  els.searchOpen.addEventListener("click", openSearch);
  els.searchClose.addEventListener("click", closeSearch);
  els.searchInput.addEventListener("input", (event) => renderSearch(event.target.value));
  els.searchDialog.addEventListener("click", (event) => {
    if (event.target === els.searchDialog) closeSearch();
  });
  els.searchDialog.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      closeSearch();
    }
  });
  els.searchResults.addEventListener("click", (event) => {
    if (event.target.closest(".search-result")) closeSearch();
  });

  document.addEventListener("keydown", (event) => {
    const target = event.target;
    const isTyping = target instanceof HTMLElement && (
      target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable
    );

    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      openSearch();
    } else if (event.key === "/" && !isTyping) {
      event.preventDefault();
      openSearch();
    }
  });
};

/* --------------------------------------------------------------------------
   Scrollspy
   -------------------------------------------------------------------------- */

const initScrollspy = () => {
  const links = Array.from(els.navLinks.querySelectorAll("a[data-nav]"));
  const sections = ["portada", ...SECTION_ORDER.map((item) => item.slug), "paises"];
  let ticking = false;

  const update = () => {
    const marker = window.scrollY + 155;
    let current = "portada";
    for (const id of sections) {
      const element = document.getElementById(id);
      if (element && element.getBoundingClientRect().top + window.scrollY <= marker) {
        current = id;
      }
    }
    links.forEach((link) => {
      const active = link.dataset.nav === current;
      link.classList.toggle("is-active", active);
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    ticking = false;
  };

  window.addEventListener("scroll", () => {
    if (!ticking) {
      ticking = true;
      window.requestAnimationFrame(update);
    }
  }, { passive: true });

  update();
};

/* --------------------------------------------------------------------------
   Refresco y arranque
   -------------------------------------------------------------------------- */

const refreshAll = async () => {
  if (state.refreshing) return;
  state.refreshing = true;
  els.refresh.classList.add("is-spinning");
  els.refresh.disabled = true;

  try {
    await Promise.allSettled([
      loadSections({ refresh: true }),
      loadMarkets({ refresh: true }),
      loadCountry(state.countryCode, { refresh: true }),
    ]);
  } finally {
    state.refreshing = false;
    els.refresh.classList.remove("is-spinning");
    els.refresh.disabled = false;
  }
};

const initRelativeTimes = () => {
  window.setInterval(() => {
    document.querySelectorAll("time[data-iso]").forEach((element) => {
      element.textContent = relativeTime(element.dataset.iso);
    });
  }, 60_000);
};

const init = () => {
  setDates();
  initTheme();
  initSearch();
  initScrollspy();
  initRelativeTimes();
  renderShells();
  renderMarketsSkeleton();
  els.refresh.addEventListener("click", refreshAll);

  // Meta y países se cargan en paralelo con las primeras secciones.
  initCountries();
  loadSections();
  loadMarkets();
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init, { once: true });
} else {
  init();
}
