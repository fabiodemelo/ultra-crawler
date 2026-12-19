const state = {
  running: false,
  phase: "idle",
  pages: new Map(),
  listings: new Map(),
  discovered: [],
  errors: [],
  sites: [],
  editingSiteId: "",
  selectedSite: null,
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
  addSiteBtn: document.getElementById("addSiteBtn"),
  siteEditor: document.getElementById("siteEditor"),
  siteEditorKicker: document.getElementById("siteEditorKicker"),
  siteEditorTitle: document.getElementById("siteEditorTitle"),
  siteEditorClose: document.getElementById("siteEditorClose"),
  siteName: document.getElementById("siteName"),
  siteKind: document.getElementById("siteKind"),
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
  siteDelete: document.getElementById("siteDelete"),
  siteSave: document.getElementById("siteSave"),
  dashSites: document.getElementById("dashSites"),
  dashPages: document.getElementById("dashPages"),
  dashInfo: document.getElementById("dashInfo"),
  statPages: document.getElementById("statPages"),
  statListings: document.getElementById("statListings"),
  statMapped: document.getElementById("statMapped"),
  statErrors: document.getElementById("statErrors"),
  emptyState: document.getElementById("emptyState"),
  liveView: document.getElementById("liveView"),
  eventLog: document.getElementById("eventLog"),
  streamTitle: document.getElementById("streamTitle"),
  liveDot: document.getElementById("liveDot"),
  mosaic: document.getElementById("mosaic"),
  mosaicMeta: document.getElementById("mosaicMeta"),
  listings: document.getElementById("listings"),
  listingMeta: document.getElementById("listingMeta"),
  inspector: document.getElementById("inspector"),
  inspectTitle: document.getElementById("inspectTitle"),
  inspectUrl: document.getElementById("inspectUrl"),
  inspectBody: document.getElementById("inspectBody"),
  inspectClose: document.getElementById("inspectClose"),
  composer: document.getElementById("composer"),
  urlInput: document.getElementById("urlInput"),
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
};

function pathOf(url) {
  try {
    const parsed = new URL(url);
    return parsed.pathname + parsed.search || "/";
  } catch {
    return url;
  }
}

