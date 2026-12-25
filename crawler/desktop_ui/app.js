// The webview window has no built-in Cmd+R, so reload the app ourselves.
window.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key && event.key.toLowerCase() === "r") {
    event.preventDefault();
    window.location.reload();
  }
});

// Same reload as Cmd+R, for anyone who misses the keyboard shortcut.
document.getElementById("refreshBtn")?.addEventListener("click", () => {
  window.location.reload();
});

const state = {
  running: false,
  activeSiteId: "",
  phase: "idle",
  pages: new Map(),
  listings: new Map(),
  discovered: [],
  errors: [],
  sites: [],
  types: [],
  groups: [],
  activeGroup: "",
  expandedGroups: [],
  statusFilter: "all",
  editingGroupId: "",
  confirmingGroupDelete: false,
  editingSiteId: "",
  editingKinds: [],
  editingTypeId: "",
  deletingSite: false,
  deletingType: false,
  addingType: false,
  confirmingTypeId: "",
  selectedSite: null,
  followLive: true,
  viewingPrevious: false,
  engineRunning: false,
  resultsToken: 0,
  scope: "site",
  intent: "",
  startUrl: "",
  lastCrawl: null,
  adHocCrawl: false,
  declinedSaveHosts: [],
  runStartedAt: 0,
  runEndedAt: 0,
  terminalPinned: true,
  stopRequested: false,
  displayPhoto: true,
  listingsPerRow: 4,
  skipCrawled: true,
  bypassMode: false,
  theme: "system",
  blocked: false,
  emails: [],
  phones: [],
  draggingSiteId: "",
  suppressSiteClick: false,
  catalogStats: null,
  scopeOverride: false,
  groupScan: null,
  groupQueries: {},
};

const els = {
  hud: document.getElementById("hud"),
  hudKicker: document.getElementById("hudKicker"),
  hudPhase: document.getElementById("hudPhase"),
  hudHost: document.getElementById("hudHost"),
  phaseList: document.getElementById("phaseList"),
  phaseLabel: document.getElementById("phaseLabel"),
  enginePill: document.getElementById("enginePill"),
  engineText: document.getElementById("engineText"),
  sourceList: document.getElementById("sourceList"),
  categoryList: document.getElementById("categoryList"),
  categoryQueryField: document.getElementById("categoryQueryField"),
  categoryQueryLabel: document.getElementById("categoryQueryLabel"),
  categoryQuery: document.getElementById("categoryQuery"),
  setupScopeLabel: document.getElementById("setupScopeLabel"),
  addSiteBtn: document.getElementById("addSiteBtn"),
  addGroupBtn: document.getElementById("addGroupBtn"),
  groupTools: document.getElementById("groupTools"),
  renameGroupBtn: document.getElementById("renameGroupBtn"),
  deleteGroupBtn: document.getElementById("deleteGroupBtn"),
  groupEditor: document.getElementById("groupEditor"),
  groupNameInput: document.getElementById("groupNameInput"),
  groupSaveBtn: document.getElementById("groupSaveBtn"),
  groupCancelBtn: document.getElementById("groupCancelBtn"),
  groupDeleteConfirm: document.getElementById("groupDeleteConfirm"),
  groupDeleteNotice: document.getElementById("groupDeleteNotice"),
  groupDeleteCancel: document.getElementById("groupDeleteCancel"),
  groupDeleteYes: document.getElementById("groupDeleteYes"),
  groupError: document.getElementById("groupError"),
  statusFilters: document.getElementById("statusFilters"),
  siteGroup: document.getElementById("siteGroup"),
  settingsBtn: document.getElementById("settingsBtn"),
  modalBackdrop: document.getElementById("modalBackdrop"),
  typeSettings: document.getElementById("typeSettings"),
  typeSettingsClose: document.getElementById("typeSettingsClose"),
  typeList: document.getElementById("typeList"),
  typeName: document.getElementById("typeName"),
  typeAdd: document.getElementById("typeAdd"),
  typeError: document.getElementById("typeError"),
  siteEditor: document.getElementById("siteEditor"),
  siteEditorKicker: document.getElementById("siteEditorKicker"),
  siteEditorTitle: document.getElementById("siteEditorTitle"),
  siteEditorClose: document.getElementById("siteEditorClose"),
  siteName: document.getElementById("siteName"),
  siteTagPicker: document.getElementById("siteTagPicker"),
  siteTagChips: document.getElementById("siteTagChips"),
  siteTagSearch: document.getElementById("siteTagSearch"),
  siteTagSuggest: document.getElementById("siteTagSuggest"),
  siteUrl: document.getElementById("siteUrl"),
  siteCrawlUrl: document.getElementById("siteCrawlUrl"),
  sitePatterns: document.getElementById("sitePatterns"),
  siteInclude: document.getElementById("siteInclude"),
  siteExclude: document.getElementById("siteExclude"),
  siteScope: document.getElementById("siteScope"),
  siteLimit: document.getElementById("siteLimit"),
  sitePause: document.getElementById("sitePause"),
  siteFrequency: document.getElementById("siteFrequency"),
  siteIntentField: document.getElementById("siteIntentField"),
  siteIntent: document.getElementById("siteIntent"),
  siteError: document.getElementById("siteError"),
  siteDeleteZone: document.getElementById("siteDeleteZone"),
  siteDelete: document.getElementById("siteDelete"),
  siteDeleteConfirm: document.getElementById("siteDeleteConfirm"),
  siteDeleteNotice: document.getElementById("siteDeleteNotice"),
  siteDeleteCancel: document.getElementById("siteDeleteCancel"),
  siteDeleteYes: document.getElementById("siteDeleteYes"),
  siteSave: document.getElementById("siteSave"),
  dashSites: document.getElementById("dashSites"),
  dashPages: document.getElementById("dashPages"),
  dashInfo: document.getElementById("dashInfo"),
  crawlTerminal: document.getElementById("crawlTerminal"),
  terminalLog: document.getElementById("terminalLog"),
  meterTime: document.getElementById("meterTime"),
  meterContacts: document.getElementById("meterContacts"),
  statPages: document.getElementById("statPages"),
  statListings: document.getElementById("statListings"),
  statMapped: document.getElementById("statMapped"),
  statErrors: document.getElementById("statErrors"),
  emptyState: document.getElementById("emptyState"),
  blockReport: document.getElementById("blockReport"),
  blockReportLink: document.getElementById("blockReport"),
  saveSitePrompt: document.getElementById("saveSitePrompt"),
  saveSitePromptYes: document.getElementById("saveSitePromptYes"),
  saveSitePromptNo: document.getElementById("saveSitePromptNo"),
  setupNotice: document.getElementById("setupNotice"),
  searchNotice: document.getElementById("searchNotice"),
  liveView: document.getElementById("liveView"),
  eventLog: document.getElementById("eventLog"),
  streamTitle: document.getElementById("streamTitle"),
  liveDot: document.getElementById("liveDot"),
  mosaic: document.getElementById("mosaic"),
  mosaicMeta: document.getElementById("mosaicMeta"),
  pagesHead: document.getElementById("pagesHead"),
  listingsTitle: document.getElementById("listingsTitle"),
  listings: document.getElementById("listings"),
  listingMeta: document.getElementById("listingMeta"),
  otherLinks: document.getElementById("otherLinks"),
  otherLinksMeta: document.getElementById("otherLinksMeta"),
  otherLinksList: document.getElementById("otherLinksList"),
  displayBar: document.getElementById("displayBar"),
  displayPhoto: document.getElementById("displayPhoto"),
  listingsPerRow: document.getElementById("listingsPerRow"),
  setupDisplayPhoto: document.getElementById("setupDisplayPhoto"),
  setupListingsPerRow: document.getElementById("setupListingsPerRow"),
  settingsDisplayPhoto: document.getElementById("settingsDisplayPhoto"),
  settingsListingsPerRow: document.getElementById("settingsListingsPerRow"),
  settingsSkipCrawled: document.getElementById("settingsSkipCrawled"),
  settingsBypass: document.getElementById("settingsBypass"),
  themeOptions: document.getElementById("themeOptions"),
  inspector: document.getElementById("inspector"),
  inspectTitle: document.getElementById("inspectTitle"),
  inspectUrl: document.getElementById("inspectUrl"),
  inspectBody: document.getElementById("inspectBody"),
  inspectClose: document.getElementById("inspectClose"),
  composer: document.getElementById("composer"),
  urlInput: document.getElementById("urlInput"),
  urlClear: document.getElementById("urlClear"),
  composerEngine: document.getElementById("composerEngine"),
  limitInput: document.getElementById("limitInput"),
  goBtn: document.getElementById("goBtn"),
  stopBtn: document.getElementById("stopBtn"),
  setupPanel: document.getElementById("setupPanel"),
  setupHost: document.getElementById("setupHost"),
  setupClose: document.getElementById("setupClose"),
  setupStart: document.getElementById("setupStart"),
  intentField: document.getElementById("intentField"),
  intentInput: document.getElementById("intentInput"),
  pauseInput: document.getElementById("pauseInput"),
  frequencyInput: document.getElementById("frequencyInput"),
  setupLimitInput: document.getElementById("setupLimitInput"),
  exportDock: document.getElementById("exportDock"),
  footerVersion: document.getElementById("footerVersion"),
  updateBtn: document.getElementById("updateBtn"),
  helpPanel: document.getElementById("helpPanel"),
  helpClose: document.getElementById("helpClose"),
  helpVersion: document.getElementById("helpVersion"),
};

function decodeSafe(value) {
  try {
    return decodeURIComponent(String(value || ""));
  } catch {
    return String(value || "");
  }
}

function pathOf(url) {
  try {
    const parsed = new URL(url);
    return parsed.pathname + parsed.search || "/";
  } catch {
    return url;
  }
}

function displayUrl(url, max = 72) {
  const raw = String(url || "").trim();
  if (!raw) return "";
  try {
    const parsed = new URL(raw);
    const host = parsed.host.replace(/^www\./, "");
    const path = parsed.pathname && parsed.pathname !== "/" ? parsed.pathname : "";
    let term = parsed.searchParams.get("usersSearchTerm") || parsed.searchParams.get("q") || "";
    if (!term) {
      const stateParam = parsed.searchParams.get("searchQueryState");
      if (stateParam) {
        try {
          term = JSON.parse(decodeSafe(stateParam)).usersSearchTerm || "";
        } catch {}
      }
    }
    let out = `${host}${path}`;
    if (term) out += ` · ${decodeSafe(term)}`;
    else if (parsed.search && parsed.search.length <= 42) out += decodeSafe(parsed.search);
    if (out.length > max) out = `${out.slice(0, max - 1)}…`;
    return out;
  } catch {
    const decoded = decodeSafe(raw);
    return decoded.length > max ? `${decoded.slice(0, max - 1)}…` : decoded;
  }
}

function displayMessage(message) {
  return String(message || "").replace(/https?:\/\/[^\s]+/g, (url) => displayUrl(url));
}

const LINK_ICON = `<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M6.2 3.2h6.6v6.6h-1.5V5.75L4.72 12.3 3.7 11.28 10.25 4.7H6.2V3.2z"/></svg>`;
const GROUP_SCAN_ICON = `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5.2 3.2v9.6L13.2 8 5.2 3.2z" fill="currentColor"/></svg>`;
const GROUP_STOP_ICON = `<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="4.4" y="4.4" width="7.2" height="7.2" rx="1.6" fill="currentColor"/></svg>`;
const SOURCE_SCAN_ICON = `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="2.4" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M12 4.4a7.6 7.6 0 0 1 7.6 7.6M4.4 12A7.6 7.6 0 0 1 12 4.4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><path d="M12 19.6A7.6 7.6 0 0 1 4.4 12" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>`;
const SOURCE_STOP_ICON = `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.6" y="6.6" width="10.8" height="10.8" rx="2.2" fill="currentColor"/></svg>`;

function listingTitle(listing) {
  const title = String(listing?.title || "").trim();
  const weak = /^(https?:\/\/|learn more|read more|see more|click here|get started|explore\b)/i;
  if (title && !weak.test(title)) return title;
  return String(listing?.id || "Untitled").replace(/[-_]+/g, " ");
}

