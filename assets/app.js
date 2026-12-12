"use strict";

const state = {
  jobs: [],
  archivedJobs: [],
  profile: null,
  meta: null,
  saved: new Set(JSON.parse(localStorage.getItem("job-radar-saved") || "[]")),
  savedOnly: false,
  showArchived: false,
  expandedCompanies: new Set(),
  selectedMapJob: null,
  leafletMap: null,
  leafletMarkerLayer: null,
  leafletMarkersByJob: new Map(),
};

const $ = (selector) => document.querySelector(selector);
const elements = {
  dataStatus: $("#data-status"),
  profileHeadline: $("#profile-headline"),
  profileLocation: $("#profile-location"),
  profileTags: $("#profile-tags"),
  strongMatchCount: $("#strong-match-count"),
  salaryReferenceCopy: $("#salary-reference-copy"),
  companyCount: $("#company-count"),
  jobCountLabel: $("#job-count-label"),
  savedCount: $("#saved-count"),
  showSaved: $("#show-saved"),
  chart: $("#opportunity-chart"),
  jobsTitle: $("#jobs-title"),
  resultsLabel: $("#results-label"),
  showCurrent: $("#show-current"),
  showArchived: $("#show-archived"),
  archiveCount: $("#archive-count"),
  searchInput: $("#search-input"),
  companyFilter: $("#company-filter"),
  matchFilter: $("#match-filter"),
  levelFilter: $("#level-filter"),
  salaryFilter: $("#salary-filter"),
  resetFilters: $("#reset-filters"),
  jobList: $("#job-list"),
  hamburgMap: $("#hamburg-map"),
  mapRoleDetail: $("#map-role-detail"),
  dialog: $("#job-dialog"),
  dialogContent: $("#dialog-content"),
};

function allJobs() {
  return [...state.jobs, ...state.archivedJobs];
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;",
  })[character]);
}

function safeUrl(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) ? url.href : "#";
  } catch { return "#"; }
}