function hostOf(url) {
  try {
    return new URL(url).host.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function setPhase(phase, message) {
  state.phase = phase;
  const labels = {
    idle: "Ready",
    start: "Starting",
    scrape: "Scraping",
    map: "Mapping site",
    crawl: "Crawling pages",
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
    error: "Engine fault",
    done: "Sweep complete",
    stopped: "Engine stopped",
  };
  els.phaseLabel.textContent = message || labels[phase] || phase;
  els.hudPhase.textContent = hudTitles[phase] || labels[phase] || phase;
  els.hudKicker.textContent = ["start", "scrape", "map", "crawl"].includes(phase)
    ? "Engine running"
    : phase === "error"
      ? "Engine fault"
      : phase === "done"
        ? "Engine idle"
        : "Engine idle";
  const live = ["start", "scrape", "map", "crawl"].includes(phase);
  els.liveDot.classList.toggle("on", live);
  els.goBtn.classList.toggle("hidden", live);
  els.stopBtn.classList.toggle("hidden", !live);
  document.body.classList.toggle("running", live);
  state.running = live;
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
  const item = document.createElement("li");
  const kind = event.type;
  if (kind === "error") item.classList.add("error");
  if (event.level === "warn") item.classList.add("warn");
  const kicker = document.createElement("span");
  kicker.className = "kicker";
  kicker.textContent = event.stage || event.phase || kind;
  const body = document.createElement("div");
  if (kind === "listing") {
    body.innerHTML = `<strong>${escapeHtml(event.listing.title || event.listing.id)}</strong><br>${escapeHtml(pathOf(event.listing.url))}`;
  } else if (kind === "page") {
    body.innerHTML = `<strong>${escapeHtml(event.page.title || hostOf(event.page.url))}</strong><br>${escapeHtml(pathOf(event.page.url))}`;
  } else if (kind === "discovered") {
    body.textContent = pathOf(event.url);
  } else {
    body.textContent = event.message || event.level || kind;
  }
  item.append(kicker, body);
  els.eventLog.append(item);
  els.eventLog.scrollTop = els.eventLog.scrollHeight;
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function errorDetail(payload) {
  const detail = payload && payload.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
  }
  return "Could not start crawl";
}

function renderStats() {
  els.statPages.textContent = String(state.pages.size);
  els.statListings.textContent = String(state.listings.size);
  els.statMapped.textContent = String(state.discovered.length);
  els.statErrors.textContent = String(state.errors.length);
  els.mosaicMeta.textContent = `${state.pages.size} scraped · ${state.discovered.length} mapped`;
  els.listingMeta.textContent = state.listings.size
    ? `${state.listings.size} items`
    : "None yet";
  const canExport = state.listings.size > 0 || state.pages.size > 0;
  for (const button of els.exportDock.querySelectorAll("button")) {
    button.disabled = !canExport;
  }
}

function selectedScope() {
  const checked = els.setupPanel.querySelector('input[name="scope"]:checked');
  return checked ? checked.value : "listings";
}

function syncIntentField() {
  els.intentField.classList.toggle("hidden", selectedScope() !== "other");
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

function sitePayload() {
  return {
    name: els.siteName.value.trim(),
    kind: els.siteKind.value,
    url: els.siteUrl.value.trim(),
    crawl_url: els.siteCrawlUrl.value.trim(),
    listing_patterns: linesOf(els.sitePatterns.value),
    include_paths: linesOf(els.siteInclude.value),
    exclude_paths: linesOf(els.siteExclude.value),
    scope: els.siteScope.value,
    intent: els.siteIntent.value.trim(),
    pause_seconds: Number(els.sitePause.value || 1),
    frequency: els.siteFrequency.value,
    crawl_limit: Number(els.siteLimit.value || 8),
  };
}

function fillSiteEditor(site) {
  els.siteName.value = site?.name || "";
  els.siteKind.value = site?.kind || "custom";
  els.siteUrl.value = site?.url || "";
  els.siteCrawlUrl.value = site?.crawl_url && site.crawl_url !== site.url ? site.crawl_url : "";
  els.sitePatterns.value = (site?.listing_patterns || []).join("\n");
  els.siteInclude.value = (site?.include_paths || []).join("\n");
  els.siteExclude.value = (site?.exclude_paths || []).join("\n");
  els.siteScope.value = site?.scope || "listings";
  els.siteLimit.value = String(site?.crawl_limit || 8);
  els.sitePause.value = String(site?.pause_seconds ?? 1);
  els.siteFrequency.value = site?.frequency || "once";
  els.siteIntent.value = site?.intent || "";
  els.siteIntentField.classList.toggle("hidden", els.siteScope.value !== "other");
  els.siteError.classList.add("hidden");
  els.siteError.textContent = "";
}

function openSiteEditor(site) {
  closeSetup();
  state.editingSiteId = site?.id || "";
  els.siteEditorKicker.textContent = site ? "Edit site" : "New site";
  els.siteEditorTitle.textContent = site ? site.name : "Add a public site";
  els.siteDelete.classList.toggle("hidden", !site);
  fillSiteEditor(site);
  els.siteEditor.classList.remove("hidden");
  els.siteName.focus();
}

function closeSiteEditor() {
  els.siteEditor.classList.add("hidden");
  state.editingSiteId = "";
}

function openSetup() {
  const url = els.urlInput.value.trim();
  if (!url) {
    els.urlInput.focus();
    return;
  }
  closeSiteEditor();
  const site = state.selectedSite;
  const saved = loadSetup(url) || {};
  els.setupHost.textContent = site?.name || hostOf(url);
  const scope = saved.scope || site?.scope || "listings";
  for (const input of els.setupPanel.querySelectorAll('input[name="scope"]')) {
    input.checked = input.value === scope;
  }
  els.intentInput.value = saved.intent || site?.intent || "";
  els.pauseInput.value = String(saved.pause_seconds ?? site?.pause_seconds ?? 1);
  els.frequencyInput.value = saved.frequency || site?.frequency || "once";
  els.setupLimitInput.value = String(saved.crawl_limit || site?.crawl_limit || els.limitInput.value || 8);
  els.limitInput.value = els.setupLimitInput.value;
  syncIntentField();
  els.setupPanel.classList.remove("hidden");
  els.setupStart.focus();
}

function closeSetup() {
  els.setupPanel.classList.add("hidden");
}

function crawlPayload() {
  const url = els.urlInput.value.trim();
  const payload = {
    url,
    crawl_limit: Number(els.setupLimitInput.value || els.limitInput.value || 8),
    map_limit: 40,
    scope: selectedScope(),
    intent: els.intentInput.value.trim(),
    pause_seconds: Number(els.pauseInput.value || 0),
    frequency: els.frequencyInput.value || "once",
  };
  saveSetup(url, payload);
  els.limitInput.value = String(payload.crawl_limit);
  return payload;
}

function renderMosaic() {
  els.mosaic.replaceChildren();
  const seen = new Set();
  for (const page of state.pages.values()) {
    seen.add(page.url);
    els.mosaic.append(pageCard(page, false));
  }
  let ghosts = 0;
  for (const url of state.discovered) {
    if (seen.has(url)) continue;
    if (ghosts >= 36) break;
    els.mosaic.append(pageCard({ url, title: pathOf(url), status_code: "mapped" }, true));
    ghosts += 1;
  }
}

function pageCard(page, ghost) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = ghost ? "card ghost" : "card";
  if (page.status_code && Number(page.status_code) >= 400) button.classList.add("error");
  button.innerHTML = `
    <span class="status">${escapeHtml(page.status_code ?? "")}</span>
    <h3>${escapeHtml(page.title || hostOf(page.url))}</h3>
    <p>${escapeHtml(pathOf(page.url))}</p>
  `;
  button.addEventListener("click", () => {
    if (ghost) {
      window.open(page.url, "_blank", "noopener");
      return;
    }
    openPage(page.url);
  });
  return button;
}

function renderListings() {
  els.listings.replaceChildren();
  for (const listing of state.listings.values()) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "listing";
    button.innerHTML = `
      <h3>${escapeHtml(listing.title || listing.id)}</h3>
      <p>${escapeHtml(pathOf(listing.url))}</p>
    `;
    button.addEventListener("click", () => window.open(listing.url, "_blank", "noopener"));
    els.listings.append(button);
  }
}

async function openPage(url) {
  els.inspectTitle.textContent = "Loading";
  els.inspectUrl.href = url;
  els.inspectUrl.textContent = url;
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

function resetRun() {
  state.pages.clear();
  state.listings.clear();
  state.discovered = [];
  state.errors = [];
  els.eventLog.replaceChildren();
  if (window.UltraRadar) window.UltraRadar.reset();
  renderMosaic();
  renderListings();
  renderStats();
  showLive();
}

function applyEvent(event) {
  if (event.type === "hello" && event.state) {
    hydrate(event.state);
    return;
  }
  if (event.type === "status") {
    if (event.phase === "start") resetRun();
    setPhase(event.phase, event.message);
    els.streamTitle.textContent = event.message || "Agent";
  }
  if (event.type === "page") {
    state.pages.set(event.page.url, event.page);
    if (window.UltraRadar) window.UltraRadar.addBlip("page", event.page.url);
    renderMosaic();
  }
  if (event.type === "listing") {
    state.listings.set(event.listing.url, event.listing);
    if (window.UltraRadar) window.UltraRadar.addBlip("listing", event.listing.url);
    renderListings();
    renderStats();
    return;
  }
  if (event.type === "discovered") {
    if (!state.discovered.includes(event.url)) state.discovered.push(event.url);
    if (window.UltraRadar) window.UltraRadar.addBlip("map", event.url);
    renderMosaic();
    renderStats();
    return;
  }
  if (event.type === "error") {
    state.errors.push(event);
    if (window.UltraRadar) window.UltraRadar.addBlip("error", event.message);
    setPhase("error", event.message);
  }
  if (event.type === "done") {
    if (event.stopped) {
      setPhase("stopped", "Stopped");
    } else if (state.errors.length) {
      setPhase("error", state.errors[state.errors.length - 1].message || "Crawl finished with errors");
    } else {
      setPhase("done", "Crawl complete");
    }
    loadDashboard();
  }
  if (event.type !== "hello") appendLog(event);
  renderStats();
}

function hydrate(snapshot) {
  resetRun();
  if (!snapshot.url && !snapshot.pages?.length) {
    els.emptyState.classList.remove("hidden");
    els.liveView.classList.add("hidden");
    setPhase(snapshot.phase || "idle");
    return;
  }
  showLive();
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
  state.errors = snapshot.errors || [];
  for (const event of snapshot.events || []) {
    if (event.type !== "hello") appendLog(event);
  }
  els.hudHost.textContent = snapshot.url ? hostOf(snapshot.url) : "Press Crawl to start the sweep";
  setPhase(snapshot.phase, snapshot.url);
  renderMosaic();
  renderListings();
  renderStats();
}

async function loadSources() {
  const response = await fetch("/api/sources");
  const payload = await response.json();
  state.sites = payload.sources || [];
  els.sourceList.replaceChildren();
  for (const source of state.sites) {
    const row = document.createElement("div");
    row.className = "source-row";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "source";
    button.innerHTML = `<strong>${escapeHtml(source.name)}</strong><small>${escapeHtml(source.kind)} · ${escapeHtml(hostOf(source.crawl_url || source.url))}</small>`;
    button.addEventListener("click", () => {
      for (const node of els.sourceList.querySelectorAll(".source")) node.classList.remove("active");
      button.classList.add("active");
      state.selectedSite = source;
      els.urlInput.value = source.crawl_url || source.url;
      openSetup();
    });
    const actions = document.createElement("div");
    actions.className = "source-actions";
    const edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => openSiteEditor(source));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Del";
    remove.addEventListener("click", () => deleteSite(source));
    actions.append(edit, remove);
    row.append(button, actions);
    els.sourceList.append(row);
  }
}

async function saveSite(event) {
  event.preventDefault();
  const payload = sitePayload();
  const editing = state.editingSiteId;
  try {
    const response = await fetch(editing ? `/api/sources/${editing}` : "/api/sources", {
      method: editing ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(errorDetail(body) || "Could not save site");
    closeSiteEditor();
    await loadSources();
  } catch (error) {
    els.siteError.textContent = error.message;
    els.siteError.classList.remove("hidden");
  }
}

async function deleteSite(site) {
  if (!site?.id) return;
  if (!window.confirm(`Delete ${site.name}?`)) return;
  try {
    const response = await fetch(`/api/sources/${site.id}`, { method: "DELETE" });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorDetail(body) || "Could not delete site");
    if (state.selectedSite?.id === site.id) state.selectedSite = null;
    closeSiteEditor();
    await loadSources();
  } catch (error) {
    appendLog({ type: "error", stage: "sites", message: error.message });
  }
}

async function loadDashboard() {
  try {
    const response = await fetch("/api/dashboard");
    const payload = await response.json();
    els.dashSites.textContent = String(payload.sites || 0);
    els.dashPages.textContent = String(payload.pages || 0);
    els.dashInfo.textContent = String(payload.info || 0);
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
  } catch {
    els.enginePill.dataset.ok = "false";
    els.engineText.textContent = "Engine offline";
  }
}

function startCrawl(event) {
  event.preventDefault();
  const typed = els.urlInput.value.trim();
  const selected = state.selectedSite;
  if (!selected || (typed && typed !== (selected.crawl_url || selected.url) && typed !== selected.url)) {
    state.selectedSite = null;
  }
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
  resetRun();
  els.hudHost.textContent = hostOf(payload.url);
  setPhase("start", `Starting ${hostOf(payload.url)}`);
  try {
    const response = await fetch("/api/crawl", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(errorDetail(body));
    els.streamTitle.textContent = body.source?.name || hostOf(payload.url);
  } catch (error) {
    setPhase("error", error.message);
    appendLog({ type: "error", stage: "desktop", message: error.message });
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
    link.download = `ultra-listings.${fmt}`;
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

els.composer.addEventListener("submit", startCrawl);
els.setupPanel.addEventListener("submit", runCrawl);
els.setupClose.addEventListener("click", closeSetup);
els.addSiteBtn.addEventListener("click", () => openSiteEditor(null));
els.siteEditor.addEventListener("submit", saveSite);
els.siteEditorClose.addEventListener("click", closeSiteEditor);
els.siteDelete.addEventListener("click", () => {
  const site = state.sites.find((item) => item.id === state.editingSiteId);
  if (site) deleteSite(site);
});
els.siteScope.addEventListener("change", () => {
  els.siteIntentField.classList.toggle("hidden", els.siteScope.value !== "other");
});
els.setupPanel.addEventListener("change", (event) => {
  if (event.target && event.target.name === "scope") syncIntentField();
});
els.stopBtn.addEventListener("click", () => fetch("/api/stop", { method: "POST" }));
els.inspectClose.addEventListener("click", () => els.inspector.classList.add("hidden"));
els.urlInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") startCrawl(event);
});
els.exportDock.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-export]");
  if (button && !button.disabled) exportResults(button.dataset.export);
});
renderStats();

loadSources();
loadDashboard();
pingHealth();
setInterval(pingHealth, 5000);
setInterval(loadDashboard, 4000);
connectEvents();
els.urlInput.focus();