function hostOf(url) {
  try {
    return new URL(url).host.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function originOf(url) {
  try {
    const parsed = new URL(url.includes("://") ? url : `https://${url}`);
    return `${parsed.origin}/`;
  } catch {
    return url;
  }
}

function normalizeUrl(url) {
  return String(url || "").trim().replace(/\/$/, "");
}

function savedSiteForUrl(url) {
  const host = hostOf(url);
  const needle = normalizeUrl(url);
  return state.sites.find((site) => {
    const home = normalizeUrl(site.url);
    const crawl = normalizeUrl(site.crawl_url || site.url);
    return home === needle || crawl === needle || hostOf(site.crawl_url || site.url) === host;
  });
}

const SEARCH_HOSTS = [
  "google.",
  "bing.com",
  "duckduckgo.com",
  "search.yahoo.",
  "search.brave.com",
  "ecosia.org",
  "startpage.com",
  "yandex.",
  "baidu.com",
];

function parsedUrl(url) {
  try {
    return new URL(String(url || "").includes("://") ? url : `https://${url}`);
  } catch {
    return null;
  }
}

function hostMatches(host, bit) {
  const token = bit.replace(/\.$/, "");
  if (bit.endsWith(".")) {
    return host === token || host.startsWith(bit) || host.includes(`.${token}.`) || host.endsWith(`.${token}`);
  }
  return host === token || host.endsWith(`.${token}`);
}

function isSearchEngine(url) {
  const parsed = parsedUrl(url);
  if (!parsed) return false;
  const host = parsed.host.replace(/^www\./, "").toLowerCase();
  return SEARCH_HOSTS.some((bit) => hostMatches(host, bit));
}

function isSearchTarget(url) {
  const parsed = parsedUrl(url);
  if (!parsed) return false;
  if (isSearchEngine(url)) return true;
  const path = parsed.pathname.toLowerCase();
  const query = parsed.search.toLowerCase();
  return /\/search|searchresult/.test(path) || /[?&](q|query|keywords|search)=/.test(query);
}

function looksBlocked(message) {
  const text = String(message || "");
  if (/(?:^|[^\d/])(401|403|429|503)(?:[^\d]|$)/.test(text)) return true;
  return /bot[- ]check|captcha|cf-challenge|cloudflare|access denied|\bblocked\b|\bdenied\b|could not crawl|requires a login|login wall|(?:bot|browser|security|cloudflare).{0,24}challenge|challenge.{0,24}(?:page|check|wall)/i.test(
    text,
  );
}

function siteUnreachable(event) {
  return Boolean(event?.site_unreachable);
}

function showBlockReport(show) {
  state.blocked = Boolean(show);
  if (els.blockReport) els.blockReport.classList.toggle("hidden", !state.blocked);
}

function suggestedSearchPace(url) {
  return isSearchEngine(url) ? { pause: "5", pages: "4" } : { pause: "4", pages: "5" };
}

function usingDefaultPace(pause, pages) {
  return Number(pause || 3) === 3 && Number(pages || 8) === 8;
}

function applySearchSuggestion(url, saved) {
  const search = isSearchTarget(url);
  const pace = suggestedSearchPace(url);
  if (els.searchNotice) {
    els.searchNotice.classList.toggle("hidden", !search);
    els.searchNotice.textContent = isSearchEngine(url)
      ? "This looks like a search engine. Suggested pace: 5 seconds between pages and 4 pages. You can change these. Better results come from consistency, not speed."
      : "This looks like a search. Suggested pace: 4 seconds between pages and 5 pages. You can change these. Better results come from consistency, not speed.";
  }
  if (!search) return;
  if (saved && !usingDefaultPace(saved.pause_seconds, saved.crawl_limit)) return;
  els.pauseInput.value = pace.pause;
  els.setupLimitInput.value = pace.pages;
}

function setPhase(phase, message) {
  state.phase = phase;
  const labels = {
    idle: "Ready",
    start: "Starting",
    scrape: "Scraping",
    map: "Mapping site",
    crawl: "Crawling pages",
    stopping: "Stopping",
    error: "Error",
    done: "Done",
    stopped: "Stopped",
  };
  const hudTitles = {
    idle: "Standby",
    start: "Engine start",
    scrape: "Reading page",
    map: "Sweeping site",
    crawl: "Collecting pages",
    stopping: "Stopping",
    error: "Engine fault",
    done: "Sweep complete",
    stopped: "Engine stopped",
  };
  const shown = displayMessage(message) || labels[phase] || phase;
  els.phaseLabel.textContent = shown;
  els.phaseLabel.title = message ? decodeSafe(message) : shown;
  els.hudPhase.textContent = hudTitles[phase] || labels[phase] || phase;
  els.hudKicker.textContent = ["start", "scrape", "map", "crawl", "stopping"].includes(phase)
    ? "Engine running"
    : phase === "error"
      ? "Engine fault"
      : phase === "done"
        ? "Engine idle"
        : "Engine idle";
  const live = ["start", "scrape", "map", "crawl", "stopping"].includes(phase);
  if (live) state.engineRunning = true;
  const engineLive = live || Boolean(state.engineRunning);
  els.liveDot.classList.toggle("on", live);
  els.goBtn.classList.toggle("hidden", engineLive);
  els.stopBtn.classList.toggle("hidden", !engineLive);
  document.body.classList.toggle("running", engineLive);
  state.running = engineLive;
  if (window.UltraRadar) window.UltraRadar.setState(phase, live);
  const order = ["scrape", "map", "crawl"];
  const current = phase === "start" ? "scrape" : phase;
  for (const item of els.phaseList.children) {
    const name = item.dataset.phase;
    item.classList.toggle("active", live && name === current);
    item.classList.toggle(
      "done",
      (!live && (phase === "done" || phase === "stopped")) ||
        order.indexOf(name) < order.indexOf(current),
    );
  }
}

function showLive() {
  els.emptyState.classList.add("hidden");
  els.liveView.classList.remove("hidden");
}

function appendLog(event) {
  if (!shouldShowEvent(event)) return;
  const item = document.createElement("li");
  const kind = event.type;
  if (kind === "error") item.classList.add("error");
  if (event.level === "warn") item.classList.add("warn");
  const kicker = document.createElement("span");
  kicker.className = "kicker";
  kicker.textContent = event.stage || event.phase || kind;
  const body = document.createElement("div");
  if (kind === "listing") {
    body.innerHTML = `<strong>${escapeHtml(listingTitle(event.listing))}</strong>`;
  } else if (kind === "page") {
    body.innerHTML = `<strong>${escapeHtml(event.page.title || hostOf(event.page.url))}</strong><br>${escapeHtml(displayUrl(event.page.url))}`;
  } else if (kind === "discovered") {
    body.textContent = displayUrl(event.url);
  } else {
    body.textContent = displayMessage(event.message || event.level || kind);
  }
  item.append(kicker, body);
  els.eventLog.append(item);
  els.eventLog.scrollTop = els.eventLog.scrollHeight;
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function errorDetail(payload, fallback = "Could not start crawl") {
  const detail = payload && payload.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
  }
  return fallback;
}

function contactCount() {
  const emails = new Set(state.emails.map((item) => String(item).toLowerCase()));
  const phones = new Set(state.phones.map((item) => String(item).replace(/\D/g, "")).filter((item) => item.length >= 10));
  for (const listing of state.listings.values()) {
    for (const email of String(listing.email || "").split(/[,;]/)) {
      const clean = email.trim().toLowerCase();
      if (clean.includes("@")) emails.add(clean);
    }
    for (const phone of String(listing.phone || "").split(/[,;]/)) {
      const digits = phone.replace(/\D/g, "");
      if (digits.length >= 10) phones.add(digits);
    }
  }
  for (const page of state.pages.values()) {
    for (const email of page.emails || []) emails.add(String(email).toLowerCase());
    for (const phone of page.phones || []) {
      const digits = String(phone).replace(/\D/g, "");
      if (digits.length >= 10) phones.add(digits);
    }
  }
  return emails.size + phones.size;
}

function showingAllSiteStats() {
  return !state.selectedSite && !state.running && !state.engineRunning;
}

function catalogStatTotals() {
  if (state.catalogStats) return state.catalogStats;
  let pages = 0;
  let listings = 0;
  let errors = 0;
  for (const site of state.sites) {
    pages += Number(site.last_test_page_count || 0);
    listings += Number(site.last_test_listing_count || 0);
    if (String(site.last_test_error || "").trim()) errors += 1;
  }
  return { pages, listings, mapped: 0, errors };
}

function renderStats() {
  const totals = showingAllSiteStats() ? catalogStatTotals() : null;
  els.statPages.textContent = String(totals ? totals.pages : state.pages.size);
  els.statListings.textContent = String(totals ? totals.listings : visibleListings().length);
  els.statMapped.textContent = String(totals ? totals.mapped : state.discovered.length);
  els.statErrors.textContent = String(totals ? totals.errors : state.errors.length);
  if (els.meterContacts) els.meterContacts.textContent = String(contactCount());
  const shown = visibleListings().length;
  if (!state.viewingPrevious) {
    els.mosaicMeta.textContent = `${state.pages.size} scraped · ${state.discovered.length} mapped`;
    els.listingMeta.textContent = shown ? `${shown} items` : "None yet";
  }
  const canExport = shown > 0 || state.pages.size > 0;
  for (const button of els.exportDock.querySelectorAll("button")) {
    button.disabled = !canExport;
  }
}

const SCOPE_LABELS = {
  site: "Entire site",
  products: "Products",
  listings: "Listings",
  videos: "Videos",
  contact: "Contact",
  linkedin: "LinkedIn",
  other: "Other",
};

function selectedScope() {
  return state.scope || "site";
}

function listingScope(scope = state.scope) {
  return ["listings", "products", "videos", "contact", "linkedin"].includes(scope);
}

function photoScope(scope = state.scope) {
  return scope === "listings" || scope === "products";
}

function needsQuery(scope = state.scope) {
  return scope === "other" || scope === "linkedin" || scope === "contact";
}

function applyCategory(scope, intent = state.intent) {
  state.scope = SCOPE_LABELS[scope] ? scope : "site";
  state.intent = intent || "";
  localStorage.setItem("ultra-scope", JSON.stringify({ scope: state.scope, intent: state.intent }));
  if (els.categoryList) {
    for (const button of els.categoryList.querySelectorAll(".category")) {
      button.classList.toggle("active", button.dataset.scope === state.scope);
    }
  }
  if (els.categoryQueryField) {
    els.categoryQueryField.classList.toggle("hidden", !needsQuery());
  }
  if (els.categoryQueryLabel) {
    els.categoryQueryLabel.textContent =
      state.scope === "linkedin"
        ? "Name, title, or company"
        : state.scope === "contact"
          ? "Name, phone, email, or form"
          : "What should it look for?";
  }
  if (els.categoryQuery) {
    els.categoryQuery.placeholder =
      state.scope === "linkedin"
        ? "Jane Doe, buyer, GSA"
        : state.scope === "contact"
          ? "Jane Doe, 555-0100, bids@agency.gov"
          : "looking for RFP listings";
    els.categoryQuery.value = state.intent;
  }
  if (els.setupScopeLabel) els.setupScopeLabel.textContent = SCOPE_LABELS[state.scope];
  applyDisplaySettings();
  syncIntentField();
  renderListings();
  renderMosaic();
  renderStats();
}

function loadCategory() {
  try {
    const saved = JSON.parse(localStorage.getItem("ultra-scope") || "null") || {};
    if (localStorage.getItem("ultra-scope-default") !== "site") {
      localStorage.setItem("ultra-scope-default", "site");
      applyCategory("site", saved.intent || "");
      return;
    }
    applyCategory(saved.scope || "site", saved.intent || "");
  } catch {
    applyCategory("site", "");
  }
}

const ITEM_URL_RE = [
  /\/preview\//i,
  /\/details\//i,
  /\/item\//i,
  /\/listing/i,
  /\/opp\//i,
  /\/homedetails\//i,
  /\/property\//i,
  /\/properties\//i,
  /\/bid\//i,
  /\/rfp\//i,
  /\/product/i,
  /\/dp\//i,
  /caseNumber=/i,
  /bidId=/i,
  /\/ai-services\//i,
  /\/tools\//i,
];

function listingUrlSet() {
  const urls = new Set();
  for (const listing of visibleListings()) {
    urls.add(listing.url);
    urls.add(listing.url.replace(/\/$/, ""));
  }
  return urls;
}

function itemPatterns() {
  const site = state.selectedSite || savedSiteForUrl(state.startUrl);
  return Array.isArray(site?.listing_patterns) ? site.listing_patterns : [];
}

function isItemUrl(url) {
  if (!url) return false;
  for (const pattern of itemPatterns()) {
    try {
      if (new RegExp(pattern, "i").test(url)) return true;
    } catch {
      if (url.toLowerCase().includes(String(pattern).toLowerCase())) return true;
    }
  }
  return ITEM_URL_RE.some((rule) => rule.test(url));
}

function visibleListings() {
  const items = [...state.listings.values()];
  if (!listingScope()) return items;
  return items.filter((listing) => isItemUrl(listing.url));
}

function isListingUrl(url) {
  if (!url) return false;
  const urls = listingUrlSet();
  return urls.has(url) || urls.has(url.replace(/\/$/, ""));
}

function urlsInText(text) {
  return String(text || "").match(/https?:\/\/[^\s)>\]]+/g) || [];
}

function relatedUrl(url) {
  if (!url) return false;
  const cleaned = url.replace(/[.,;:]+$/, "");
  if (isListingUrl(cleaned)) return true;
  if (!state.startUrl) return false;
  return cleaned.replace(/\/$/, "") === state.startUrl.replace(/\/$/, "");
}

function relatedError(event) {
  if (!listingScope()) return true;
  const stage = String(event.stage || "");
  const message = String(event.message || "");
  if (event.blocked || looksBlocked(message)) return true;
  const urls = urlsInText(message);
  if (urls.length) return urls.some((url) => relatedUrl(url));
  if ([...listingUrlSet()].some((url) => message.includes(url))) return true;
  if (state.startUrl && message.includes(state.startUrl)) return true;
  if (["listings", "sam-api", "map", "scrape", "run", "desktop", "guard"].includes(stage)) {
    return true;
  }
  return /listing|product|opportunit|contact|email|phone|video|linkedin/i.test(message);
}

function shouldShowEvent(event) {
  if (!listingScope()) return true;
  if (event.type === "discovered") return false;
  if (event.type === "page") return isListingUrl(event.page?.url);
  if (event.type === "error") return relatedError(event);
  if (event.type === "status" && event.phase === "map") return false;
  const message = String(event.message || event.url || "");
  const urls = urlsInText(message);
  if (urls.length && !urls.some((url) => relatedUrl(url))) return false;
  return true;
}

function siteShowsPhotos(site) {
  return site ? site.display_photo !== false : true;
}

function loadDisplaySettings() {
  try {
    const saved = JSON.parse(localStorage.getItem("ultra-display") || "null") || {};
    if (localStorage.getItem("ultra-photo-default") !== "on") {
      localStorage.setItem("ultra-photo-default", "on");
      state.displayPhoto = true;
    } else if (Object.prototype.hasOwnProperty.call(saved, "displayPhoto")) {
      state.displayPhoto = Boolean(saved.displayPhoto);
    } else {
      state.displayPhoto = true;
    }
    const cols = Number(saved.listingsPerRow || 4);
    state.listingsPerRow = [3, 4, 5, 12].includes(cols) ? cols : 4;
    state.skipCrawled = saved.skipCrawled !== false;
    state.bypassMode = Boolean(saved.bypassMode);
  } catch {
    state.displayPhoto = true;
    state.listingsPerRow = 4;
    state.skipCrawled = true;
    state.bypassMode = false;
  }
  saveDisplaySettings();
  applyDisplaySettings();
}

function saveDisplaySettings() {
  localStorage.setItem(
    "ultra-display",
    JSON.stringify({
      displayPhoto: state.displayPhoto,
      listingsPerRow: state.listingsPerRow,
      skipCrawled: state.skipCrawled,
      bypassMode: state.bypassMode,
    }),
  );
}

function applyDisplaySettings() {
  document.documentElement.style.setProperty("--listing-cols", String(state.listingsPerRow));
  if (els.displayPhoto) els.displayPhoto.checked = state.displayPhoto;
  if (els.setupDisplayPhoto) els.setupDisplayPhoto.checked = state.displayPhoto;
  if (els.settingsDisplayPhoto) els.settingsDisplayPhoto.checked = state.displayPhoto;
  if (els.listingsPerRow) els.listingsPerRow.value = String(state.listingsPerRow);
  if (els.setupListingsPerRow) els.setupListingsPerRow.value = String(state.listingsPerRow);
  if (els.settingsListingsPerRow) els.settingsListingsPerRow.value = String(state.listingsPerRow);
  if (els.settingsSkipCrawled) els.settingsSkipCrawled.checked = state.skipCrawled;
  if (els.settingsBypass) els.settingsBypass.checked = state.bypassMode;
  if (els.displayBar) els.displayBar.classList.toggle("hidden", !photoScope());
  const setupDisplay = document.querySelector(".display-setup");
  if (setupDisplay) setupDisplay.classList.toggle("hidden", !photoScope());
  els.liveView.classList.toggle("listings-only", listingScope());
  updateListingsTitle();
}

function updateListingsTitle() {
  if (!els.listingsTitle) return;
  const label = SCOPE_LABELS[state.scope] || "Entire site";
  const siteName = String(state.selectedSite?.name || "").trim();
  els.listingsTitle.textContent = siteName ? `${label} · ${siteName}` : label;
}

function resolvedTheme() {
  if (state.theme === "system") {
    return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }
  return state.theme === "light" ? "light" : "dark";
}

function applyTheme() {
  document.documentElement.dataset.theme = resolvedTheme();
  if (els.themeOptions) {
    for (const button of els.themeOptions.querySelectorAll(".theme-option")) {
      const active = button.dataset.theme === state.theme;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    }
  }
}

function loadTheme() {
  const saved = localStorage.getItem("ultra-theme");
  state.theme = ["dark", "light", "system"].includes(saved) ? saved : "system";
  applyTheme();
}

function setTheme(theme) {
  state.theme = ["dark", "light", "system"].includes(theme) ? theme : "system";
  localStorage.setItem("ultra-theme", state.theme);
  applyTheme();
}