function money(value, compact = false) {
  if (!Number.isFinite(Number(value))) return "—";
  if (compact) return `€${Math.round(Number(value) / 1000)}k`;
  return new Intl.NumberFormat("en-DE", { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(value);
}

function initials(company) {
  return company.split(/\s+/).map((part) => part[0]).join("").replace(/[^A-Za-z]/g, "").slice(0, 2).toUpperCase();
}

const levels = {
  student: ["Working student", "early"],
  intern: ["Internship", "early"],
  junior: ["Junior", "junior"],
  mid: ["Mid-level", "mid"],
  experienced: ["Level unspecified", "mid"],
  senior: ["Senior", "senior"],
  staff: ["Staff / principal", "senior"],
  lead: ["Lead / director", "leadership"],
  manager: ["Manager", "leadership"],
};

function jobLevel(job) {
  return levels[job.level] || levels.experienced;
}

function sourceIsAdvertised(job) {
  return String(job.salary_source).toLowerCase().includes("employer");
}

function roleSnapshot(job) {
  let description = String(job.description || "Open the career page for the full role description.");
  const repeatedPrefix = `${job.title} ${job.title}`.toLowerCase();
  while (description.toLowerCase().startsWith(repeatedPrefix)) {
    description = description.slice(job.title.length).trimStart();
  }
  return description;
}

function updateProfile() {
  const profile = state.profile;
  elements.profileHeadline.textContent = profile.headline;
  elements.profileLocation.textContent = `${profile.location} · ${profile.search_radius_km} km · ${profile.work_modes.join(" / ")}`;
  const highlights = profile.skills.slice().sort((a, b) => b.weight - a.weight).slice(0, 5);
  elements.profileTags.innerHTML = highlights.map((skill) => `<span class="tag">${escapeHtml(skill.name)}</span>`).join("");
}

function updateOverview() {
  const strong = state.jobs.filter((job) => job.match_score >= 75);
  const companies = new Set(state.jobs.map((job) => job.company));
  elements.strongMatchCount.textContent = strong.length;
  elements.companyCount.textContent = companies.size;
  elements.jobCountLabel.textContent = `${state.jobs.length} opportunities tracked`;
  elements.savedCount.textContent = state.saved.size;
  elements.archiveCount.textContent = state.archivedJobs.length;
  const reference = Number(state.meta.market_salary_reference_eur);
  const publishedCount = Number(state.meta.comparable_published_salary_count || 0);
  elements.salaryReferenceCopy.textContent = reference
    ? state.meta.published_salary_uplift_applied
      ? `Comparable published Data Scientist ranges (${publishedCount}) give a median midpoint of ${money(reference)}.`
      : `The Hamburg Data Scientist benchmark is ${money(reference)} in annual gross pay, based on Entgeltatlas.`
    : "";
  const generated = new Date(state.meta.generated_at);
  const dateText = Number.isNaN(generated.valueOf())
    ? "Date unavailable"
    : generated.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  elements.dataStatus.textContent = `Snapshot ${dateText}`;
}

function populateCompanies() {
  const companies = [...new Set(allJobs().map((job) => job.company))].sort();
  elements.companyFilter.insertAdjacentHTML("beforeend", companies.map((company) => `<option value="${escapeHtml(company)}">${escapeHtml(company)}</option>`).join(""));
}

function filteredJobs() {
  const query = elements.searchInput.value.trim().toLowerCase();
  const company = elements.companyFilter.value;
  const minMatch = Number(elements.matchFilter.value);
  const level = elements.levelFilter.value;
  const minSalary = Number(elements.salaryFilter.value) * 1000;
  const source = state.showArchived ? state.archivedJobs : state.jobs;
  return source.filter((job) => {
    const searchable = [job.title, job.company, job.location, ...(job.matched_skills || [])].join(" ").toLowerCase();
    return (!query || searchable.includes(query))
      && (!company || job.company === company)
      && (!level || jobLevel(job)[1] === level)
      && job.match_score >= minMatch
      && job.salary_mid >= minSalary
      && (!state.savedOnly || state.saved.has(job.id));
  });
}

function renderChart(jobs) {
  const points = jobs.slice(0, 14);
  if (!points.length) {
    elements.chart.textContent = "No matching roles to compare.";
    return;
  }
  const width = Math.max(240, elements.chart.clientWidth);
  const height = width < 500 ? 210 : 260;
  const padding = { left: 47, right: 22, top: 18, bottom: 37 };
  const xMin = Math.min(40, Math.floor(Math.min(...points.map((job) => job.match_score)) / 10) * 10);
  const xMax = 100;
  const salaryValues = points.map((job) => job.salary_mid);
  const yMin = Math.min(50000, ...salaryValues);
  const yMax = Math.max(95000, ...salaryValues);
  const x = (value) => padding.left + ((value - xMin) / (xMax - xMin)) * (width - padding.left - padding.right);
  const y = (value) => height - padding.bottom - ((value - yMin) / (yMax - yMin)) * (height - padding.top - padding.bottom);
  const xStep = width < 400 ? 20 : 10;
  const xTicks = [];
  for (let value = Math.ceil(xMin / xStep) * xStep; value <= xMax; value += xStep) xTicks.push(value);
  const yTicks = [];
  const step = yMax - yMin > 70000 ? 20000 : 10000;
  for (let value = Math.ceil(yMin / step) * step; value <= yMax; value += step) yTicks.push(value);
  const grids = [
    ...xTicks.map((value) => `<line class="grid-line" x1="${x(value)}" x2="${x(value)}" y1="${padding.top}" y2="${height - padding.bottom}"/><text x="${x(value)}" y="${height - 15}" text-anchor="middle">${value}</text>`),
    ...yTicks.map((value) => `<line class="grid-line" x1="${padding.left}" x2="${width - padding.right}" y1="${y(value)}" y2="${y(value)}"/><text x="${padding.left - 8}" y="${y(value) + 3}" text-anchor="end">€${value / 1000}k</text>`),
  ].join("");
  const dots = points.map((job) => {
    const advertised = sourceIsAdvertised(job);
    const radius = advertised ? 8 : job.salary_confidence === "medium" ? 6.5 : 5;
    const fill = advertised ? "var(--blue)" : "var(--paper)";
    const label = `${job.company} · ${job.title} · ${job.match_score}% match · ${money(job.salary_mid, true)} midpoint`;
    return `<circle class="job-dot" data-job-id="${escapeHtml(job.id)}" role="button" tabindex="0" aria-label="${escapeHtml(label)}" cx="${x(job.match_score)}" cy="${y(job.salary_mid)}" r="${radius}" fill="${fill}" stroke="var(--blue)" stroke-width="1.5"><title>${escapeHtml(label)}</title></circle>`;
  }).join("");
  elements.chart.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="group" aria-label="Vacancies">${grids}${dots}<text class="axis-label" x="${width - padding.right}" y="${height - 2}" text-anchor="end">Match score →</text></svg>`;
  elements.chart.querySelectorAll(".job-dot").forEach((dot) => {
    dot.addEventListener("click", () => openJob(dot.dataset.jobId));
    dot.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openJob(dot.dataset.jobId);
      }
    });
  });
}

function updateMapDetail(job) {
  if (!job) {
    elements.mapRoleDetail.innerHTML = `<p class="overline">Map coverage</p><h3>No Hamburg-area points</h3><p>Remote-only and unstated locations remain in the ranked list.</p>`;
    return;
  }
  state.selectedMapJob = job.id;
  const employerOffice = job.map?.precision === "verified employer office";
  const address = employerOffice ? String(job.map?.address || "Hamburg office") : "Hamburg area";
  const sourceUrl = safeUrl(job.map?.source_url);
  const osmUrl = safeUrl(job.map?.osm_url);
  const evidenceLinks = employerOffice
    ? `<div class="map-evidence-links">
        ${sourceUrl !== "#" ? `<a href="${sourceUrl}" target="_blank" rel="noopener noreferrer">Address evidence ↗</a>` : ""}
        ${osmUrl !== "#" ? `<a href="${osmUrl}" target="_blank" rel="noopener noreferrer">OpenStreetMap ↗</a>` : ""}
      </div>`
    : "";
  elements.mapRoleDetail.innerHTML = `<p class="overline">${escapeHtml(job.map?.label || "Hamburg area")}</p>
    <h3>${escapeHtml(job.title)}</h3>
    <p>${escapeHtml(job.company)} · ${job.match_score}% match</p>
    <strong class="map-address">${escapeHtml(address)}</strong>
    <span>${escapeHtml(job.work_mode || "Work mode not stated")} · ${employerOffice ? escapeHtml(job.map?.location_note || "verified office reference; vacancy worksite may differ") : "approximate city-level position"}</span>
    ${evidenceLinks}
    <button type="button" data-map-open="${escapeHtml(job.id)}">Inspect role <span aria-hidden="true">→</span></button>`;
  elements.mapRoleDetail.querySelector("[data-map-open]").addEventListener("click", () => openJob(job.id));
  state.leafletMarkersByJob.forEach((marker, jobId) => {
    const markerJob = state.jobs.find((candidate) => candidate.id === jobId);
    if (markerJob) marker.setIcon(jobMapIcon(markerJob, jobId === job.id));
  });
}

function jobMapIcon(job, active = false) {
  return window.L.divIcon({
    className: "job-map-icon-wrap",
    html: `<span class="leaflet-job-marker ${active ? "active" : ""}"><i>${escapeHtml(initials(job.company))}</i></span>`,
    iconSize: [32, 38],
    iconAnchor: [16, 34],
  });
}

function ensureLeafletMap() {
  if (state.leafletMap) return true;
  if (!window.L || typeof window.L.markerClusterGroup !== "function") {
    elements.hamburgMap.innerHTML = `<div class="map-unavailable"><strong>Interactive map unavailable</strong><span>Roles remain available in the ranked list.</span></div>`;
    return false;
  }
  elements.hamburgMap.innerHTML = "";
  state.leafletMap = window.L.map(elements.hamburgMap, {
    minZoom: 9,
    maxZoom: 19,
    scrollWheelZoom: false,
  }).setView([53.5511, 9.9937], 11);
  window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
  }).addTo(state.leafletMap);
  state.leafletMarkerLayer = window.L.markerClusterGroup({
    showCoverageOnHover: false,
    spiderfyOnMaxZoom: true,
    spiderfyDistanceMultiplier: 1.7,
    maxClusterRadius: 48,
    iconCreateFunction: (cluster) => window.L.divIcon({
      className: "job-map-cluster",
      html: `<span>${cluster.getChildCount()}</span>`,
      iconSize: [44, 44],
    }),
  });
  state.leafletMap.addLayer(state.leafletMarkerLayer);
  return true;
}

function renderHamburgMap(jobs = state.jobs) {
  const mapped = jobs.filter((job) => Number.isFinite(Number(job.map?.latitude)) && Number.isFinite(Number(job.map?.longitude)));
  if (!ensureLeafletMap()) return;
  state.leafletMarkerLayer.clearLayers();
  state.leafletMarkersByJob.clear();
  mapped.forEach((job) => {
    const tooltipAddress = job.map.precision === "verified employer office" && job.map.address
      ? `<br>${escapeHtml(job.map.address)}`
      : "";
    const marker = window.L.marker(
      [Number(job.map.latitude), Number(job.map.longitude)],
      { icon: jobMapIcon(job, job.id === state.selectedMapJob), title: `${job.company} — ${job.title}` },
    );
    marker.bindTooltip(`${escapeHtml(job.company)} — ${escapeHtml(job.title)}${tooltipAddress}`, { direction: "top" });
    marker.on("click", () => updateMapDetail(job));
    state.leafletMarkersByJob.set(job.id, marker);
    state.leafletMarkerLayer.addLayer(marker);
  });
  if (mapped.length) {
    state.leafletMap.fitBounds(state.leafletMarkerLayer.getBounds(), {
      padding: [34, 34],
      maxZoom: 13,
    });
  }
  window.setTimeout(() => state.leafletMap.invalidateSize(), 0);
  updateMapDetail(mapped.find((job) => job.id === state.selectedMapJob) || mapped[0]);
}

function cardMarkup(job) {
  const saved = state.saved.has(job.id);
  const tags = (job.matched_skills || []).slice(0, 3).map((skill) => `<span class="job-tag">${escapeHtml(skill)}</span>`).join("");
  const workFit = ["fit", "unclear", "mismatch"].includes(job.work_mode_fit) ? job.work_mode_fit : "unclear";
  const archiveNote = state.showArchived
    ? `<span class="archive-note">Archived · ${escapeHtml(job.archive_reason || "No longer active")}</span>`
    : job.application_deadline
      ? `<span class="deadline-note">Apply by ${escapeHtml(job.application_deadline)}</span>`
      : "";
  return `<article class="job-card ${state.showArchived ? "archived" : ""}">
    <button class="card-open" type="button" data-open-job="${escapeHtml(job.id)}" aria-label="Open ${escapeHtml(job.title)} details"></button>
    <div class="match-ring" style="--score:${job.match_score}"><span>${job.match_score}%</span></div>
    <div class="job-main">
      <div class="job-kicker"><span class="company-avatar">${escapeHtml(initials(job.company))}</span>${escapeHtml(job.company)} · ${escapeHtml(jobLevel(job)[0])}</div>
      <h3>${escapeHtml(job.title)}</h3>
      <div class="job-tags">${tags}${archiveNote}</div>
    </div>
    <div class="job-location"><p>Location</p><strong>${escapeHtml(job.location || "Not stated")}</strong><span class="work-fit ${workFit}">${escapeHtml(job.work_mode || "Work mode unclear")}</span><small>${escapeHtml(job.work_mode_note || "Verify work model")}</small></div>
    <button class="save-button ${saved ? "saved" : ""}" type="button" data-save-job="${escapeHtml(job.id)}" aria-label="${saved ? "Remove from" : "Add to"} shortlist" aria-pressed="${saved}">${saved ? "★" : "☆"}</button>
  </article>`;
}

function groupJobsByCompany(jobs) {
  const groups = new Map();
  jobs.forEach((job) => {
    if (!groups.has(job.company)) groups.set(job.company, []);
    groups.get(job.company).push(job);
  });
  return [...groups.entries()];
}

function companyGroupMarkup([company, jobs]) {
  const expanded = state.expandedCompanies.has(company);
  const visibleJobs = expanded ? jobs : jobs.slice(0, 1);
  const toggle = jobs.length > 1
    ? `<button class="company-toggle" type="button" data-toggle-company="${escapeHtml(company)}" aria-expanded="${expanded}">${expanded ? "Show top job only" : `Show all ${jobs.length} jobs`} <span aria-hidden="true">${expanded ? "−" : "+"}</span></button>`
    : "";
  return `<section class="company-group">
    <div class="company-group-heading">
      <div><span class="company-avatar">${escapeHtml(initials(company))}</span><div><h3>${escapeHtml(company)}</h3><p>${jobs.length} matching ${jobs.length === 1 ? "role" : "roles"} · top match ${jobs[0].match_score}%</p></div></div>
      ${toggle}
    </div>
    <div class="company-job-list">${visibleJobs.map(cardMarkup).join("")}</div>
  </section>`;
}

function renderJobs() {
  const jobs = filteredJobs();
  const total = state.showArchived ? state.archivedJobs.length : state.jobs.length;
  const groups = groupJobsByCompany(jobs);
  elements.resultsLabel.textContent = `${groups.length} companies · ${jobs.length} of ${total} ${state.showArchived ? "archived" : "current"} opportunities`;
  if (!jobs.length) {
    elements.jobList.innerHTML = `<div class="empty-state"><strong>No ${state.showArchived ? "archived" : "current"} roles match these filters.</strong><p>Try another seniority or reset the filters.</p></div>`;
  } else {
    elements.jobList.innerHTML = groups.map(companyGroupMarkup).join("");
  }
  renderChart(jobs);
  if (!state.showArchived) renderHamburgMap(jobs);
  elements.jobList.querySelectorAll("[data-open-job]").forEach((button) => button.addEventListener("click", () => openJob(button.dataset.openJob)));
  elements.jobList.querySelectorAll("[data-save-job]").forEach((button) => button.addEventListener("click", () => toggleSave(button.dataset.saveJob)));
  elements.jobList.querySelectorAll("[data-toggle-company]").forEach((button) => button.addEventListener("click", () => {
    const company = button.dataset.toggleCompany;
    if (state.expandedCompanies.has(company)) state.expandedCompanies.delete(company); else state.expandedCompanies.add(company);
    renderJobs();
  }));
}

function toggleSave(id) {
  if (state.saved.has(id)) state.saved.delete(id); else state.saved.add(id);
  localStorage.setItem("job-radar-saved", JSON.stringify([...state.saved]));
  updateOverview();
  renderJobs();
}

function openJob(id) {
  const job = allJobs().find((candidate) => candidate.id === id);
  if (!job) return;
  const advertised = sourceIsAdvertised(job);
  const reasons = (job.fit_reasons || []).map((reason) => `<li>${escapeHtml(reason)}</li>`).join("");
  const gaps = (job.skill_gaps || []).map((gap) => `<span>${escapeHtml(gap)}</span>`).join("");
  const workFit = ["fit", "unclear", "mismatch"].includes(job.work_mode_fit) ? job.work_mode_fit : "unclear";
  elements.dialogContent.innerHTML = `<div class="dialog-inner">
    <p class="overline">${escapeHtml(job.company)} · ${escapeHtml(jobLevel(job)[0])}</p>
    <h2>${escapeHtml(job.title)}</h2>
    <div class="dialog-meta"><span>⌖ ${escapeHtml(job.location || "Location not stated")}</span><span>◫ ${escapeHtml(job.work_mode || "Work mode not stated")}</span><span>↻ ${escapeHtml(job.freshness || "Date not stated")}</span></div>
    <p class="work-fit-note ${workFit}"><strong>Work-model fit:</strong> ${escapeHtml(job.work_mode_note || "Needs verification on the job page")}</p>
    <p class="dialog-match"><strong>${job.match_score}% profile match</strong></p>
    ${job.archive_reason ? `<p class="archive-note">${escapeHtml(job.archive_reason)}</p>` : `<a class="apply-link" href="${safeUrl(job.url)}" target="_blank" rel="noopener noreferrer">${job.ba_reference && job.url.includes("arbeitsagentur.de/jobsuche/jobdetail/") ? "Open BA vacancy" : "Open employer posting"} <span aria-hidden="true">↗</span></a>`}
    <h3>Why it matches</h3><ul class="reason-list">${reasons || "<li>General role and location alignment</li>"}</ul>
    <h3>Role snapshot</h3><p>${escapeHtml(roleSnapshot(job))}</p>
    ${gaps ? `<h3>Skills to validate</h3><div class="gap-list">${gaps}</div>` : ""}
    <details class="dialog-salary">
      <summary>Annual pay · ${advertised ? "Employer range" : "Estimate"}</summary>
      <p>${money(job.salary_min)}–${money(job.salary_max)} gross per year. ${advertised ? "Published by the employer." : escapeHtml(String(job.salary_source).replace(/^Estimate: /i, "")) + "."}</p>
    </details>
  </div>`;
  elements.dialog.showModal();
}

function bindEvents() {
  window.addEventListener("resize", () => renderChart(filteredJobs()));
  [elements.searchInput, elements.companyFilter, elements.matchFilter, elements.levelFilter, elements.salaryFilter].forEach((element) => element.addEventListener("input", renderJobs));
  elements.resetFilters.addEventListener("click", () => {
    elements.searchInput.value = "";
    elements.companyFilter.value = "";
    elements.matchFilter.value = "0";
    elements.levelFilter.value = "";
    elements.salaryFilter.value = "0";
    state.savedOnly = false;
    state.expandedCompanies.clear();
    elements.showSaved.textContent = "Show saved only";
    renderJobs();
  });
  elements.showSaved.addEventListener("click", () => {
    state.savedOnly = !state.savedOnly;
    elements.showSaved.textContent = state.savedOnly ? "Show all roles" : "Show saved only";
    renderJobs();
    $("#opportunities").scrollIntoView({ behavior: "smooth" });
  });
  elements.showCurrent.addEventListener("click", () => setListingMode(false));
  elements.showArchived.addEventListener("click", () => setListingMode(true));
  $(".dialog-close").addEventListener("click", () => elements.dialog.close());
  elements.dialog.addEventListener("click", (event) => {
    const bounds = elements.dialog.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) elements.dialog.close();
  });
}

function setListingMode(showArchived) {
  state.showArchived = showArchived;
  state.expandedCompanies.clear();
  elements.showCurrent.classList.toggle("active", !showArchived);
  elements.showArchived.classList.toggle("active", showArchived);
  elements.showCurrent.setAttribute("aria-pressed", String(!showArchived));
  elements.showArchived.setAttribute("aria-pressed", String(showArchived));
  elements.jobsTitle.textContent = showArchived ? "Archived openings" : "Current openings";
  renderJobs();
}

async function initialize() {
  try {
    const [jobsResponse, profileResponse] = await Promise.all([fetch("data/jobs.json", { cache: "no-cache" }), fetch("config/profile.json")]);
    if (!jobsResponse.ok || !profileResponse.ok) throw new Error("Dashboard data could not be loaded");
    const jobsPayload = await jobsResponse.json();
    const today = new Date().toISOString().slice(0, 10);
    state.jobs = jobsPayload.jobs.filter((job) => !job.archive_on || job.archive_on > today);
    const expired = jobsPayload.jobs.filter((job) => job.archive_on && job.archive_on <= today);
    state.archivedJobs = [...expired.map((job) => ({
      ...job,
      archive_reason: job.application_deadline && job.application_deadline < today
        ? `Application deadline passed on ${job.application_deadline}`
        : `Last confirmed on ${job.last_verified}`,
    })), ...(jobsPayload.archived_jobs || [])];
    state.meta = jobsPayload.meta;
    state.profile = await profileResponse.json();
    updateProfile();
    populateCompanies();
    bindEvents();
    updateOverview();
    renderJobs();
  } catch (error) {
    console.error(error);
    elements.dataStatus.textContent = "Data unavailable";
    elements.jobList.innerHTML = `<div class="empty-state"><strong>Could not load dashboard data.</strong><p>When running locally, serve this folder with <code>python -m http.server</code> instead of opening the HTML file directly.</p></div>`;
  }
}

initialize();
