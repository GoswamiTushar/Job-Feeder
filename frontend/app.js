"use strict";

(() => {
  const API_ENDPOINT = (window.APP_CONFIG && window.APP_CONFIG.jobsEndpoint) || "/api/jobs";
  const DEBOUNCE_MS = 220;

  const form = document.getElementById("filter-form");
  const searchInput = document.getElementById("q");
  const citySelect = document.getElementById("city");
  const resetBtn = document.getElementById("reset-btn");
  const emptyResetBtn = document.getElementById("empty-reset-btn");
  const retryBtn = document.getElementById("retry-btn");
  const statusText = document.getElementById("status-text");
  const feedBadge = document.getElementById("feed-badge");
  const jobsList = document.getElementById("jobs-list");
  const emptyState = document.getElementById("empty-state");
  const errorBanner = document.getElementById("error-banner");
  const errorMessage = document.getElementById("error-message");

  const dateFormatter = new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

  let activeController = null;
  let debounceTimer = null;
  let knownCities = new Set();

  function safeExternalUrl(rawUrl) {
    if (typeof rawUrl !== "string" || !rawUrl.trim()) {
      return null;
    }
    try {
      const parsed = new URL(rawUrl);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.toString();
      }
      return null;
    } catch {
      return null;
    }
  }

  function formatDate(isoDate) {
    if (typeof isoDate !== "string" || !isoDate) {
      return "Date unavailable";
    }
    const parsed = new Date(`${isoDate}T00:00:00`);
    if (Number.isNaN(parsed.getTime())) {
      return isoDate;
    }
    return dateFormatter.format(parsed);
  }

  function syncUrlParams(city, q) {
    const url = new URL(window.location.href);
    if (city) {
      url.searchParams.set("city", city);
    } else {
      url.searchParams.delete("city");
    }
    if (q) {
      url.searchParams.set("q", q);
    } else {
      url.searchParams.delete("q");
    }
    window.history.replaceState({}, "", url.toString());
  }

  function readInitialFilters() {
    const params = new URLSearchParams(window.location.search);
    const q = params.get("q") || "";
    const city = params.get("city") || "";
    searchInput.value = q;
    return { city, q };
  }

  function updateCityOptions(jobs, selectedCity) {
    let added = false;
    for (const job of jobs) {
      if (job.city && !knownCities.has(job.city)) {
        knownCities.add(job.city);
        added = true;
      }
    }

    let resolvedSelection = selectedCity;
    if (selectedCity) {
      const match = Array.from(knownCities).find(
        (c) => c.toLowerCase() === selectedCity.toLowerCase()
      );
      if (match) {
        resolvedSelection = match;
      } else if (jobs.length > 0 && jobs[0].city) {
        resolvedSelection = jobs[0].city;
      } else {
        knownCities.add(selectedCity);
        added = true;
      }
    }

    if (!added && citySelect.options.length > 1) {
      citySelect.value = resolvedSelection;
      return;
    }

    const sortedCities = Array.from(knownCities).sort((a, b) => a.localeCompare(b));
    citySelect.replaceChildren();

    const allOption = document.createElement("option");
    allOption.value = "";
    allOption.textContent = "All cities";
    citySelect.appendChild(allOption);

    for (const city of sortedCities) {
      const option = document.createElement("option");
      option.value = city;
      option.textContent = city;
      citySelect.appendChild(option);
    }
    citySelect.value = resolvedSelection;
  }

  function createMetaItem(label, value, isTime = false, isoDate = "") {
    const wrapper = document.createElement("div");
    wrapper.className = "job-meta-item";

    const dt = document.createElement("dt");
    dt.textContent = label;

    const dd = document.createElement("dd");
    if (isTime && isoDate) {
      const time = document.createElement("time");
      time.dateTime = isoDate;
      time.textContent = value;
      dd.appendChild(time);
    } else {
      dd.textContent = value;
    }

    wrapper.append(dt, dd);
    return wrapper;
  }

  function createJobCard(job) {
    const item = document.createElement("li");
    const article = document.createElement("article");
    article.className = "job-card";

    const header = document.createElement("header");
    header.className = "job-card-header";

    const title = document.createElement("h2");
    title.className = "job-title";
    title.textContent = job.title || "Untitled role";

    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = job.experience || "Fresher";

    header.append(title, badge);

    const meta = document.createElement("dl");
    meta.className = "job-meta";
    meta.append(
      createMetaItem("Company", job.company || "Unknown company"),
      createMetaItem("City", job.city || "Unspecified"),
      createMetaItem("Posted", formatDate(job.posted_on), true, job.posted_on || "")
    );

    const footer = document.createElement("footer");
    footer.className = "job-card-footer";

    const validUrl = safeExternalUrl(job.url);
    if (validUrl) {
      const link = document.createElement("a");
      link.className = "apply-link";
      link.href = validUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "View role ";

      const srContext = document.createElement("span");
      srContext.className = "visually-hidden";
      srContext.textContent = `${job.title || "role"} at ${job.company || "company"} in ${job.city || "city"}`;
      link.appendChild(srContext);

      footer.appendChild(link);
    }

    article.append(header, meta, footer);
    item.appendChild(article);
    return item;
  }

  function showSkeletons() {
    jobsList.setAttribute("aria-busy", "true");
    jobsList.hidden = false;
    emptyState.hidden = true;
    const placeholders = [];
    for (let i = 0; i < 6; i += 1) {
      const li = document.createElement("li");
      li.className = "job-card skeleton-card";
      li.setAttribute("aria-hidden", "true");
      placeholders.push(li);
    }
    jobsList.replaceChildren(...placeholders);
  }

  function updateSummary(count, city, q) {
    const noun = count === 1 ? "fresher role" : "fresher roles";
    const parts = [`Showing ${count} ${noun}`];
    if (city) {
      parts.push(`in ${city}`);
    }
    if (q) {
      parts.push(`matching "${q}"`);
    }
    statusText.textContent = parts.join(" ");
    feedBadge.textContent = `${count} ${count === 1 ? "role" : "roles"}`;
    resetBtn.hidden = !(city || q);
  }

  function renderJobs(jobs, city, q) {
    jobsList.setAttribute("aria-busy", "false");
    errorBanner.hidden = true;
    updateSummary(jobs.length, city, q);

    if (jobs.length === 0) {
      jobsList.replaceChildren();
      jobsList.hidden = true;
      emptyState.hidden = false;
      return;
    }

    emptyState.hidden = true;
    jobsList.hidden = false;
    const fragment = document.createDocumentFragment();
    for (const job of jobs) {
      fragment.appendChild(createJobCard(job));
    }
    jobsList.replaceChildren(fragment);
  }

  async function fetchJobs(cityOverride) {
    const q = searchInput.value.trim();
    const city = typeof cityOverride === "string" ? cityOverride : citySelect.value.trim();

    syncUrlParams(city, q);
    if (activeController) {
      activeController.abort();
    }
    activeController = new AbortController();

    errorBanner.hidden = true;
    if (jobsList.children.length === 0) {
      showSkeletons();
    }

    const requestUrl = new URL(API_ENDPOINT, window.location.origin);
    requestUrl.searchParams.set("fresher_only", "true");
    if (city) {
      requestUrl.searchParams.set("city", city);
    }
    if (q) {
      requestUrl.searchParams.set("q", q);
    }

    try {
      const response = await fetch(requestUrl.toString(), {
        headers: { Accept: "application/json" },
        signal: activeController.signal,
      });

      if (!response.ok) {
        let detail = `Server returned ${response.status}`;
        try {
          const errBody = await response.json();
          if (errBody && errBody.detail) {
            detail = errBody.detail;
          }
        } catch {
          // Keep default status error message
        }
        throw new Error(detail);
      }

      const jobs = await response.json();
      if (!Array.isArray(jobs)) {
        throw new Error("Unexpected response format from job feed API");
      }

      updateCityOptions(jobs, city);
      renderJobs(jobs, city, q);
    } catch (err) {
      if (err && err.name === "AbortError") {
        return;
      }
      jobsList.setAttribute("aria-busy", "false");
      jobsList.replaceChildren();
      jobsList.hidden = true;
      emptyState.hidden = true;
      errorMessage.textContent = err && err.message ? err.message : "Failed to fetch job feed.";
      errorBanner.hidden = false;
      statusText.textContent = "Unable to load fresher jobs.";
      feedBadge.textContent = "Offline";
    }
  }

  async function init() {
    const { city, q } = readInitialFilters();

    // Populate city filter options even when landing with ?city=... in the URL.
    if (city) {
      try {
        const allRes = await fetch(`${API_ENDPOINT}?fresher_only=true`, {
          headers: { Accept: "application/json" },
        });
        if (allRes.ok) {
          const allJobs = await allRes.json();
          if (Array.isArray(allJobs)) {
            updateCityOptions(allJobs, city);
          }
        }
      } catch {
        // Proceed to main filtered fetch which surfaces errors cleanly.
      }
    }

    await fetchJobs(city);
    if (!q && !city) {
      resetBtn.hidden = true;
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (event.isComposing) {
      return;
    }
    window.clearTimeout(debounceTimer);
    fetchJobs();
  });

  searchInput.addEventListener("input", (event) => {
    if (event.isComposing) {
      return;
    }
    window.clearTimeout(debounceTimer);
    debounceTimer = window.setTimeout(() => {
      fetchJobs();
    }, DEBOUNCE_MS);
  });

  citySelect.addEventListener("change", () => {
    window.clearTimeout(debounceTimer);
    fetchJobs();
  });

  function resetFilters() {
    window.clearTimeout(debounceTimer);
    searchInput.value = "";
    citySelect.value = "";
    fetchJobs("");
    searchInput.focus();
  }

  resetBtn.addEventListener("click", resetFilters);
  emptyResetBtn.addEventListener("click", resetFilters);
  retryBtn.addEventListener("click", () => fetchJobs());

  init();
})();