async function openOriginal(url) {
  if (!url) return;
  try {
    const response = await fetch("/api/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    if (!response.ok) throw new Error("Could not open the original posting");
  } catch {
    window.open(url, "_blank", "noopener");
  }
}

function syncIntentField() {
  if (!els.intentField) return;
  els.intentField.classList.toggle("hidden", !needsQuery());
  if (els.intentInput) els.intentInput.value = state.intent || els.intentInput.value;
}

function setupKey(url) {
  return `ultra-setup:${hostOf(url)}`;
}

function loadSetup(url) {
  try {
    return JSON.parse(localStorage.getItem(setupKey(url)) || "null");
  } catch {
    return null;
  }
}

function saveSetup(url, payload) {
  localStorage.setItem(setupKey(url), JSON.stringify(payload));
}

function linesOf(value) {
  return String(value || "")
    .split(/\n|,/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function siteKinds(site) {
  const raw = Array.isArray(site?.kinds) && site.kinds.length ? site.kinds : [site?.kind];
  const known = new Set(state.types.map((item) => item.id));
  const kinds = [];
  for (const item of raw) {
    const kind = String(item || "").trim().toLowerCase();
    if (!kind || kinds.includes(kind) || (known.size && !known.has(kind))) continue;
    kinds.push(kind);
    if (kinds.length === 3) break;
  }
  return kinds.length ? kinds : [fallbackKind()];
}

function sitePayload() {
  const kinds = state.editingKinds.length ? state.editingKinds.slice(0, 3) : [fallbackKind()];
  return {
    name: els.siteName.value.trim(),
    kind: kinds[0],
    kinds,
    url: els.siteUrl.value.trim(),
    crawl_url: els.siteCrawlUrl.value.trim(),
    listing_patterns: linesOf(els.sitePatterns.value),
    include_paths: linesOf(els.siteInclude.value),
    exclude_paths: linesOf(els.siteExclude.value),
    scope: els.siteScope.value,
    intent: els.siteIntent.value.trim(),
    pause_seconds: Number(els.sitePause.value || 3),
    frequency: els.siteFrequency.value,
    crawl_limit: Number(els.siteLimit.value || 8),
    group: els.siteGroup ? els.siteGroup.value : "",
    display_photo: siteShowsPhotos(
      state.sites.find((site) => site.id === state.editingSiteId) || state.selectedSite,
    ),
  };
}

function siteRecordPayload(site) {
  return {
    name: site.name,
    kind: site.kind,
    kinds: site.kinds || [site.kind],
    url: site.url,
    crawl_url: site.crawl_url || site.url,
    listing_patterns: site.listing_patterns || [],
    include_paths: site.include_paths || [],
    exclude_paths: site.exclude_paths || [],
    scope: site.scope || "site",
    intent: site.intent || "",
    pause_seconds: site.pause_seconds ?? 3,
    frequency: site.frequency || "once",
    crawl_limit: site.crawl_limit || 8,
    group: site.group || "",
    display_photo: siteShowsPhotos(site),
  };
}

async function persistSelectedSitePhoto() {
  const site = state.selectedSite;
  if (!site?.id) return;
  site.display_photo = state.displayPhoto;
  try {
    const response = await fetch(`/api/sources/${site.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(siteRecordPayload(site)),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(errorDetail(body, "Could not save photo display"));
    state.selectedSite = body;
    const index = state.sites.findIndex((item) => item.id === body.id);
    if (index >= 0) state.sites[index] = body;
  } catch {
    // Keep the on-screen choice even if the site record cannot be updated.
  }
}

function typeLabel(kind) {
  const match = state.types.find((item) => item.id === kind);
  return match ? match.name : kind || "";
}

function kindsLabel(site) {
  return siteKinds(site).map(typeLabel).filter(Boolean).join(" · ");
}

function siteTestStatus(site) {
  const status = String(site?.last_test || "").trim().toLowerCase();
  return ["listings", "crawled", "failed"].includes(status) ? status : "";
}

function siteTestTitle(site) {
  const status = siteTestStatus(site);
  const listings = Number(site?.last_test_listing_count || 0);
  const pages = Number(site?.last_test_page_count || 0);
  const error = String(site?.last_test_error || "").trim();
  if (status === "listings") {
    return `Got listings · ${listings} listing${listings === 1 ? "" : "s"}`;
  }
  if (status === "crawled") {
    return `Crawled, no listings · ${pages} page${pages === 1 ? "" : "s"}`;
  }
  if (status === "failed") {
    return error ? `Could not crawl · ${error}` : "Could not crawl";
  }
  return "";
}

function siteStatusDot(site) {
  const status = siteTestStatus(site);
  if (!status) return "";
  const title = siteTestTitle(site);
  return `<span class="source-status ${escapeHtml(status)}" title="${escapeHtml(title)}" aria-label="${escapeHtml(title)}"></span>`;
}

function fallbackKind() {
  if (state.types.some((item) => item.id === "custom")) return "custom";
  return state.types[0]?.id || "custom";
}

function deleteFallbackKind(typeId) {
  if (state.types.some((item) => item.id === "custom" && item.id !== typeId)) return "custom";
  return state.types.find((item) => item.id !== typeId)?.id || fallbackKind();
}

function hideTagSuggest() {
  if (!els.siteTagSuggest) return;
  els.siteTagSuggest.classList.add("hidden");
  els.siteTagSuggest.replaceChildren();
}

function matchingTags(query) {
  const needle = String(query || "").trim().toLowerCase();
  return state.types.filter((item) => {
    if (state.editingKinds.includes(item.id)) return false;
    if (!needle) return true;
    return item.name.toLowerCase().includes(needle) || item.id.includes(needle);
  });
}

function renderTagSuggest() {
  if (!els.siteTagSuggest || !els.siteTagSearch) return;
  if (state.editingKinds.length >= 3) {
    hideTagSuggest();
    return;
  }
  const matches = matchingTags(els.siteTagSearch.value);
  els.siteTagSuggest.replaceChildren();
  if (!matches.length) {
    const empty = document.createElement("p");
    empty.className = "tag-suggest-empty";
    empty.textContent = "No matching tags";
    els.siteTagSuggest.append(empty);
    els.siteTagSuggest.classList.remove("hidden");
    return;
  }
  for (const item of matches) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "tag-suggest-item";
    button.setAttribute("role", "option");
    button.textContent = item.name;
    button.addEventListener("mousedown", (event) => {
      event.preventDefault();
      addSiteTag(item.id);
    });
    els.siteTagSuggest.append(button);
  }
  els.siteTagSuggest.classList.remove("hidden");
}

function renderSiteTags() {
  if (!els.siteTagChips) return;
  els.siteTagChips.replaceChildren();
  for (const kind of state.editingKinds) {
    const chip = document.createElement("span");
    chip.className = "tag-chip";
    chip.textContent = typeLabel(kind);
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "tag-chip-remove";
    remove.setAttribute("aria-label", `Remove ${typeLabel(kind)}`);
    remove.textContent = "×";
    remove.addEventListener("click", () => {
      state.editingKinds = state.editingKinds.filter((item) => item !== kind);
      renderSiteTags();
      els.siteTagSearch?.focus();
    });
    chip.append(remove);
    els.siteTagChips.append(chip);
  }
  if (els.siteTagSearch) {
    const full = state.editingKinds.length >= 3;
    els.siteTagSearch.disabled = full;
    els.siteTagSearch.placeholder = full ? "3 tags selected" : "Search tags";
    if (full) {
      els.siteTagSearch.value = "";
      hideTagSuggest();
    }
  }
}

function addSiteTag(kind) {
  const id = String(kind || "").trim().toLowerCase();
  if (!id || state.editingKinds.includes(id) || state.editingKinds.length >= 3) return;
  if (!state.types.some((item) => item.id === id)) return;
  state.editingKinds = [...state.editingKinds, id];
  if (els.siteTagSearch) els.siteTagSearch.value = "";
  renderSiteTags();
  hideTagSuggest();
  if (state.editingKinds.length < 3) els.siteTagSearch?.focus();
}

function setSiteTags(site) {
  state.editingKinds = site ? siteKinds(site) : [];
  if (els.siteTagSearch) els.siteTagSearch.value = "";
  renderSiteTags();
  hideTagSuggest();
}

function showTypeError(message) {
  els.typeError.textContent = message || "";
  els.typeError.classList.toggle("hidden", !message);
}

function renderTypeList() {
  els.typeList.replaceChildren();
  const lastType = state.types.length <= 1;
  for (const item of state.types) {
    const row = document.createElement("div");
    row.className = "type-row";
    if (state.editingTypeId === item.id) {
      const input = document.createElement("input");
      input.type = "text";
      input.maxLength = 40;
      input.value = item.name;
      input.setAttribute("aria-label", `Rename ${item.name}`);
      const save = document.createElement("button");
      save.type = "button";
      save.className = "ghost";
      save.textContent = "Save";
      save.addEventListener("click", () => renameType(item.id, input.value));
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "ghost";
      cancel.textContent = "Cancel";
      cancel.addEventListener("click", () => {
        state.editingTypeId = "";
        renderTypeList();
      });
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          renameType(item.id, input.value);
        }
      });
      row.append(input, save, cancel);
      queueMicrotask(() => input.focus());
    } else {
      const name = document.createElement("strong");
      name.textContent = item.name;
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "ghost";
      edit.textContent = "Rename";
      edit.addEventListener("click", () => {
        state.confirmingTypeId = "";
        state.editingTypeId = item.id;
        showTypeError("");
        renderTypeList();
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "type-delete";
      remove.textContent = "Delete";
      remove.disabled = lastType;
      remove.title = lastType ? "Keep at least one type" : `Delete ${item.name}`;
      remove.addEventListener("click", () => {
        state.editingTypeId = "";
        state.confirmingTypeId = item.id;
        showTypeError("");
        renderTypeList();
      });
      row.append(name, edit, remove);
    }
    if (state.confirmingTypeId === item.id) {
      const confirm = document.createElement("div");
      confirm.className = "type-delete-confirm";
      const notice = document.createElement("p");
      const used = state.sites.filter((site) => siteKinds(site).includes(item.id)).length;
      notice.textContent = used
        ? `Delete ${item.name}? ${used} site${used === 1 ? "" : "s"} will lose this tag. Sites left with no tags will use ${typeLabel(deleteFallbackKind(item.id))}.`
        : `Delete ${item.name}? This cannot be undone.`;
      const actions = document.createElement("div");
      actions.className = "site-delete-confirm-actions";
      const keep = document.createElement("button");
      keep.type = "button";
      keep.className = "ghost";
      keep.textContent = "Keep type";
      keep.addEventListener("click", () => {
        if (state.deletingType) return;
        state.confirmingTypeId = "";
        renderTypeList();
      });
      const yes = document.createElement("button");
      yes.type = "button";
      yes.className = "site-delete-yes";
      yes.textContent = "Delete";
      yes.disabled = state.deletingType;
      keep.disabled = state.deletingType;
      yes.addEventListener("click", () => deleteType(item));
      actions.append(keep, yes);
      confirm.append(notice, actions);
      row.append(confirm);
      queueMicrotask(() => {
        confirm.scrollIntoView({ block: "nearest" });
        keep.focus();
      });
    }
    els.typeList.append(row);
  }
}

function fillSiteEditor(site) {
  els.siteName.value = site?.name || "";
  setSiteTags(site);
  els.siteUrl.value = site?.url || "";
  els.siteCrawlUrl.value = site?.crawl_url && site.crawl_url !== site.url ? site.crawl_url : "";
  els.sitePatterns.value = (site?.listing_patterns || []).join("\n");
  els.siteInclude.value = (site?.include_paths || []).join("\n");
  els.siteExclude.value = (site?.exclude_paths || []).join("\n");
  els.siteScope.value = site?.scope || state.scope || "site";
  fillSiteGroupSelect(site?.group || (!site?.id ? state.activeGroup : ""));
  const siteUrl = site?.crawl_url || site?.url || "";
  const pace = suggestedSearchPace(siteUrl);
  const useSuggestion = isSearchTarget(siteUrl) && usingDefaultPace(site?.pause_seconds, site?.crawl_limit);
  els.siteLimit.value = String(useSuggestion ? pace.pages : site?.crawl_limit || 8);
  els.sitePause.value = String(useSuggestion ? pace.pause : site?.pause_seconds ?? 3);
  els.siteFrequency.value = site?.frequency || "once";
  els.siteIntent.value = site?.intent || "";
  els.siteIntentField.classList.toggle("hidden", !needsQuery(els.siteScope.value));
  els.siteError.classList.add("hidden");
  els.siteError.textContent = "";
}

function hideDeleteConfirm(restoreFocus = false) {
  const wasOpen = els.siteDeleteConfirm && !els.siteDeleteConfirm.classList.contains("hidden");
  if (els.siteDeleteConfirm) els.siteDeleteConfirm.classList.add("hidden");
  if (els.siteDelete) els.siteDelete.classList.remove("hidden");
  if (els.siteSave) els.siteSave.disabled = false;
  if (els.siteDeleteYes) els.siteDeleteYes.disabled = false;
  if (restoreFocus && wasOpen && els.siteDelete) els.siteDelete.focus();
}

function showDeleteConfirm(site) {
  if (!site || !els.siteDeleteConfirm) return;
  const name = els.siteName.value.trim() || site.name;
  els.siteDeleteNotice.textContent = `Delete ${name}? This cannot be undone.`;
  els.siteDelete.classList.add("hidden");
  els.siteDeleteConfirm.classList.remove("hidden");
  if (els.siteSave) els.siteSave.disabled = true;
  els.siteDeleteConfirm.scrollIntoView({ block: "nearest" });
  els.siteDeleteCancel.focus();
}

function hideSaveSitePrompt() {
  if (els.saveSitePrompt) els.saveSitePrompt.classList.add("hidden");
}

function draftSiteFromCrawl() {
  const crawl = state.lastCrawl || {};
  const url = crawl.url || state.startUrl || els.urlInput.value.trim();
  const home = originOf(url);
  return {
    name: hostOf(url),
    url: home,
    crawl_url: url && normalizeUrl(url) !== normalizeUrl(home) ? url : "",
    scope: crawl.scope || state.scope || "site",
    intent: crawl.intent || state.intent || "",
    pause_seconds: crawl.pause_seconds ?? 3,
    frequency: crawl.frequency || "once",
    crawl_limit: crawl.crawl_limit || 8,
    kinds: [],
  };
}

function maybePromptSaveSite() {
  if (!state.adHocCrawl || !els.saveSitePrompt) return;
  const url = state.lastCrawl?.url || state.startUrl;
  if (!url || savedSiteForUrl(url)) return;
  const host = hostOf(url);
  if (state.declinedSaveHosts.includes(host)) return;
  els.saveSitePrompt.classList.remove("hidden");
}

function setDomainLocked(locked) {
  els.urlInput.readOnly = locked;
  els.urlInput.classList.toggle("locked", locked);
  els.urlInput.title = locked ? "Saved site URL — use the pencil to edit it" : "";
  if (els.urlClear) els.urlClear.classList.toggle("hidden", !locked);
}

function markSelectedSite(source) {
  state.selectedSite = source;
  for (const node of els.sourceList.querySelectorAll(".source")) {
    node.classList.toggle("active", node.dataset.siteId === source.id);
  }
  els.urlInput.value = source.crawl_url || source.url;
  els.limitInput.value = String(source.crawl_limit || els.limitInput.value || 8);
  setDomainLocked(true);
  state.scopeOverride = false;
  state.displayPhoto = siteShowsPhotos(source);
  applyCategory(source.scope || "site", source.intent || "");
  updateListingsTitle();
}

function syncEngineControls() {
  const live = Boolean(state.engineRunning);
  els.goBtn.classList.toggle("hidden", live);
  els.stopBtn.classList.toggle("hidden", !live);
  document.body.classList.toggle("running", live);
  state.running = live;
}

function liveCrawlMatchesSite(snapshot, source) {
  if (!snapshot || !source) return false;
  const liveId = String(snapshot.source?.id || "").trim();
  if (liveId && liveId === source.id) return true;
  const liveHost = hostOf(snapshot.url || "");
  const siteHost = hostOf(source.crawl_url || source.url || "");
  return Boolean(snapshot.running && liveHost && siteHost && liveHost === siteHost);
}

function showPreviousResults(payload, source) {
  const engineRunning = Boolean(state.engineRunning);
  const found = Boolean(payload?.found);
  const snapshot = {
    url: payload?.url || source.crawl_url || source.url || "",
    running: false,
    phase: found ? payload.phase || "done" : "idle",
    pages: payload?.pages || [],
    listings: payload?.listings || [],
    discovered: payload?.discovered || [],
    errors: payload?.errors || [],
    emails: payload?.emails || [],
    phones: payload?.phones || [],
    events: [],
    options: payload?.options || { scope: source.scope || "site", intent: source.intent || "" },
    started_at: payload?.started_at || "",
    summary: payload?.summary || {},
    source: payload?.source || { id: source.id, name: source.name },
  };
  hydrate(snapshot);
  showLive();
  els.emptyState.classList.add("hidden");
  els.hudKicker.textContent = "Previous scan";
  els.hudPhase.textContent = found ? "Previous results" : "No previous scan";
  els.hudHost.textContent = source.name || hostOf(snapshot.url);
  els.hudHost.title = snapshot.url || source.name || "";
  if (els.mosaicMeta) {
    els.mosaicMeta.textContent = found
      ? `${snapshot.pages.length} page${snapshot.pages.length === 1 ? "" : "s"}`
      : "None yet";
  }
  if (els.listingMeta) {
    els.listingMeta.textContent = found
      ? `${snapshot.listings.length} listing${snapshot.listings.length === 1 ? "" : "s"}`
      : "No previous scan for this site";
  }
  if (els.streamTitle) {
    els.streamTitle.textContent = found ? "Previous scan" : "No previous scan";
  }
  if (!found) {
    setPhase("idle", "No previous scan");
    els.hudKicker.textContent = "Previous scan";
    els.hudPhase.textContent = "No previous scan";
  }
  if (engineRunning) {
    state.engineRunning = true;
    syncEngineControls();
  }
}

async function showSiteResults(source) {
  const token = ++state.resultsToken;
  try {
    const liveResponse = await fetch("/api/state");
    const live = await liveResponse.json().catch(() => ({}));
    if (token !== state.resultsToken) return;
    state.engineRunning = Boolean(live.running);
    if (live.running && liveCrawlMatchesSite(live, source)) {
      state.followLive = true;
      state.viewingPrevious = false;
      hydrate(live);
      syncEngineControls();
      return;
    }
  } catch {
    /* fall through to the last saved run */
  }
  state.followLive = false;
  state.viewingPrevious = true;
  try {
    const response = await fetch(`/api/sources/${encodeURIComponent(source.id)}/last-run`);
    const payload = await response.json().catch(() => ({}));
    if (token !== state.resultsToken) return;
    if (!response.ok) throw new Error(errorDetail(payload, "Could not load previous scan"));
    showPreviousResults(payload, source);
  } catch {
    if (token !== state.resultsToken) return;
    showPreviousResults({ found: false, url: source.crawl_url || source.url }, source);
  }
}

function selectSite(source) {
  if (!source) return;
  closeSiteEditor();
  closeTypeSettings();
  closeSetup();
  state.viewingPrevious = true;
  state.followLive = false;
  markSelectedSite(source);
  showSiteResults(source);
}

function openSiteEditor(site) {
  closeSetup();
  closeTypeSettings();
  hideSaveSitePrompt();
  state.editingSiteId = site?.id || "";
  els.siteEditorKicker.textContent = site?.id ? "Edit site" : site ? "My sites" : "New site";
  els.siteEditorTitle.textContent = site?.id ? site.name : site ? "Save this site" : "Add a public site";
  els.siteDeleteZone.classList.toggle("hidden", !site?.id);
  hideDeleteConfirm();
  fillSiteEditor(site);
  els.siteEditor.classList.remove("hidden");
  syncModalBackdrop();
  els.siteName.focus();
}

function modalOpen() {
  return (
    !els.setupPanel.classList.contains("hidden") ||
    !els.siteEditor.classList.contains("hidden") ||
    !els.typeSettings.classList.contains("hidden") ||
    !els.helpPanel.classList.contains("hidden")
  );
}

function syncModalBackdrop() {
  const open = modalOpen();
  document.body.classList.toggle("modal-open", open);
  els.modalBackdrop.setAttribute("aria-hidden", open ? "false" : "true");
  const rail = document.querySelector(".rail");
  const bottomBar = document.querySelector(".bottom-bar");
  const stageScroll = document.querySelector(".stage-scroll");
  const inspector = document.getElementById("inspector");
  const footer = document.querySelector(".app-footer");
  if (rail) rail.inert = open;
  if (bottomBar) bottomBar.inert = open;
  if (stageScroll) stageScroll.inert = open;
  if (inspector) inspector.inert = open;
  if (footer) footer.inert = open;
}

function closeSiteEditor() {
  els.siteEditor.classList.add("hidden");
  state.editingSiteId = "";
  hideDeleteConfirm();
  syncModalBackdrop();
}

function openTypeSettings() {
  closeSetup();
  closeSiteEditor();
  state.editingTypeId = "";
  state.confirmingTypeId = "";
  els.typeName.value = "";
  showTypeError("");
  renderTypeList();
  els.typeSettings.classList.remove("hidden");
  syncModalBackdrop();
  els.typeName.focus();
}

function closeTypeSettings() {
  if (!els.typeSettings || state.deletingType) return;
  els.typeSettings.classList.add("hidden");
  state.editingTypeId = "";
  state.confirmingTypeId = "";
  showTypeError("");
  syncModalBackdrop();
}

function syncSetupInputs(site) {
  const url = els.urlInput.value.trim();
  const saved = loadSetup(url);
  els.intentInput.value = state.intent || saved?.intent || "";
  els.pauseInput.value = String(saved?.pause_seconds ?? site?.pause_seconds ?? 3);
  els.frequencyInput.value = saved?.frequency || site?.frequency || "once";
  els.setupLimitInput.value = String(saved?.crawl_limit || site?.crawl_limit || els.limitInput.value || 8);
  applySearchSuggestion(url, saved);
  els.limitInput.value = els.setupLimitInput.value;
}

function openSetup() {
  const url = els.urlInput.value.trim();
  if (!url) {
    els.urlInput.focus();
    return;
  }
  closeSiteEditor();
  closeTypeSettings();
  const site = state.selectedSite || savedSiteForUrl(url);
  if (site && !state.selectedSite) state.selectedSite = site;
  const saved = loadSetup(url);
  els.setupHost.textContent = site?.name || hostOf(url);
  if (site && !state.scopeOverride) {
    applyCategory(site.scope || "site", site.intent || "");
  } else {
    applyCategory(state.scope || saved?.scope || "site", els.categoryQuery?.value || saved?.intent || state.intent || "");
  }
  syncSetupInputs(site);
  applyDisplaySettings();
  syncIntentField();
  els.setupPanel.classList.remove("hidden");
  syncModalBackdrop();
  els.setupStart.focus();
}

function closeSetup() {
  els.setupPanel.classList.add("hidden");
  syncModalBackdrop();
}

function openHelp() {
  closeSetup();
  closeSiteEditor();
  closeTypeSettings();
  if (els.helpVersion && els.footerVersion) {
    els.helpVersion.textContent = els.footerVersion.textContent || "";
  }
  els.helpPanel.classList.remove("hidden");
  syncModalBackdrop();
}

function closeHelp() {
  els.helpPanel.classList.add("hidden");
  syncModalBackdrop();
}

// ---- Updates (git repo install: check remote, pull, install, restart) ----
const updateState = { available: false, updating: false };

async function checkUpdate() {
  if (updateState.updating) return;
  try {
    const response = await fetch("/api/update/check");
    const payload = await response.json();
    updateState.available = Boolean(payload.ok && payload.repo && payload.available);
    if (!els.updateBtn) return;
    els.updateBtn.classList.toggle("hidden", !updateState.available);
    if (updateState.available) {
      const label = payload.remote_version
        ? `Update Available (v${payload.remote_version})`
        : "Update Available";
      els.updateBtn.title = label;
      els.updateBtn.setAttribute("aria-label", label);
    }
  } catch {
    // Server busy or offline; retry on the next tick.
  }
}

async function applyUpdate() {
  if (updateState.updating || !els.updateBtn) return;
  updateState.updating = true;
  els.updateBtn.classList.add("updating");
  els.updateBtn.classList.remove("hidden");
  els.updateBtn.disabled = true;
  els.updateBtn.title = "Updating\u2026";
  const before = (els.footerVersion.textContent || "").trim();
  try {
    const response = await fetch("/api/update/apply", { method: "POST" });
    const payload = await response.json();
    if (!response.ok) throw new Error(errorDetail(payload) || "Update failed");
    // The server pulls, syncs, then restarts itself in place. Wait for the
    // new version to answer, then reload into it.
    for (let attempt = 0; attempt < 30; attempt++) {
      await new Promise((resolve) => setTimeout(resolve, 1000));
      try {
        const health = await fetch("/api/health").then((r) => r.json());
        if (health.version && `v${health.version}` !== before) {
          location.reload();
          return;
        }
      } catch {
        // Server is mid-restart; keep waiting.
      }
    }
    location.reload();
  } catch (error) {
    updateState.updating = false;
    els.updateBtn.classList.remove("updating");
    els.updateBtn.disabled = false;
    els.updateBtn.title = "Update failed \u2014 click to retry";
    appendLog({ type: "error", stage: "update", message: error.message });
  }
}

window.addEventListener("ultra-menu", (event) => {
  const action = String(event.detail || "");
  if (action === "help") openHelp();
  else if (action === "check-update") checkUpdate();
  else if (action === "update") applyUpdate();
});

function crawlPayload() {
  const url = els.urlInput.value.trim();
  const site = state.selectedSite || savedSiteForUrl(url);
  if (site && !state.selectedSite) state.selectedSite = site;
  const scope = site && !state.scopeOverride ? site.scope || "site" : selectedScope();
  const intent =
    site && !state.scopeOverride
      ? site.intent || ""
      : (els.categoryQuery && els.categoryQuery.value.trim()) || els.intentInput.value.trim();
  const payload = {
    url,
    site_id: site?.id || "",
    crawl_limit: Number(els.setupLimitInput.value || els.limitInput.value || 8),
    map_limit: state.skipCrawled
      ? Math.max(40, Number(els.setupLimitInput.value || els.limitInput.value || 8) * 4)
      : Number(els.setupLimitInput.value || els.limitInput.value || 8),
    scope,
    intent,
    pause_seconds: Number(els.pauseInput.value || 0),
    frequency: els.frequencyInput.value || "once",
    skip_crawled: Boolean(state.skipCrawled),
    bypass: Boolean(state.bypassMode),
    scope_override: Boolean(state.scopeOverride),
  };
  state.scope = payload.scope;
  state.startUrl = url;
  state.lastCrawl = payload;
  applyDisplaySettings();
  saveSetup(url, payload);
  els.limitInput.value = String(payload.crawl_limit);
  return payload;
}

function renderMosaic() {
  els.mosaic.replaceChildren();
  renderOtherLinks();
  if (listingScope()) return;
  const seen = new Set();
  for (const page of state.pages.values()) {
    seen.add(page.url);
    els.mosaic.append(pageCard(page, false));
  }
  let ghosts = 0;
  for (const url of state.discovered) {
    if (seen.has(url)) continue;
    if (ghosts >= 36) break;
    els.mosaic.append(pageCard({ url, title: "", status_code: "mapped" }, true));
    ghosts += 1;
  }
}

function renderOtherLinks() {
  if (!els.otherLinks || !els.otherLinksList) return;
  els.otherLinksList.replaceChildren();
  if (!listingScope()) {
    els.otherLinks.classList.add("hidden");
    return;
  }
  const seen = new Set();
  const rows = [];
  for (const listing of state.listings.values()) {
    if (isItemUrl(listing.url) || seen.has(listing.url)) continue;
    seen.add(listing.url);
    rows.push({ url: listing.url, title: listing.title || "" });
  }
  for (const page of state.pages.values()) {
    if (isItemUrl(page.url) || seen.has(page.url)) continue;
    seen.add(page.url);
    rows.push({ url: page.url, title: page.title || "" });
  }
  for (const url of state.discovered) {
    if (isItemUrl(url) || seen.has(url)) continue;
    seen.add(url);
    rows.push({ url, title: "" });
  }
  if (!rows.length) {
    els.otherLinks.classList.add("hidden");
    return;
  }
  els.otherLinks.classList.remove("hidden");
  if (els.otherLinksMeta) els.otherLinksMeta.textContent = String(rows.length);
  for (const row of rows) {
    els.otherLinksList.append(pageCard(row, !row.title));
  }
}

function pageCard(page, ghost) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = ghost ? "page-row ghost" : "page-row";
  if (page.status_code && Number(page.status_code) >= 400) button.classList.add("error");
  const title = listingTitle({
    title: page.title,
    url: page.url,
    id: pathOf(page.url).split("/").filter(Boolean).pop() || hostOf(page.url),
  });
  button.title = title;
  button.innerHTML = `
    <span class="page-title">${escapeHtml(title)}</span>
    <span class="page-open" aria-hidden="true">${LINK_ICON}</span>
  `;
  button.addEventListener("click", () => {
    openOriginal(page.url);
  });
  return button;
}

function renderListings() {
  els.listings.replaceChildren();
  applyDisplaySettings();
  for (const listing of visibleListings()) {
    const card = document.createElement("article");
    card.className = "listing";
    const photo =
      state.displayPhoto && listing.image
        ? `<img src="${escapeHtml(listing.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" />`
        : state.displayPhoto
          ? `<div class="listing-photo-empty" aria-hidden="true"></div>`
          : "";
    const detail = listing.description || listing.detail || [listing.name, listing.email, listing.phone, listing.form ? "contact form" : ""]
      .filter(Boolean)
      .join(" · ");
    const price = String(listing.price || "").trim();
    const href = listing.form || listing.url;
    card.innerHTML = `
      ${photo}
      <div class="listing-top">
        <h3>${escapeHtml(listingTitle(listing))}</h3>
        <a class="listing-open" href="${escapeHtml(href)}" target="_blank" rel="noreferrer" aria-label="Open original posting">${LINK_ICON}</a>
      </div>
      ${detail ? `<p>${escapeHtml(detail)}</p>` : ""}
      ${price ? `<strong class="listing-price">${escapeHtml(price)}</strong>` : ""}
    `;
    card.addEventListener("click", (event) => {
      if (event.target.closest("a")) return;
      event.preventDefault();
      openOriginal(listing.url);
    });
    els.listings.append(card);
  }
}

async function openPage(url) {
  els.inspectTitle.textContent = "Loading";
  els.inspectUrl.href = url;
  els.inspectUrl.textContent = displayUrl(url, 96);
  els.inspectUrl.title = decodeSafe(url);
  els.inspectBody.textContent = "";
  els.inspector.classList.remove("hidden");
  try {
    const response = await fetch(`/api/page?url=${encodeURIComponent(url)}`);
    if (!response.ok) throw new Error("No markdown for this URL yet");
    const payload = await response.json();
    els.inspectTitle.textContent = payload.page.title || hostOf(url);
    els.inspectBody.textContent = payload.markdown || payload.page.preview || "No content captured.";
  } catch (error) {
    els.inspectBody.textContent = error.message;
  }
}

function resetStopButton() {
  state.stopRequested = false;
  if (!els.stopBtn) return;
  els.stopBtn.disabled = false;
  els.stopBtn.textContent = "Stop";
}

function resetRun() {
  state.pages.clear();
  state.listings.clear();
  state.discovered = [];
  state.errors = [];
  state.emails = [];
  state.phones = [];
  resetStopButton();
  showBlockReport(false);
  els.eventLog.replaceChildren();
  resetTerminal();
  if (window.UltraRadar) window.UltraRadar.reset();
  renderMosaic();
  renderListings();
  renderStats();
  showLive();
}

function formatElapsed(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  if (hours) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  }
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

function parseStamp(value) {
  const ms = Date.parse(value || "");
  return Number.isFinite(ms) ? ms : 0;
}

function updateRunClock() {
  if (!els.meterTime) return;
  if (!state.runStartedAt) {
    els.meterTime.textContent = "0:00";
    return;
  }
  const end = state.runEndedAt || Date.now();
  els.meterTime.textContent = formatElapsed(end - state.runStartedAt);
}

function beginRunClock(startedAt) {
  state.runStartedAt = parseStamp(startedAt) || Date.now();
  state.runEndedAt = 0;
  updateRunClock();
}

function freezeRunClock(endedAt) {
  if (!state.runStartedAt) return;
  state.runEndedAt = parseStamp(endedAt) || Date.now();
  updateRunClock();
}

function resetTerminal() {
  if (!els.terminalLog) return;
  state.terminalPinned = true;
  els.terminalLog.replaceChildren();
  const idle = document.createElement("li");
  idle.className = "idle";
  idle.textContent = "Waiting for a crawl";
  els.terminalLog.append(idle);
}

function terminalNearBottom() {
  if (!els.terminalLog) return true;
  return els.terminalLog.scrollHeight - els.terminalLog.scrollTop - els.terminalLog.clientHeight < 18;
}

function appendTerminal(text, kind = "") {
  if (!els.terminalLog || !text) return;
  const idle = els.terminalLog.querySelector(".idle");
  if (idle) idle.remove();
  const pinned = state.terminalPinned && terminalNearBottom();
  const item = document.createElement("li");
  if (kind) item.classList.add(kind);
  const stamp = document.createElement("span");
  stamp.className = "stamp";
  stamp.textContent = new Date().toLocaleTimeString([], { hour12: false });
  item.append(stamp, document.createTextNode(text));
  els.terminalLog.append(item);
  if (pinned) els.terminalLog.scrollTop = els.terminalLog.scrollHeight;
}

function terminalText(event) {
  if (event.type === "status") return displayMessage(event.message || event.phase || "");
  if (event.type === "page") return displayUrl(event.page?.url || "");
  if (event.type === "discovered") return `Mapped ${displayUrl(event.url || "")}`.trim();
  if (event.type === "error") return displayMessage(event.message || "Error");
  if (event.type === "log") return displayMessage(event.message || "");
  if (event.type === "done") return displayMessage(event.message || "Crawl complete");
  return "";
}

function applyEvent(event) {
  if (event.type === "hello" && event.state) {
    state.engineRunning = Boolean(event.state.running);
    if (!state.followLive) {
      syncEngineControls();
      return;
    }
    hydrate(event.state);
    return;
  }
  if (!state.followLive) {
    if (event.type === "status" && ["start", "scrape", "map", "crawl", "stopping"].includes(event.phase)) {
      state.engineRunning = true;
      syncEngineControls();
    }
    if (event.type === "done") {
      state.engineRunning = false;
      resetStopButton();
      syncEngineControls();
      loadDashboard();
      loadSources();
      if (state.groupScan?.active) setTimeout(runNextGroupScan, 250);
    }
    return;
  }
  if (event.type === "status") {
    if (event.phase === "start") {
      state.scope = event.scope || state.scope || "site";
      state.startUrl = event.message ? state.startUrl : state.startUrl;
      resetRun();
      beginRunClock(event.ts);
    }
    if (state.stopRequested && ["start", "scrape", "map", "crawl"].includes(event.phase)) {
      setPhase("stopping", "Stopping");
    } else {
      setPhase(event.phase, event.message);
    }
    els.streamTitle.textContent = displayMessage(event.message) || "Agent";
    els.streamTitle.title = event.message ? decodeSafe(event.message) : "";
    if (event.message) {
      els.hudHost.textContent = displayMessage(event.message);
      els.hudHost.title = decodeSafe(event.message);
    }
  }
  if (event.type === "contacts") {
    state.emails = event.emails || state.emails;
    state.phones = event.phones || state.phones;
    renderStats();
  }
  if (event.type === "page") {
    state.pages.set(event.page.url, event.page);
    if (window.UltraRadar) window.UltraRadar.addBlip("page", event.page.url);
    renderMosaic();
  }
  if (event.type === "listing") {
    const previous = state.listings.get(event.listing.url) || {};
    state.listings.set(event.listing.url, { ...previous, ...event.listing });
    if (window.UltraRadar) window.UltraRadar.addBlip("listing", event.listing.url);
    renderListings();
    renderMosaic();
    renderStats();
    return;
  }
  if (event.type !== "hello") {
    const line = terminalText(event);
    if (line) {
      appendTerminal(line, event.type === "error" ? "error" : event.level === "warn" ? "warn" : "");
    }
  }
  if (event.type === "discovered") {
    if (!state.discovered.includes(event.url)) state.discovered.push(event.url);
    if (window.UltraRadar) window.UltraRadar.addBlip("map", event.url);
    renderMosaic();
    renderStats();
    return;
  }
  if (event.type === "error") {
    if (relatedError(event)) {
      state.errors.push(event);
      if (window.UltraRadar) window.UltraRadar.addBlip("error", event.message);
      setPhase("error", event.message);
      if (siteUnreachable(event)) showBlockReport(true);
    }
  }
  if (event.type === "log" && siteUnreachable(event)) {
    showBlockReport(true);
  }
  if (event.type === "done") {
    state.engineRunning = false;
    resetStopButton();
    if (event.stopped) {
      setPhase("stopped", event.message || "Stopped");
    } else if (state.errors.length) {
      setPhase("error", state.errors[state.errors.length - 1].message || "Crawl finished with errors");
    } else {
      setPhase("done", "Crawl complete");
    }
    if (siteUnreachable(event)) showBlockReport(true);
    freezeRunClock(event.ts);
    loadDashboard();
    loadSources();
    maybePromptSaveSite();
    if (state.groupScan?.active) setTimeout(runNextGroupScan, 250);
  }
  if (event.type !== "hello") appendLog(event);
  renderStats();
}

function snapshotBlocked(snapshot) {
  return Boolean(
    snapshot?.summary?.site_unreachable ||
      (snapshot?.errors || []).some((item) => siteUnreachable(item)) ||
      (snapshot?.events || []).some((event) => siteUnreachable(event)),
  );
}

function hydrate(snapshot) {
  state.engineRunning = Boolean(snapshot.running);
  resetRun();
  if (snapshotBlocked(snapshot)) showBlockReport(true);
  if (!snapshot.url && !snapshot.pages?.length) {
    els.emptyState.classList.remove("hidden");
    els.liveView.classList.add("hidden");
    setPhase(snapshot.phase || "idle");
    state.runStartedAt = 0;
    state.runEndedAt = 0;
    updateRunClock();
    return;
  }
  if (snapshot.started_at) {
    beginRunClock(snapshot.started_at);
    if (!snapshot.running) {
      const last = (snapshot.events || []).at(-1);
      freezeRunClock(last?.ts || snapshot.started_at);
    }
  }
  showLive();
  if (state.selectedSite && !state.scopeOverride) {
    applyCategory(state.selectedSite.scope || "site", state.selectedSite.intent || "");
  } else {
    applyCategory(snapshot.options?.scope || state.scope || "site", snapshot.options?.intent || state.intent || "");
  }
  state.startUrl = snapshot.url || "";
  state.activeSiteId = snapshot.source?.id || "";
  state.emails = snapshot.emails || [];
  state.phones = snapshot.phones || [];
  applyDisplaySettings();
  for (const page of snapshot.pages || []) {
    state.pages.set(page.url, page);
    if (window.UltraRadar) window.UltraRadar.addBlip("page", page.url);
  }
  for (const listing of snapshot.listings || []) {
    state.listings.set(listing.url, listing);
    if (window.UltraRadar) window.UltraRadar.addBlip("listing", listing.url);
  }
  state.discovered = snapshot.discovered || [];
  for (const url of state.discovered) {
    if (window.UltraRadar) window.UltraRadar.addBlip("map", url);
  }
  state.errors = (snapshot.errors || []).filter((event) => relatedError(event));
  if (snapshotBlocked(snapshot)) {
    showBlockReport(true);
  }
  for (const event of snapshot.events || []) {
    if (event.type === "hello") continue;
    appendLog(event);
    const line = terminalText(event);
    if (line) {
      appendTerminal(line, event.type === "error" ? "error" : event.level === "warn" ? "warn" : "");
    }
  }
  els.hudHost.textContent = snapshot.url ? displayUrl(snapshot.url) : "Press Crawl to start the sweep";
  els.hudHost.title = snapshot.url ? decodeSafe(snapshot.url) : "";
  setPhase(snapshot.phase, snapshot.url ? displayUrl(snapshot.url) : "");
  renderMosaic();
  renderListings();
  renderStats();
}

async function loadTypes() {
  const response = await fetch("/api/types");
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(errorDetail(payload, "Could not load types"));
  state.types = payload.types || [];
  const editing = state.sites.find((site) => site.id === state.editingSiteId);
  if (!els.siteEditor.classList.contains("hidden")) {
    state.editingKinds = siteKinds({ kinds: state.editingKinds, kind: state.editingKinds[0] || editing?.kind });
    renderSiteTags();
  }
  if (!els.typeSettings.classList.contains("hidden")) renderTypeList();
}

function showGroupError(message) {
  if (!els.groupError) return;
  els.groupError.textContent = message || "";
  els.groupError.classList.toggle("hidden", !message);
}

const UNGROUPED_KEY = "__ungrouped__";

function knownGroup(groupId) {
  return state.groups.some((item) => item.id === groupId);
}

function groupExpandKey(groupId) {
  return groupId || UNGROUPED_KEY;
}

function isGroupExpanded(groupId) {
  return state.expandedGroups.includes(groupExpandKey(groupId));
}

function setGroupExpanded(groupId, expanded) {
  const key = groupExpandKey(groupId);
  const has = state.expandedGroups.includes(key);
  if (expanded && !has) state.expandedGroups.push(key);
  if (!expanded && has) {
    state.expandedGroups = state.expandedGroups.filter((item) => item !== key);
  }
}

function pruneExpandedGroups() {
  const valid = new Set(state.groups.map((group) => group.id));
  valid.add(UNGROUPED_KEY);
  state.expandedGroups = state.expandedGroups.filter((key) => valid.has(key));
  if (state.activeGroup && !knownGroup(state.activeGroup)) state.activeGroup = "";
}

function compareGroupNames(left, right) {
  return String(left || "").localeCompare(String(right || ""), undefined, { sensitivity: "base" });
}

function orderedGroups() {
  return state.groups.slice().sort((a, b) => compareGroupNames(a.name, b.name));
}

function siteGroupId(site) {
  const groupId = String(site?.group || "");
  return knownGroup(groupId) ? groupId : "";
}

function orderedGroupSections() {
  const sections = orderedGroups().map((group) => ({ id: group.id, name: group.name }));
  const hasUngrouped = state.sites.some((site) => !siteGroupId(site));
  if (hasUngrouped) sections.push({ id: "", name: "Ungrouped" });
  sections.sort((a, b) => compareGroupNames(a.name, b.name));
  return sections;
}

function sitesInGroup(groupId) {
  return state.sites
    .filter((site) => siteGroupId(site) === groupId && siteMatchesStatusFilter(site))
    .sort((a, b) => compareGroupNames(a.name, b.name));
}

const STATUS_FILTERS = ["all", "green", "orange", "red", "new"];

function savedStatusFilter() {
  try {
    const value = String(localStorage.getItem("ultra-site-status") || "all").trim().toLowerCase();
    return STATUS_FILTERS.includes(value) ? value : "all";
  } catch {
    return "all";
  }
}

function persistStatusFilter() {
  try {
    localStorage.setItem("ultra-site-status", state.statusFilter || "all");
  } catch {}
}

function siteMatchesStatusFilter(site) {
  const filter = STATUS_FILTERS.includes(state.statusFilter) ? state.statusFilter : "all";
  if (filter === "all") return true;
  const status = siteTestStatus(site);
  if (filter === "green") return status === "listings";
  if (filter === "orange") return status === "crawled";
  if (filter === "red") return status === "failed";
  if (filter === "new") return !status;
  return true;
}

function emptySourceMessage(grouped = false) {
  const filter = STATUS_FILTERS.includes(state.statusFilter) ? state.statusFilter : "all";
  if (filter === "green") return grouped ? "No green sites in this group." : "No green sites.";
  if (filter === "orange") return grouped ? "No orange sites in this group." : "No orange sites.";
  if (filter === "red") return grouped ? "No red sites in this group." : "No red sites.";
  if (filter === "new") return grouped ? "No new sites in this group." : "No new sites.";
  return grouped ? "No sites in this group yet." : "No sites yet.";
}

function renderStatusFilters() {
  if (!els.statusFilters) return;
  if (!STATUS_FILTERS.includes(state.statusFilter)) state.statusFilter = "all";
  for (const button of els.statusFilters.querySelectorAll(".status-filter")) {
    const active = (button.dataset.status || "all") === state.statusFilter;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", active ? "true" : "false");
  }
}

function fillSiteGroupSelect(selected) {
  if (!els.siteGroup) return;
  const chosen = knownGroup(selected) ? selected : "";
  els.siteGroup.replaceChildren();
  const none = document.createElement("option");
  none.value = "";
  none.textContent = "None";
  els.siteGroup.append(none);
  for (const group of orderedGroups()) {
    const option = document.createElement("option");
    option.value = group.id;
    option.textContent = group.name;
    els.siteGroup.append(option);
  }
  els.siteGroup.value = chosen;
}

function renderGroupTabs() {
  if (state.draggingSiteId) return;
  pruneExpandedGroups();
  const showTools = Boolean(state.activeGroup) && !state.editingGroupId && !state.confirmingGroupDelete;
  if (els.groupTools) els.groupTools.classList.toggle("hidden", !showTools);
  if (els.siteEditor && !els.siteEditor.classList.contains("hidden") && els.siteGroup) {
    fillSiteGroupSelect(els.siteGroup.value);
  }
}

function toggleGroupSection(groupId) {
  const nextExpanded = !isGroupExpanded(groupId);
  setGroupExpanded(groupId, nextExpanded);
  if (groupId && nextExpanded) state.activeGroup = groupId;
  if (state.activeGroup && !isGroupExpanded(state.activeGroup)) {
    const expandedNamed = orderedGroups().find((group) => isGroupExpanded(group.id));
    state.activeGroup = expandedNamed ? expandedNamed.id : "";
  }
  hideGroupEditor();
  hideGroupDeleteConfirm();
  renderGroupTabs();
  loadSources();
}

function appendSourceRow(source, parent) {
  const row = document.createElement("div");
  row.className = "source";
  row.dataset.siteId = source.id;
  const host = hostOf(source.crawl_url || source.url);
  row.innerHTML = `
      <button type="button" class="source-pick" title="${escapeHtml(source.name)}">
        <span class="source-head"><img class="source-favicon" src="/api/favicon?host=${encodeURIComponent(host)}" alt="" loading="lazy" decoding="async" /><strong>${escapeHtml(source.name)}</strong></span>
      </button>
      <span class="source-actions">
        <button type="button" class="source-scan${isSiteScanning(source.id) ? " running" : ""}" title="${isSiteScanning(source.id) ? `Stop scanning ${escapeHtml(source.name)}` : `Scan ${escapeHtml(source.name)}`}" aria-label="${isSiteScanning(source.id) ? `Stop scanning ${escapeHtml(source.name)}` : `Scan ${escapeHtml(source.name)}`}">
          ${isSiteScanning(source.id) ? SOURCE_STOP_ICON : SOURCE_SCAN_ICON}
        </button>
        ${siteStatusDot(source)}
        <button type="button" class="source-edit" title="Edit ${escapeHtml(source.name)}" aria-label="Edit ${escapeHtml(source.name)}">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14.1 5.1 18.9 9.9 8.4 20.4H3.6v-4.8L14.1 5.1z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="m12.7 6.5 4.8 4.8" fill="none" stroke="currentColor" stroke-width="1.7"/></svg>
        </button>
      </span>
    `;
  const favicon = row.querySelector(".source-favicon");
  if (favicon) {
    favicon.addEventListener("error", () => {
      const fallback = document.createElement("span");
      fallback.className = "source-favicon fallback";
      fallback.setAttribute("aria-hidden", "true");
      favicon.replaceWith(fallback);
    });
  }
  if (state.selectedSite?.id === source.id) row.classList.add("active");
  bindSiteDrag(row, source);
  row.querySelector(".source-pick").addEventListener("click", () => {
    if (state.suppressSiteClick || modalOpen()) return;
    selectSite(source);
  });
  row.querySelector(".source-scan").addEventListener("click", (event) => {
    event.stopPropagation();
    if (state.suppressSiteClick || modalOpen()) return;
    scanSingleSite(source);
  });
  row.querySelector(".source-edit").addEventListener("click", (event) => {
    event.stopPropagation();
    if (state.suppressSiteClick || modalOpen()) return;
    state.selectedSite = source;
    state.scopeOverride = false;
    els.urlInput.value = source.crawl_url || source.url;
    setDomainLocked(true);
    if (source.scope) applyCategory(source.scope, source.intent || "");
    for (const node of els.sourceList.querySelectorAll(".source")) {
      node.classList.toggle("active", node.dataset.siteId === source.id);
    }
    openSiteEditor(source);
  });
  parent.append(row);
}

function appendGroupSection(section) {
  const expanded = isGroupExpanded(section.id);
  const sources = sitesInGroup(section.id);
  const count = sources.length;
  const header = document.createElement("div");
  header.setAttribute("role", "button");
  header.tabIndex = 0;
  header.className = `group-header${expanded ? " expanded" : ""}`;
  header.dataset.group = section.id;
  header.setAttribute("aria-expanded", expanded ? "true" : "false");
  header.setAttribute("aria-label", `${section.name}, ${count} ${count === 1 ? "site" : "sites"}`);
  header.title = `${expanded ? "Collapse" : "Expand"} ${section.name}`;
  const scanning = isGroupScanning(section.id);
  header.innerHTML = `
      <span class="group-header-chevron" aria-hidden="true">
        <svg viewBox="0 0 16 16"><path d="M6 3.5 11 8 6 12.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>
      </span>
      <span class="group-header-label">${escapeHtml(section.name)}</span>
      <button type="button" class="group-scan${scanning ? " running" : ""}" title="${scanning ? `Stop scanning ${escapeHtml(section.name)}` : `Scan all sites in ${escapeHtml(section.name)}`}">
        ${scanning ? GROUP_STOP_ICON : GROUP_SCAN_ICON}
      </button>
      <span class="group-header-count">${count}</span>
    `;
  header.addEventListener("click", () => {
    if (modalOpen() || state.suppressSiteClick) return;
    toggleGroupSection(section.id);
  });
  header.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    if (event.target.closest(".group-scan")) return;
    event.preventDefault();
    if (modalOpen() || state.suppressSiteClick) return;
    toggleGroupSection(section.id);
  });
  header.querySelector(".group-scan").addEventListener("click", (event) => {
    event.stopPropagation();
    if (modalOpen() || state.suppressSiteClick) return;
    startGroupScan(section);
  });
  els.sourceList.append(header);
  if (!expanded) return;
  const body = document.createElement("div");
  body.className = "group-sites";
  body.dataset.group = section.id;
  const query = String(state.groupQueries[section.id] || "");
  const needle = query.trim().toLowerCase();
  const visible = needle
    ? sources.filter((site) => String(site.name || "").toLowerCase().includes(needle))
    : sources;
  if (!sources.length) {
    const empty = document.createElement("p");
    empty.className = "source-empty";
    empty.textContent = emptySourceMessage(true);
    body.append(empty);
  }
  // Big groups (> 10 sites) get a text filter under the group name.
  if (count > 10) {
    const filterRow = document.createElement("div");
    filterRow.className = "group-filter";
    const input = document.createElement("input");
    input.type = "search";
    input.placeholder = `Filter ${count} sites…`;
    input.setAttribute("aria-label", `Filter sites in ${section.name}`);
    input.value = query;
    const note = document.createElement("p");
    note.className = "source-empty hidden";
    note.textContent = "No sites match that filter.";
    input.addEventListener("input", () => {
      state.groupQueries[section.id] = input.value;
      const term = input.value.trim().toLowerCase();
      let shown = 0;
      for (const row of body.querySelectorAll(".source")) {
        const site = state.sites.find((item) => item.id === row.dataset.siteId);
        const hit = !term || String(site?.name || "").toLowerCase().includes(term);
        row.classList.toggle("hidden", !hit);
        if (hit) shown += 1;
      }
      note.classList.toggle("hidden", shown > 0);
    });
    filterRow.append(input, note);
    body.append(filterRow);
  }
  for (const source of visible) appendSourceRow(source, body);
  if (count > 10 && !visible.length) {
    const note = body.querySelector(".group-filter .source-empty");
    if (note) note.classList.remove("hidden");
  }
  els.sourceList.append(body);
}

function isGroupScanning(groupId) {
  return Boolean(state.groupScan?.active && state.groupScan.groupId === groupId);
}

function isSiteScanning(siteId) {
  if (!siteId) return false;
  if (state.groupScan?.active && state.groupScan.current === siteId) return true;
  return Boolean(state.engineRunning) && state.activeSiteId === siteId;
}

function renderSourceScanButtons() {
  for (const row of els.sourceList.querySelectorAll(".source")) {
    const button = row.querySelector(".source-scan");
    if (!button) continue;
    const siteId = row.dataset.siteId || "";
    const site = state.sites.find((item) => item.id === siteId);
    const name = site?.name || "site";
    const scanning = isSiteScanning(siteId);
    button.classList.toggle("running", scanning);
    button.innerHTML = scanning ? SOURCE_STOP_ICON : SOURCE_SCAN_ICON;
    button.title = scanning ? `Stop scanning ${name}` : `Scan ${name}`;
    button.setAttribute("aria-label", button.title);
  }
}

async function scanSingleSite(source) {
  if (!source) return;
  if (isSiteScanning(source.id)) {
    fetch("/api/stop", { method: "POST" }).catch(() => {});
    return;
  }
  closeSiteEditor();
  closeTypeSettings();
  closeSetup();
  markSelectedSite(source);
  state.selectedSite = source;
  state.scopeOverride = false;
  state.activeSiteId = source.id;
  state.followLive = true;
  state.viewingPrevious = false;
  state.engineRunning = true;
  resetRun();
  beginRunClock();
  const host = hostOf(source.crawl_url || source.url);
  els.hudHost.textContent = host;
  setPhase("start", `Starting ${host}`);
  els.streamTitle.textContent = source.name || host;
  renderSourceScanButtons();
  try {
    const response = await fetch("/api/crawl", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(groupScanPayload(source)),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(body, "Scan failed"));
  } catch (error) {
    state.engineRunning = false;
    state.activeSiteId = "";
    setPhase("error", error.message);
    freezeRunClock();
    appendLog({ type: "error", stage: "desktop", message: `${source.name}: ${error.message}` });
  }
}

function groupScanPayload(site) {
  const limit = Number(site.crawl_limit || els.limitInput?.value || 8);
  return {
    url: site.crawl_url || site.url,
    site_id: site.id || "",
    crawl_limit: limit,
    map_limit: state.skipCrawled ? Math.max(40, limit * 4) : limit,
    scope: site.scope || "site",
    intent: site.intent || "",
    pause_seconds: Number(site.pause_seconds ?? 3),
    frequency: "once",
    skip_crawled: state.skipCrawled,
    bypass: Boolean(state.bypassMode),
    scope_override: false,
  };
}

function startGroupScan(section) {
  if (state.groupScan?.active) {
    stopGroupScan();
    return;
  }
  const sources = sitesInGroup(section.id);
  if (!sources.length) return;
  state.groupScan = {
    active: true,
    groupId: section.id,
    name: section.name,
    queue: sources.map((site) => site.id),
    current: "",
    stopping: false,
  };
  renderGroupScanButtons();
  renderSourceScanButtons();
  runNextGroupScan();
}

async function runNextGroupScan() {
  const scan = state.groupScan;
  if (!scan?.active) return;
  if (scan.stopping) {
    finishGroupScan();
    return;
  }
  while (scan.queue.length) {
    const siteId = scan.queue.shift();
    const site = state.sites.find((item) => item.id === siteId);
    if (!site) continue;
    scan.current = siteId;
    state.activeSiteId = siteId;
    renderGroupScanButtons();
    try {
      const response = await fetch("/api/crawl", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(groupScanPayload(site)),
      });
      if (response.status === 409) {
        // A manual crawl is already running; wait for its done event and retry.
        scan.queue.unshift(siteId);
        scan.current = "";
        return;
      }
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        appendLog({ type: "error", stage: "desktop", message: `${site.name}: ${errorDetail(body, "Scan failed")}` });
        continue;
      }
      state.followLive = true;
      state.viewingPrevious = false;
      state.engineRunning = true;
      return;
    } catch (error) {
      appendLog({ type: "error", stage: "desktop", message: `${site.name}: ${error.message}` });
    }
  }
  finishGroupScan();
}

function stopGroupScan() {
  const scan = state.groupScan;
  if (!scan?.active) return;
  scan.stopping = true;
  scan.queue = [];
  renderGroupScanButtons();
  fetch("/api/stop", { method: "POST" }).catch(() => {});
}

function finishGroupScan() {
  state.groupScan = null;
  state.activeSiteId = "";
  renderGroupScanButtons();
  renderSourceScanButtons();
  loadSources();
}

function renderGroupScanButtons() {
  for (const header of els.sourceList.querySelectorAll(".group-header")) {
    const button = header.querySelector(".group-scan");
    if (!button) continue;
    const scanning = isGroupScanning(header.dataset.group || "");
    button.classList.toggle("running", scanning);
    button.innerHTML = scanning ? GROUP_STOP_ICON : GROUP_SCAN_ICON;
    const name = header.querySelector(".group-header-label")?.textContent || "group";
    button.title = scanning ? `Stop scanning ${name}` : `Scan all sites in ${name}`;
    button.setAttribute("aria-label", button.title);
  }
  renderSourceScanButtons();
}

function hideGroupEditor() {
  state.editingGroupId = "";
  if (els.groupEditor) els.groupEditor.classList.add("hidden");
  if (els.groupNameInput) els.groupNameInput.value = "";
  renderGroupTabs();
}

function hideGroupDeleteConfirm() {
  state.confirmingGroupDelete = false;
  if (els.groupDeleteConfirm) els.groupDeleteConfirm.classList.add("hidden");
  renderGroupTabs();
}

function openGroupEditor(group) {
  hideGroupDeleteConfirm();
  state.editingGroupId = group?.id || "new";
  if (els.groupTools) els.groupTools.classList.add("hidden");
  if (els.groupEditor) els.groupEditor.classList.remove("hidden");
  if (els.groupNameInput) {
    els.groupNameInput.value = group?.name || "";
    els.groupNameInput.focus();
  }
  showGroupError("");
}

async function loadGroups() {
  try {
    const response = await fetch("/api/groups");
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(payload, "Could not load groups"));
    state.groups = payload.groups || [];
  } catch {
    if (!Array.isArray(state.groups)) state.groups = [];
  }
  pruneExpandedGroups();
  renderGroupTabs();
}

async function saveGroup(event) {
  event.preventDefault();
  const name = (els.groupNameInput?.value || "").trim();
  const editing = state.editingGroupId && state.editingGroupId !== "new" ? state.editingGroupId : "";
  try {
    const response = await fetch(editing ? `/api/groups/${encodeURIComponent(editing)}` : "/api/groups", {
      method: editing ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(body, "Could not save group"));
    hideGroupEditor();
    await loadGroups();
    if (!editing && body.id) {
      state.activeGroup = body.id;
      setGroupExpanded(body.id, true);
      renderGroupTabs();
    }
    await loadSources();
    showGroupError("");
  } catch (error) {
    showGroupError(error.message);
  }
}

async function deleteActiveGroup() {
  if (!state.activeGroup) return;
  try {
    const response = await fetch(`/api/groups/${encodeURIComponent(state.activeGroup)}`, { method: "DELETE" });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(body, "Could not delete group"));
    setGroupExpanded(state.activeGroup, false);
    state.activeGroup = "";
    hideGroupDeleteConfirm();
    await loadGroups();
    await loadSources();
    showGroupError("");
  } catch (error) {
    showGroupError(error.message);
  }
}

async function refreshCatalog() {
  try {
    await loadTypes();
  } catch (error) {
    showTypeError(error.message);
  }
  await loadGroups();
  await loadSources();
}

function clearGroupDropTargets() {
  for (const tab of document.querySelectorAll(".group-tab.drop-target, .group-header.drop-target")) {
    tab.classList.remove("drop-target");
  }
}

function draggedSiteId(event) {
  return (
    event.dataTransfer?.getData("application/x-ultra-site") ||
    event.dataTransfer?.getData("text/plain") ||
    state.draggingSiteId ||
    ""
  );
}

async function assignSiteToGroup(siteId, groupId) {
  const site = state.sites.find((item) => item.id === siteId);
  const nextGroup = String(groupId || "");
  if (!site) return;
  if (nextGroup && !knownGroup(nextGroup)) return;
  if (String(site.group || "") === nextGroup) return;
  try {
    const response = await fetch(`/api/sources/${encodeURIComponent(siteId)}/group`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group: nextGroup }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(body, "Could not move the site"));
    showGroupError("");
    state.draggingSiteId = "";
    await loadSources();
  } catch (error) {
    showGroupError(error.message);
  }
}

function bindSiteDrag(row, source) {
  row.draggable = true;
  row.addEventListener("dragstart", (event) => {
    if (modalOpen()) {
      event.preventDefault();
      return;
    }
    state.draggingSiteId = source.id;
    state.suppressSiteClick = true;
    row.classList.add("dragging");
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", source.id);
      event.dataTransfer.setData("application/x-ultra-site", source.id);
    }
  });
  row.addEventListener("dragend", () => {
    row.classList.remove("dragging");
    clearGroupDropTargets();
    state.draggingSiteId = "";
    window.setTimeout(() => {
      state.suppressSiteClick = false;
    }, 0);
  });
  row.addEventListener(
    "click",
    (event) => {
      if (!state.suppressSiteClick) return;
      event.preventDefault();
      event.stopPropagation();
    },
    true,
  );
  for (const node of row.querySelectorAll("button, img")) {
    node.draggable = false;
  }
}

async function addType(event) {
  event.preventDefault();
  if (state.addingType) return;
  const name = els.typeName.value.trim();
  state.addingType = true;
  if (els.typeAdd) els.typeAdd.disabled = true;
  try {
    const response = await fetch("/api/types", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(body, "Could not add type"));
    els.typeName.value = "";
    state.editingTypeId = "";
    state.confirmingTypeId = "";
    showTypeError("");
    await refreshCatalog();
    els.typeName.focus();
  } catch (error) {
    showTypeError(error.message);
  } finally {
    state.addingType = false;
    if (els.typeAdd) els.typeAdd.disabled = false;
  }
}

async function renameType(typeId, name) {
  try {
    const response = await fetch(`/api/types/${encodeURIComponent(typeId)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: String(name || "").trim() }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(body, "Could not rename type"));
    state.editingTypeId = "";
    showTypeError("");
    await refreshCatalog();
  } catch (error) {
    showTypeError(error.message);
  }
}

async function deleteType(item) {
  if (!item?.id || state.deletingType) return;
  state.deletingType = true;
  for (const button of els.typeList.querySelectorAll(".type-delete-confirm button")) {
    button.disabled = true;
  }
  try {
    const response = await fetch(`/api/types/${encodeURIComponent(item.id)}`, { method: "DELETE" });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(body, "Could not delete type"));
    state.confirmingTypeId = "";
    showTypeError("");
    state.deletingType = false;
    await refreshCatalog();
    if (state.selectedSite) {
      const updated = state.sites.find((site) => site.id === state.selectedSite.id);
      if (updated) state.selectedSite = updated;
    }
  } catch (error) {
    showTypeError(error.message);
  } finally {
    state.deletingType = false;
  }
}

async function loadSources() {
  const response = await fetch("/api/sources");
  const payload = await response.json();
  state.sites = payload.sources || [];
  if (state.selectedSite) {
    const fresh = state.sites.find((site) => site.id === state.selectedSite.id);
    if (fresh) state.selectedSite = fresh;
  }
  renderStats();
  if (state.draggingSiteId) return;
  const scrollTop = els.sourceList.scrollTop;
  els.sourceList.replaceChildren();
  pruneExpandedGroups();
  const sections = orderedGroupSections();
  if (!sections.length) {
    const empty = document.createElement("p");
    empty.className = "source-empty";
    empty.textContent = emptySourceMessage();
    els.sourceList.append(empty);
  }
  for (const section of sections) appendGroupSection(section);
  if (!els.siteEditor.classList.contains("hidden")) {
    const editing = state.sites.find((site) => site.id === state.editingSiteId);
    setSiteTags(editing);
  }
  els.sourceList.scrollTop = scrollTop;
}

async function saveSite(event) {
  event.preventDefault();
  if (els.siteDeleteConfirm && !els.siteDeleteConfirm.classList.contains("hidden")) return;
  const payload = sitePayload();
  const editing = state.editingSiteId;
  try {
    const response = await fetch(editing ? `/api/sources/${editing}` : "/api/sources", {
      method: editing ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(errorDetail(body, "Could not save site"));
    markSelectedSite(body);
    closeSiteEditor();
    await loadSources();
  } catch (error) {
    els.siteError.textContent = error.message;
    els.siteError.classList.remove("hidden");
  }
}

async function deleteSite(site) {
  if (!site?.id || state.deletingSite) return;
  state.deletingSite = true;
  if (els.siteDeleteYes) els.siteDeleteYes.disabled = true;
  try {
    const response = await fetch(`/api/sources/${site.id}`, { method: "DELETE" });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(body, "Could not delete site"));
    if (state.selectedSite?.id === site.id) {
      state.selectedSite = null;
      els.urlInput.value = "";
      setDomainLocked(false);
    }
    closeSiteEditor();
    await loadSources();
  } catch (error) {
    els.siteError.textContent = error.message;
    els.siteError.classList.remove("hidden");
    if (els.siteDeleteYes) els.siteDeleteYes.disabled = false;
  } finally {
    state.deletingSite = false;
  }
}

async function loadDashboard() {
  try {
    const response = await fetch("/api/dashboard");
    const payload = await response.json();
    els.dashSites.textContent = String(payload.sites || 0);
    els.dashPages.textContent = String(payload.pages || 0);
    els.dashInfo.textContent = String(payload.info || 0);
    if (payload.catalog && typeof payload.catalog === "object") {
      state.catalogStats = {
        pages: Number(payload.catalog.pages || 0),
        listings: Number(payload.catalog.listings || 0),
        mapped: Number(payload.catalog.mapped || 0),
        errors: Number(payload.catalog.errors || 0),
      };
      renderStats();
    }
  } catch {
    /* keep the last dashboard values */
  }
}

async function pingHealth() {
  try {
    const response = await fetch("/api/health");
    const payload = await response.json();
    els.enginePill.dataset.ok = payload.ok ? "true" : "false";
    els.engineText.textContent = payload.ok
      ? `${payload.engine.engine || "Firecrawl"} ${payload.engine.version || ""}`.trim()
      : payload.engine.error || "Engine offline";
    if (els.composerEngine) {
      els.composerEngine.dataset.ok = els.enginePill.dataset.ok;
      els.composerEngine.title = els.engineText.textContent;
    }
    if (payload.version && els.footerVersion) {
      els.footerVersion.textContent = `v${payload.version}`;
    }
  } catch {
    els.enginePill.dataset.ok = "false";
    els.engineText.textContent = "Engine offline";
    if (els.composerEngine) {
      els.composerEngine.dataset.ok = "false";
      els.composerEngine.title = "Engine offline";
    }
  }
}

function startCrawl(event) {
  event.preventDefault();
  if (modalOpen()) return;
  const typed = els.urlInput.value.trim();
  if (!typed) {
    els.urlInput.focus();
    return;
  }
  const matched = savedSiteForUrl(typed);
  if (matched) {
    // Known site: crawl immediately with its saved settings — no setup panel.
    state.selectedSite = matched;
    updateListingsTitle();
    state.scopeOverride = false;
    els.urlInput.value = matched.crawl_url || matched.url;
    setDomainLocked(true);
    for (const node of els.sourceList.querySelectorAll(".source")) {
      node.classList.toggle("active", node.dataset.siteId === matched.id);
    }
    applyCategory(matched.scope || "site", matched.intent || "");
    syncSetupInputs(matched);
    runCrawl(event);
    return;
  }
  // Unknown site: open the setup panel ("new crawl settings") to collect settings first.
  state.selectedSite = null;
  updateListingsTitle();
  setDomainLocked(false);
  openSetup();
}

async function runCrawl(event) {
  event.preventDefault();
  const payload = crawlPayload();
  if (!payload.url) {
    els.urlInput.focus();
    return;
  }
  closeSetup();
  hideSaveSitePrompt();
  state.followLive = true;
  state.viewingPrevious = false;
  state.engineRunning = true;
  state.adHocCrawl = !savedSiteForUrl(payload.url);
  resetRun();
  beginRunClock();
  els.hudHost.textContent = hostOf(payload.url);
  setPhase("start", `Starting ${hostOf(payload.url)}`);
  appendTerminal(`Starting ${displayUrl(payload.url)}`);
  try {
    const response = await fetch("/api/crawl", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(errorDetail(body));
    els.streamTitle.textContent = body.source?.name || hostOf(payload.url);
    state.activeSiteId = payload.site_id || "";
  } catch (error) {
    setPhase("error", error.message);
    freezeRunClock();
    appendLog({ type: "error", stage: "desktop", message: error.message });
    appendTerminal(error.message, "error");
    renderStats();
  }
}

async function exportResults(fmt) {
  try {
    const response = await fetch(`/api/export/${fmt}`);
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(errorDetail(payload) || "Export failed");
    }
    const blob = await response.blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    const disposition = response.headers.get("Content-Disposition") || "";
    const named = /filename="([^"]+)"/.exec(disposition);
    const host = hostOf(state.lastCrawl?.url || state.startUrl || "site");
    const stamp = new Date().toISOString().slice(0, 10);
    link.download = named ? named[1] : `Ultra - ${host} - ${stamp}.${fmt}`;
    link.click();
    URL.revokeObjectURL(link.href);
  } catch (error) {
    appendLog({ type: "error", stage: "export", message: error.message });
  }
}

function connectEvents() {
  const source = new EventSource("/api/events");
  source.onmessage = (message) => {
    try {
      applyEvent(JSON.parse(message.data));
    } catch {
      /* ignore malformed frames */
    }
  };
  source.onerror = () => {
    els.engineText.textContent = "Live stream reconnecting";
  };
}

if (els.blockReportLink) {
  els.blockReportLink.addEventListener("click", (event) => {
    event.preventDefault();
    openOriginal(els.blockReportLink.href);
  });
}
els.composer.addEventListener("submit", startCrawl);
if (els.urlClear) {
  els.urlClear.addEventListener("click", () => {
    state.selectedSite = null;
    setDomainLocked(false);
    els.urlInput.value = "";
    els.urlInput.focus();
  });
}
els.setupPanel.addEventListener("submit", runCrawl);
els.setupClose.addEventListener("click", closeSetup);
els.modalBackdrop.addEventListener("click", () => {
  if (!els.helpPanel.classList.contains("hidden")) closeHelp();
  if (!els.setupPanel.classList.contains("hidden")) closeSetup();
  if (!els.siteEditor.classList.contains("hidden")) closeSiteEditor();
  if (!els.typeSettings.classList.contains("hidden")) {
    if (state.deletingType) return;
    if (state.confirmingTypeId) {
      state.confirmingTypeId = "";
      renderTypeList();
      return;
    }
    if (state.editingTypeId) {
      state.editingTypeId = "";
      renderTypeList();
      return;
    }
    closeTypeSettings();
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || !modalOpen()) return;
  if (!els.helpPanel.classList.contains("hidden")) closeHelp();
  if (!els.setupPanel.classList.contains("hidden")) closeSetup();
  if (!els.siteEditor.classList.contains("hidden")) {
    if (els.siteDeleteConfirm && !els.siteDeleteConfirm.classList.contains("hidden")) {
      hideDeleteConfirm(true);
      return;
    }
    closeSiteEditor();
  }
  if (!els.typeSettings.classList.contains("hidden")) {
    if (state.deletingType) return;
    if (state.confirmingTypeId) {
      state.confirmingTypeId = "";
      renderTypeList();
      return;
    }
    if (state.editingTypeId) {
      state.editingTypeId = "";
      renderTypeList();
      return;
    }
    closeTypeSettings();
  }
});
els.addSiteBtn.addEventListener("click", () => {
  if (modalOpen()) return;
  openSiteEditor(null);
});
if (els.addGroupBtn) {
  els.addGroupBtn.addEventListener("click", () => {
    if (modalOpen()) return;
    openGroupEditor(null);
  });
}
if (els.sourceList) {
  els.sourceList.addEventListener("dragover", (event) => {
    const header = event.target.closest(".group-header");
    if (!header || !state.draggingSiteId) return;
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
    clearGroupDropTargets();
    header.classList.add("drop-target");
  });
  els.sourceList.addEventListener("dragleave", (event) => {
    const header = event.target.closest(".group-header");
    if (!header) return;
    if (header.contains(event.relatedTarget)) return;
    header.classList.remove("drop-target");
  });
  els.sourceList.addEventListener("drop", (event) => {
    const header = event.target.closest(".group-header");
    if (!header) return;
    event.preventDefault();
    clearGroupDropTargets();
    const siteId = draggedSiteId(event);
    if (!siteId) return;
    assignSiteToGroup(siteId, header.dataset.group || "");
  });
}
if (els.statusFilters) {
  els.statusFilters.addEventListener("click", (event) => {
    if (modalOpen()) return;
    const button = event.target.closest(".status-filter");
    if (!button) return;
    const next = String(button.dataset.status || "all").trim().toLowerCase();
    state.statusFilter = STATUS_FILTERS.includes(next) ? next : "all";
    persistStatusFilter();
    renderStatusFilters();
    loadSources();
  });
}
if (els.renameGroupBtn) {
  els.renameGroupBtn.addEventListener("click", () => {
    const group = state.groups.find((item) => item.id === state.activeGroup);
    if (group) openGroupEditor(group);
  });
}
if (els.deleteGroupBtn) {
  els.deleteGroupBtn.addEventListener("click", () => {
    const group = state.groups.find((item) => item.id === state.activeGroup);
    if (!group || !els.groupDeleteConfirm) return;
    hideGroupEditor();
    state.confirmingGroupDelete = true;
    if (els.groupTools) els.groupTools.classList.add("hidden");
    els.groupDeleteNotice.textContent = `Delete ${group.name}? Sites move to Ungrouped.`;
    els.groupDeleteConfirm.classList.remove("hidden");
  });
}
if (els.groupEditor) els.groupEditor.addEventListener("submit", saveGroup);
if (els.groupCancelBtn) els.groupCancelBtn.addEventListener("click", hideGroupEditor);
if (els.groupDeleteCancel) els.groupDeleteCancel.addEventListener("click", hideGroupDeleteConfirm);
if (els.groupDeleteYes) els.groupDeleteYes.addEventListener("click", deleteActiveGroup);
els.settingsBtn.addEventListener("click", () => {
  if (modalOpen()) return;
  openTypeSettings();
});
if (els.updateBtn) els.updateBtn.addEventListener("click", applyUpdate);
if (els.helpClose) els.helpClose.addEventListener("click", closeHelp);
if (els.helpPanel) {
  els.helpPanel.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-ext-link]");
    if (!link) return;
    event.preventDefault();
    openOriginal(link.href);
  });
}
els.typeSettings.addEventListener("submit", addType);
els.typeSettingsClose.addEventListener("click", closeTypeSettings);
els.siteEditor.addEventListener("submit", saveSite);
els.siteEditorClose.addEventListener("click", closeSiteEditor);
if (els.saveSitePromptYes) {
  els.saveSitePromptYes.addEventListener("click", () => {
    hideSaveSitePrompt();
    openSiteEditor(draftSiteFromCrawl());
  });
}
if (els.saveSitePromptNo) {
  els.saveSitePromptNo.addEventListener("click", () => {
    const host = hostOf(state.lastCrawl?.url || state.startUrl);
    if (host && !state.declinedSaveHosts.includes(host)) state.declinedSaveHosts.push(host);
    hideSaveSitePrompt();
  });
}
els.siteDelete.addEventListener("click", () => {
  const site = state.sites.find((item) => item.id === state.editingSiteId);
  if (site) showDeleteConfirm(site);
});
els.siteDeleteCancel.addEventListener("click", () => hideDeleteConfirm(true));
els.siteDeleteYes.addEventListener("click", () => {
  const site = state.sites.find((item) => item.id === state.editingSiteId);
  if (site) deleteSite(site);
});
els.siteScope.addEventListener("change", () => {
  els.siteIntentField.classList.toggle("hidden", !needsQuery(els.siteScope.value));
});
if (els.siteTagSearch) {
  els.siteTagSearch.addEventListener("focus", renderTagSuggest);
  els.siteTagSearch.addEventListener("input", renderTagSuggest);
  els.siteTagSearch.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      const first = matchingTags(els.siteTagSearch.value)[0];
      if (first) addSiteTag(first.id);
      return;
    }
    if (event.key === "Escape") {
      hideTagSuggest();
      return;
    }
    if (event.key === "Backspace" && !els.siteTagSearch.value && state.editingKinds.length) {
      state.editingKinds = state.editingKinds.slice(0, -1);
      renderSiteTags();
      renderTagSuggest();
    }
  });
  els.siteTagSearch.addEventListener("blur", () => {
    window.setTimeout(hideTagSuggest, 120);
  });
}
if (els.categoryList) {
  els.categoryList.addEventListener("click", (event) => {
    if (modalOpen()) return;
    const button = event.target.closest(".category");
    if (!button) return;
    state.scopeOverride = true;
    applyCategory(button.dataset.scope, els.categoryQuery ? els.categoryQuery.value.trim() : "");
  });
}
if (els.categoryQuery) {
  els.categoryQuery.addEventListener("input", () => {
    state.intent = els.categoryQuery.value.trim();
    if (els.intentInput) els.intentInput.value = state.intent;
    localStorage.setItem("ultra-scope", JSON.stringify({ scope: state.scope, intent: state.intent }));
  });
}
function syncDisplayFrom(photoEl, colsEl) {
  state.displayPhoto = Boolean(photoEl.checked);
  const cols = Number(colsEl.value || 4);
  state.listingsPerRow = [3, 4, 5, 12].includes(cols) ? cols : 4;
  saveDisplaySettings();
  applyDisplaySettings();
  renderListings();
  persistSelectedSitePhoto();
}
els.displayPhoto.addEventListener("change", () => syncDisplayFrom(els.displayPhoto, els.listingsPerRow));
els.listingsPerRow.addEventListener("change", () => syncDisplayFrom(els.displayPhoto, els.listingsPerRow));
els.setupDisplayPhoto.addEventListener("change", () => syncDisplayFrom(els.setupDisplayPhoto, els.setupListingsPerRow));
els.setupListingsPerRow.addEventListener("change", () => syncDisplayFrom(els.setupDisplayPhoto, els.setupListingsPerRow));
if (els.settingsDisplayPhoto && els.settingsListingsPerRow) {
  els.settingsDisplayPhoto.addEventListener("change", () => syncDisplayFrom(els.settingsDisplayPhoto, els.settingsListingsPerRow));
  els.settingsListingsPerRow.addEventListener("change", () => syncDisplayFrom(els.settingsDisplayPhoto, els.settingsListingsPerRow));
}
if (els.settingsSkipCrawled) {
  els.settingsSkipCrawled.addEventListener("change", () => {
    state.skipCrawled = Boolean(els.settingsSkipCrawled.checked);
    saveDisplaySettings();
  });
}
if (els.settingsBypass) {
  els.settingsBypass.addEventListener("change", () => {
    state.bypassMode = Boolean(els.settingsBypass.checked);
    saveDisplaySettings();
  });
}
if (els.themeOptions) {
  els.themeOptions.addEventListener("click", (event) => {
    const button = event.target.closest(".theme-option");
    if (button) setTheme(button.dataset.theme);
  });
}
window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
  if (state.theme === "system") applyTheme();
});
els.stopBtn.addEventListener("click", async () => {
  if (state.stopRequested) return;
  state.stopRequested = true;
  els.stopBtn.disabled = true;
  els.stopBtn.textContent = "Stopping";
  setPhase("stopping", "Stopping");
  try {
    const response = await fetch("/api/stop", { method: "POST" });
    if (!response.ok) throw new Error("Could not stop the crawl");
  } catch (error) {
    resetStopButton();
    setPhase(state.running ? "crawl" : "idle", error.message);
    appendTerminal(error.message, "error");
  }
});
els.inspectClose.addEventListener("click", () => els.inspector.classList.add("hidden"));
els.urlInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") startCrawl(event);
});
els.exportDock.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-export]");
  if (button && !button.disabled) exportResults(button.dataset.export);
});
loadTheme();
loadDisplaySettings();
loadCategory();
state.statusFilter = savedStatusFilter();
renderStatusFilters();
renderStats();

