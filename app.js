const state = {
  range: "today",
  dataMode: "local",
  lastLoadedAt: null,
  timer: null,
};

const elements = {
  total: document.querySelector("#usageHeading"),
  usagePanel: document.querySelector(".usage-panel"),
  period: document.querySelector("#periodLabel"),
  uncached: document.querySelector("#uncachedTokens"),
  cached: document.querySelector("#cachedTokens"),
  generated: document.querySelector("#generatedTokens"),
  unclassified: document.querySelector("#unclassifiedTokens"),
  unclassifiedMetric: document.querySelector("#unclassifiedMetric"),
  water: document.querySelector("#waterMl"),
  bottleCount: document.querySelector("#bottleCount"),
  extraBottles: document.querySelector("#extraBottles"),
  bottleShelf: document.querySelector("#bottleShelf"),
  status: document.querySelector("#statusText"),
  coverage: document.querySelector("#coverageText"),
  measurementSummary: document.querySelector("#measurementSummary"),
  sensitivity: document.querySelector("#sensitivityText"),
  refresh: document.querySelector("#refreshButton"),
};

const integerFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const compactFormat = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 });
const decimalFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

function formatCompact(value) {
  if (value < 1000) return integerFormat.format(value);
  return compactFormat.format(value);
}

function formatWater(value) {
  if (value < 1) return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value);
  if (value < 100) return new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 }).format(value);
  return integerFormat.format(value);
}

function fitUsageHeading() {
  elements.total.classList.remove("can-wrap");
  elements.total.style.removeProperty("font-size");
  const availableWidth = elements.usagePanel.clientWidth;
  const naturalWidth = elements.total.scrollWidth;
  if (!availableWidth || naturalWidth <= availableWidth) return;

  const naturalSize = Number.parseFloat(getComputedStyle(elements.total).fontSize);
  const fittedSize = naturalSize * (availableWidth / naturalWidth) * 0.97;
  const minimumSize = 46;
  elements.total.style.fontSize = `${Math.max(minimumSize, fittedSize)}px`;
  if (fittedSize < minimumSize) elements.total.classList.add("can-wrap");
}

function bottleElement(fill) {
  const bottle = document.createElement("div");
  bottle.className = "bottle";
  if (fill >= 0.999) {
    bottle.innerHTML = '<img src="assets/bottle-full-v2.png" alt="" />';
    return bottle;
  }
  bottle.innerHTML = `
    <img src="assets/bottle-empty.png" alt="" />
    <div class="bottle-fill">
      <img src="assets/bottle-full-v2.png" alt="" />
    </div>
  `;
  const fillLayer = bottle.querySelector(".bottle-fill");
  fillLayer.style.setProperty("--fill-top", `${(1 - Math.max(0, Math.min(1, fill))) * 100}%`);
  return bottle;
}

function renderBottles(bottles) {
  elements.bottleShelf.replaceChildren();
  const fullCount = Math.floor(bottles);
  const fraction = bottles - fullCount;
  const hasPartial = fraction > 0.005;
  const visualCount = fullCount + (hasPartial ? 1 : 0);
  const columns = Math.max(4, Math.min(20, Math.ceil(Math.sqrt(Math.max(1, visualCount) * 2.5))));
  const rows = Math.max(1, Math.ceil(Math.max(1, visualCount) / columns));
  elements.bottleShelf.style.setProperty("--bottle-columns", columns);
  elements.bottleShelf.style.setProperty("--bottle-rows", rows);

  for (let index = 0; index < fullCount; index += 1) {
    elements.bottleShelf.append(bottleElement(1));
  }
  if (hasPartial) {
    elements.bottleShelf.append(bottleElement(fraction));
  }
  if (bottles === 0) {
    elements.bottleShelf.append(bottleElement(0));
  }

  const partialMl = fraction * 500;
  elements.extraBottles.hidden = bottles === 0;
  elements.extraBottles.textContent = hasPartial
    ? `${integerFormat.format(fullCount)} full bottles + ${formatWater(partialMl)} mL`
    : `${integerFormat.format(fullCount)} full bottles`;
  elements.bottleShelf.setAttribute(
    "aria-label",
    hasPartial
      ? `${integerFormat.format(fullCount)} full 500 milliliter bottles and one bottle ${integerFormat.format(fraction * 100)} percent full`
      : `${integerFormat.format(fullCount)} full 500 milliliter bottles`,
  );
}