refreshCatalog();
loadDashboard();
pingHealth();
checkUpdate();
setInterval(pingHealth, 5000);
setInterval(checkUpdate, 5 * 60 * 1000);
setInterval(loadDashboard, 4000);
setInterval(() => {
  if (state.running) loadSources();
}, 4000);
setInterval(updateRunClock, 1000);
if (els.terminalLog) {
  els.terminalLog.addEventListener("scroll", () => {
    state.terminalPinned = terminalNearBottom();
  });
  els.terminalLog.addEventListener(
    "wheel",
    (event) => {
      const log = els.terminalLog;
      const atTop = log.scrollTop <= 0;
      const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 1;
      if ((event.deltaY < 0 && atTop) || (event.deltaY > 0 && atBottom)) return;
      log.scrollTop += event.deltaY;
      event.preventDefault();
      event.stopPropagation();
      state.terminalPinned = terminalNearBottom();
    },
    { passive: false },
  );
}
// ---- Results library (SQLite index over all runs) ----
const resultsEls = {
  btn: document.getElementById("resultsBtn"),
  view: document.getElementById("resultsView"),
  close: document.getElementById("resultsClose"),
  search: document.getElementById("resultsSearch"),
  site: document.getElementById("resultsSite"),
  meta: document.getElementById("resultsMeta"),
  list: document.getElementById("resultsList"),
  workspace: document.getElementById("workspace"),
};
const resultsState = { open: false, sitesLoaded: false, timer: 0 };

async function loadResultsSites() {
  if (resultsState.sitesLoaded) return;
  try {
    const response = await fetch("/api/listings/sites");
    const payload = await response.json();
    for (const entry of payload.sites || []) {
      const option = document.createElement("option");
      option.value = entry.site;
      option.textContent = `${entry.site} (${entry.count})`;
      resultsEls.site.appendChild(option);
    }
    resultsState.sitesLoaded = true;
  } catch {
    // Index may still be building on first startup; retry next open.
  }
}

async function loadResults() {
  const params = new URLSearchParams({
    q: resultsEls.search.value.trim(),
    site: resultsEls.site.value,
    limit: "200",
  });
  resultsEls.list.innerHTML = '<li class="results-empty">Searching…</li>';
  try {
    const response = await fetch(`/api/listings?${params.toString()}`);
    const payload = await response.json();
    const items = payload.items || [];
    resultsEls.meta.textContent = `${payload.total} result${payload.total === 1 ? "" : "s"}`;
    resultsEls.list.innerHTML = "";
    if (!items.length) {
      const empty = document.createElement("li");
      empty.className = "results-empty";
      empty.textContent = "Nothing matches that search yet.";
      resultsEls.list.appendChild(empty);
      return;
    }
    for (const item of items) {
      const row = document.createElement("li");
      row.className = "result-item";
      const main = document.createElement("a");
      main.className = "result-main";
      main.href = item.url || "#";
      if (item.url) {
        main.target = "_blank";
        main.rel = "noreferrer";
      }
      const title = document.createElement("strong");
      title.textContent = item.title || item.listing_id || "Untitled";
      main.appendChild(title);
      const site = document.createElement("span");
      site.className = "result-site";
      site.textContent = item.site;
      main.appendChild(site);
      row.appendChild(main);
      const detail = document.createElement("p");
      detail.className = "result-detail";
      const bits = [
        item.price,
        item.location,
        item.status,
        item.kind,
        item.date,
      ].filter(Boolean);
      detail.textContent = bits.join(" · ") || displayUrl(item.url || "") || "";
      if (detail.textContent) row.appendChild(detail);
      if (item.url) {
        const urlLine = document.createElement("div");
        urlLine.className = "result-url";
        urlLine.textContent = displayUrl(item.url, 110);
        row.appendChild(urlLine);
      }
      resultsEls.list.appendChild(row);
    }
  } catch {
    resultsEls.list.innerHTML = '<li class="results-empty">Could not load results.</li>';
  }
}