function updateStatus() {
  if (!state.lastLoadedAt) return;
  const seconds = Math.max(0, Math.round((Date.now() - state.lastLoadedAt.getTime()) / 1000));
  const source = state.dataMode === "demo" ? "Demo data" : "Local";
  elements.status.textContent = `${source} · refreshed ${seconds} sec ago`;
}

function render(data) {
  state.dataMode = data.data_mode || "local";
  document.body.dataset.mode = state.dataMode;
  elements.measurementSummary.textContent = state.dataMode === "demo"
    ? "This preview uses synthetic tokens. Water is modeled from generated output only."
    : "Tokens are read from Codex’s local records. Water is modeled from classified generated output only.";
  const metrics = data.metrics;
  const water = data.water;
  elements.total.textContent = integerFormat.format(metrics.total_tokens);
  window.requestAnimationFrame(fitUsageHeading);
  elements.period.textContent = `measured Codex tokens ${data.period_label}`;
  elements.uncached.textContent = formatCompact(metrics.non_cached_input_tokens);
  elements.cached.textContent = formatCompact(metrics.cached_input_tokens);
  elements.generated.textContent = formatCompact(metrics.output_tokens);
  elements.unclassified.textContent = formatCompact(metrics.unclassified_tokens || 0);
  elements.unclassifiedMetric.hidden = !metrics.unclassified_tokens;
  elements.water.textContent = formatWater(water.estimate_ml);
  elements.bottleCount.textContent = decimalFormat.format(water.bottles);
  elements.sensitivity.textContent = `${formatWater(water.low_ml)}–${formatWater(water.high_ml)} mL for classified generated tokens in this period`;
  renderBottles(water.bottles);

  if (data.coverage_start) {
    const coverage = new Date(data.coverage_start);
    const date = coverage.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
    if (data.coverage_kind === "demo") {
      elements.coverage.textContent = `Synthetic demonstration data; no local Codex files were read. ${integerFormat.format(metrics.turn_count)} ${data.record_label} in this view.`;
    } else if (data.coverage_kind === "available_local_history") {
      const unsplit = metrics.unclassified_tokens || 0;
      const splitNote = unsplit
        ? ` ${formatCompact(unsplit)} tokens retain a real total but no recoverable input/output split, so the water estimate excludes them.`
        : "";
      elements.coverage.textContent = `Available local records begin ${date}; ${integerFormat.format(metrics.turn_count)} tasks are deduplicated by task ID. This is not guaranteed account lifetime.${splitNote}`;
    } else {
      elements.coverage.textContent = `Retained turn telemetry begins ${date}; ${integerFormat.format(metrics.turn_count)} ${data.record_label} in this view.`;
    }
  } else {
    elements.coverage.textContent = "No finalized Codex turn totals are available yet.";
  }

  if (data.status === "error") {
    elements.status.textContent = data.error;
  } else {
    state.lastLoadedAt = new Date();
    updateStatus();
  }
}

async function loadUsage(force = false) {
  elements.refresh.disabled = true;
  if (force || state.range === "all") elements.status.textContent = state.range === "all" ? "Reconciling local history…" : "Refreshing local telemetry…";
  try {
    const response = await fetch(`/api/usage?range=${encodeURIComponent(state.range)}&refresh=${force ? "1" : "0"}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`Telemetry request failed (${response.status})`);
    render(await response.json());
  } catch (error) {
    elements.status.textContent = error instanceof Error ? error.message : "Telemetry unavailable";
  } finally {
    elements.refresh.disabled = false;
  }
}

document.querySelectorAll(".range-button").forEach((button) => {
  button.addEventListener("click", () => {
    state.range = button.dataset.range;
    document.querySelectorAll(".range-button").forEach((candidate) => {
      const selected = candidate === button;
      candidate.classList.toggle("is-selected", selected);
      candidate.setAttribute("aria-pressed", selected ? "true" : "false");
    });
    loadUsage(false);
  });
});

elements.refresh.addEventListener("click", () => loadUsage(true));

document.querySelectorAll("[data-dialog]").forEach((button) => {
  button.addEventListener("click", () => document.querySelector(`#${button.dataset.dialog}`).showModal());
});

document.querySelectorAll("dialog").forEach((dialog) => {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
});

loadUsage(false);
new ResizeObserver(fitUsageHeading).observe(elements.usagePanel);
document.fonts?.ready.then(fitUsageHeading);
state.timer = window.setInterval(() => loadUsage(false), 60_000);
window.setInterval(updateStatus, 1000);