function openResults() {
  resultsState.open = true;
  if (errorsState.open) closeErrors();
  if (resultsEls.workspace) resultsEls.workspace.classList.add("hidden");
  resultsEls.view.classList.remove("hidden");
  resultsEls.btn.classList.add("active");
  loadResultsSites().then(loadResults);
  resultsEls.search.focus();
}

function closeResults() {
  resultsState.open = false;
  resultsEls.view.classList.add("hidden");
  resultsEls.btn.classList.remove("active");
  if (resultsEls.workspace) resultsEls.workspace.classList.remove("hidden");
}

if (resultsEls.btn) resultsEls.btn.addEventListener("click", () => (resultsState.open ? closeResults() : openResults()));
if (resultsEls.close) resultsEls.close.addEventListener("click", closeResults);
if (resultsEls.search)
  resultsEls.search.addEventListener("input", () => {
    window.clearTimeout(resultsState.timer);
    resultsState.timer = window.setTimeout(loadResults, 220);
  });
if (resultsEls.site) resultsEls.site.addEventListener("change", loadResults);

// ---- Errors view (open errors from the latest scan of every site) ----
const errorsEls = {
  stat: document.getElementById("errorsStat"),
  view: document.getElementById("errorsView"),
  close: document.getElementById("errorsClose"),
  clearAll: document.getElementById("errorsClearAll"),
  meta: document.getElementById("errorsMeta"),
  list: document.getElementById("errorsList"),
  workspace: document.getElementById("workspace"),
};
const errorsState = { open: false };

function formatErrorStamp(stamp) {
  const raw = String(stamp || "").trim();
  if (!raw) return "";
  const match = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})/.exec(raw);
  const date = match
    ? new Date(Date.UTC(+match[1], +match[2] - 1, +match[3], +match[4], +match[5]))
    : new Date(raw);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

async function loadErrors() {
  errorsEls.list.innerHTML = '<li class="results-empty">Loading errors…</li>';
  try {
    const response = await fetch("/api/errors");
    const payload = await response.json();
    const entries = payload.entries || [];
    const siteCount = new Set(entries.map((entry) => entry.site_id)).size;
    errorsEls.meta.textContent = entries.length
      ? `${payload.total} error${payload.total === 1 ? "" : "s"} across ${siteCount} site${siteCount === 1 ? "" : "s"}`
      : "No open errors.";
    errorsEls.list.innerHTML = "";
    if (!entries.length) {
      const empty = document.createElement("li");
      empty.className = "results-empty";
      empty.textContent = "Every site is quiet. Errors from the next scan will show up here.";
      errorsEls.list.appendChild(empty);
      return;
    }
    const groups = new Map();
    for (const entry of entries) {
      if (!groups.has(entry.site_id)) groups.set(entry.site_id, []);
      groups.get(entry.site_id).push(entry);
    }
    for (const rows of groups.values()) {
      const first = rows[0];
      const siteId = first.site_id;
      const item = document.createElement("li");
      item.className = "error-item";
      const body = document.createElement("div");
      body.className = "error-body";
      const head = document.createElement("div");
      head.className = "error-head";
      const name = document.createElement("strong");
      name.textContent = first.site;
      head.appendChild(name);
      if (first.group) {
        const group = document.createElement("span");
        group.className = "error-group";
        group.textContent = first.group;
        head.appendChild(group);
      }
      const when = formatErrorStamp(first.at);
      if (when) {
        const whenEl = document.createElement("span");
        whenEl.className = "error-when";
        whenEl.textContent = when;
        head.appendChild(whenEl);
      }
      body.appendChild(head);
      const msgs = document.createElement("ul");
      msgs.className = "error-msgs";
      const seen = new Set();
      for (const row of rows) {
        if (seen.has(row.message)) continue;
        seen.add(row.message);
        const li = document.createElement("li");
        li.textContent = row.message;
        msgs.appendChild(li);
      }
      body.appendChild(msgs);
      item.appendChild(body);
      const clear = document.createElement("button");
      clear.type = "button";
      clear.className = "error-clear";
      clear.textContent = "Clear";
      clear.addEventListener("click", () => clearErrors(siteId));
      item.appendChild(clear);
      errorsEls.list.appendChild(item);
    }
  } catch {
    errorsEls.list.innerHTML = '<li class="results-empty">Could not load errors.</li>';
  }
}

async function clearErrors(siteId) {
  const body = JSON.stringify(siteId ? { site_id: siteId } : {});
  try {
    await fetch("/api/errors/clear", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
    });
  } catch {
    return;
  }
  await Promise.all([loadErrors(), loadDashboard()]);
}

function openErrors() {
  errorsState.open = true;
  if (resultsState.open) closeResults();
  if (errorsEls.workspace) errorsEls.workspace.classList.add("hidden");
  errorsEls.view.classList.remove("hidden");
  loadErrors();
}

function closeErrors() {
  errorsState.open = false;
  errorsEls.view.classList.add("hidden");
  if (errorsEls.workspace) errorsEls.workspace.classList.remove("hidden");
}

if (errorsEls.stat)
  errorsEls.stat.addEventListener("click", () => (errorsState.open ? closeErrors() : openErrors()));
if (errorsEls.close) errorsEls.close.addEventListener("click", closeErrors);
if (errorsEls.clearAll) errorsEls.clearAll.addEventListener("click", () => clearErrors(""));

connectEvents();
els.urlInput.focus();

// ---- License gate (free license from demelos.com, like mobileSpace) ----
const licenseEls = {
  gate: document.getElementById("licenseGate"),
  form: document.getElementById("licenseForm"),
  title: document.getElementById("licenseTitle"),
  sub: document.getElementById("licenseSub"),
  keyInput: document.getElementById("licenseKeyInput"),
  emailInput: document.getElementById("licenseEmailInput"),
  codeInput: document.getElementById("licenseCodeInput"),
  submit: document.getElementById("licenseSubmit"),
  error: document.getElementById("licenseError"),
  links: document.getElementById("licenseLinks"),
  pageLink: document.getElementById("licensePageLink"),
};
const licenseUi = { step: "key", email: "", busy: false };

function licenseCopy(step) {
  if (step === "email")
    return [
      "Get your free license",
      "Enter your email and we'll send a 6-digit code. Once it's verified, we email your license key.",
    ];
  if (step === "code")
    return [
      "Check your email",
      `We sent a 6-digit code to ${licenseUi.email}. It expires in 30 minutes.`,
    ];
  return [
    "Enter your license key",
    "Ultra - Web Crawler needs its free license to open. Your key is in the email we sent after you verified your address.",
  ];
}

function licenseLink(label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "license-link";
  button.textContent = label;
  button.addEventListener("click", onClick);
  return button;
}

function licenseStep(step, message) {
  licenseUi.step = step;
  const [title, sub] = licenseCopy(step);
  licenseEls.title.textContent = title;
  licenseEls.sub.textContent = sub;
  licenseEls.keyInput.classList.toggle("hidden", step !== "key");
  licenseEls.emailInput.classList.toggle("hidden", step !== "email");
  licenseEls.codeInput.classList.toggle("hidden", step !== "code");
  licenseEls.error.classList.add("hidden");
  if (message) {
    licenseEls.error.textContent = message;
    licenseEls.error.classList.remove("hidden");
  }
  licenseEls.links.replaceChildren();
  if (step === "key") {
    licenseEls.links.append(licenseLink("No key yet? Get one free with your email", () => licenseStep("email")));
  } else if (step === "email") {
    licenseEls.links.append(licenseLink("I have a license key", () => licenseStep("key")));
  } else {
    licenseEls.links.append(licenseLink("Send a new code", () => sendLicenseCode()));
    licenseEls.links.append(licenseLink("Use a different email", () => licenseStep("email")));
  }
  licenseEls.submit.textContent = step === "email" ? "Email me a code" : "Activate";
  const active = step === "key" ? licenseEls.keyInput : step === "email" ? licenseEls.emailInput : licenseEls.codeInput;
  active.focus();
}

function licenseShow(message) {
  licenseEls.gate.classList.remove("hidden");
  licenseStep(licenseUi.step, message);
}

async function licensePost(pathName, body) {
  const response = await fetch(`/api/license/${pathName}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(errorDetail(payload, "demelos.com had a problem. Try again."));
  return payload;
}

async function sendLicenseCode() {
  licenseUi.busy = true;
  licenseEls.submit.disabled = true;
  licenseEls.error.classList.add("hidden");
  try {
    await licensePost("start", { email: licenseEls.emailInput.value.trim() });
    licenseUi.email = licenseEls.emailInput.value.trim();
    licenseEls.codeInput.value = "";
    licenseStep("code");
  } catch (error) {
    licenseEls.error.textContent = error.message;
    licenseEls.error.classList.remove("hidden");
  } finally {
    licenseUi.busy = false;
    licenseEls.submit.disabled = false;
  }
}

async function submitLicense(event) {
  event.preventDefault();
  if (licenseUi.busy) return;
  licenseUi.busy = true;
  licenseEls.submit.disabled = true;
  licenseEls.error.classList.add("hidden");
  try {
    if (licenseUi.step === "email") {
      await sendLicenseCode();
      return;
    }
    let status;
    if (licenseUi.step === "code") {
      status = await licensePost("finish", { email: licenseUi.email, code: licenseEls.codeInput.value.trim() });
    } else {
      status = await licensePost("activate", { key: licenseEls.keyInput.value.trim() });
    }
    if (status.state === "licensed") {
      licenseEls.gate.classList.add("hidden");
      return;
    }
    licenseStep(licenseUi.step, status.message || "");
  } catch (error) {
    licenseEls.error.textContent = error.message;
    licenseEls.error.classList.remove("hidden");
  } finally {
    licenseUi.busy = false;
    licenseEls.submit.disabled = false;
  }
}

async function bootLicense() {
  let status;
  try {
    status = await fetch("/api/license").then((response) => response.json());
  } catch {
    // Server still booting; try again shortly.
    setTimeout(bootLicense, 1500);
    return;
  }
  if (status.state === "licensed") {
    licenseEls.gate.classList.add("hidden");
    scheduleLicenseHeartbeat();
    return;
  }
  licenseShow(status.message || "");
}

// The app re-validates the license weekly on the server side. This hourly
// heartbeat picks up an invalid result mid-session and shows the gate again.
let licenseHeartbeat = false;
function scheduleLicenseHeartbeat() {
  if (licenseHeartbeat) return;
  licenseHeartbeat = true;
  setTimeout(checkLicenseHeartbeat, 3600 * 1000);
}

async function checkLicenseHeartbeat() {
  try {
    const status = await fetch("/api/license").then((response) => response.json());
    if (status.state !== "licensed") {
      licenseHeartbeat = false;
      licenseShow(status.message || "");
      return;
    }
  } catch {
    // Offline heartbeat; the next pass tries again.
  }
  setTimeout(checkLicenseHeartbeat, 3600 * 1000);
}

licenseEls.form.addEventListener("submit", submitLicense);
licenseEls.pageLink.addEventListener("click", () => window.open("https://www.demelos.com/tools/ultracrawler/", "_blank", "noopener"));
bootLicense();
