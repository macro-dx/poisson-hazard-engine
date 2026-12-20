/**
 * Intensity-Based Poisson Hazard Rate Engine — Interactive Frontend Controller
 */

const state = {
  summary: null,
  groupFilter: "ISSUERS",
  currentTarget: "MLM",
  currentData: null,
  apiAvailable: false,
};

const els = {
  btnToggleBrief: document.getElementById("btn-toggle-brief"),
  execBriefGrid: document.getElementById("exec-brief-grid"),
  heading: document.getElementById("entity-heading"),
  meta: document.getElementById("entity-meta"),
  groupRadios: document.querySelectorAll('input[name="group-filter"]'),
  horizonRadios: document.querySelectorAll('input[name="quick-horizon"]'),
  targetRail: document.getElementById("target-rail"),
  kpiPdLabel: document.getElementById("kpi-pd-label"),
  kpiPd: document.getElementById("kpi-pd"),
  kpiSurv: document.getElementById("kpi-surv"),
  kpiCirPd: document.getElementById("kpi-cir-pd"),
  kpiRatingFoot: document.getElementById("kpi-rating-foot"),
  kpiRelContext: document.getElementById("kpi-rel-context"),
  kpiHazard: document.getElementById("kpi-hazard"),
  kpiOas: document.getElementById("kpi-oas"),
  kpiSpotHazard: document.getElementById("kpi-spot-hazard"),
  kpiMigLabel: document.getElementById("kpi-mig-label"),
  kpiDowngrade: document.getElementById("kpi-downgrade"),
  kpiFallen: document.getElementById("kpi-fallen"),
  kpiUpgrade: document.getElementById("kpi-upgrade"),
  kpiEl: document.getElementById("kpi-el"),
  kpiTail: document.getElementById("kpi-tail"),
  kpiUl: document.getElementById("kpi-ul"),
  termChart: document.getElementById("term-chart"),
  termReadout: document.getElementById("term-readout"),
  migrationTitle: document.getElementById("migration-title"),
  migrationBars: document.getElementById("migration-bars"),
  recoveryChart: document.getElementById("recovery-chart"),
  briefForm: document.getElementById("brief-form"),
  briefCodeInput: document.getElementById("brief-access-code"),
  btnBrief: document.getElementById("btn-generate-brief"),
  briefOutput: document.getElementById("brief-output"),
  senioritySelect: document.getElementById("seniority-select"),
  sliderShock: document.getElementById("slider-shock"),
  sliderCirVol: document.getElementById("slider-cir-vol"),
  sliderHorizon: document.getElementById("slider-horizon"),
  valShock: document.getElementById("val-shock"),
  valCirVol: document.getElementById("val-cir-vol"),
  valHorizon: document.getElementById("val-horizon"),
  btnApply: document.getElementById("btn-apply-overrides"),
  btnReset: document.getElementById("btn-reset-overrides"),
  overrideStatus: document.getElementById("override-status"),
  specBeta: document.getElementById("spec-beta"),
  specR05: document.getElementById("spec-r05"),
  specVpd: document.getElementById("spec-vpd"),
  diagOasList: document.getElementById("diag-oas-list"),
  diagMetaList: document.getElementById("diag-meta-list"),
  universeTbody: document.getElementById("universe-tbody"),
  footerTimestamp: document.getElementById("footer-timestamp"),
};

async function init() {
  setupTabs();
  setupSliders();
  setupEvents();

  try {
    const h = await fetch("/health");
    state.apiAvailable = h.ok;
  } catch {
    state.apiAvailable = false;
  }

  const resp = await fetch("./snapshots/universe_summary.json");
  if (!resp.ok) {
    els.heading.textContent = "Unable to load credit curve snapshots";
    return;
  }
  state.summary = await resp.json();
  els.footerTimestamp.textContent = `Snapshot updated: ${new Date(
    state.summary.generated_at
  ).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" })}`;

  renderTargetRail("ISSUERS");
  renderUniverseTable();
  await loadTargetSnapshot(state.currentTarget);
}

function setupTabs() {
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));

  function activateTab(selectedTab, moveFocus = false) {
    tabs.forEach((t, i) => {
      const isSelected = t === selectedTab;
      t.setAttribute("aria-selected", String(isSelected));
      t.tabIndex = isSelected ? 0 : -1;
      const panel = panels[i];
      if (isSelected) {
        panel.removeAttribute("hidden");
        panel.tabIndex = 0;
      } else {
        panel.setAttribute("hidden", "until-found");
        panel.removeAttribute("tabindex");
      }
    });
    if (moveFocus) selectedTab.focus();
  }

  tabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => activateTab(tab));
    tab.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") {
        e.preventDefault();
        activateTab(tabs[(idx + 1) % tabs.length], true);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        activateTab(tabs[(idx - 1 + tabs.length) % tabs.length], true);
      }
    });
  });

  panels.forEach((panel, idx) => {
    panel.addEventListener("beforematch", () => activateTab(tabs[idx]));
  });
}

function syncSlider(input, labelEl, formatter) {
  const update = () => {
    input.style.setProperty("--attr-min", input.min || "0");
    input.style.setProperty("--attr-max", input.max || "100");
    input.style.setProperty("--control-value", input.value);
    const formatted = formatter(Number(input.value));
    labelEl.textContent = formatted;
    input.setAttribute("aria-valuetext", formatted);
  };
  update();
  input.addEventListener("input", update);
}

function setupSliders() {
  syncSlider(els.sliderShock, els.valShock, (v) => `${v > 0 ? "+" : ""}${v} bps`);
  syncSlider(els.sliderCirVol, els.valCirVol, (v) => `${v.toFixed(1)}%`);
  syncSlider(els.sliderHorizon, els.valHorizon, (v) => `${v.toFixed(1)} yr`);
}

function setupEvents() {
  const chev = els.btnToggleBrief.querySelector(".brief-chevron");
  function setBriefOpen(open) {
    if (open) {
      els.execBriefGrid.removeAttribute("hidden");
    } else {
      els.execBriefGrid.setAttribute("hidden", "");
    }
    if (chev) chev.classList.toggle("is-open", open);
    els.btnToggleBrief.setAttribute("aria-expanded", String(open));
    try { sessionStorage.setItem("credit_suite_brief_open", open ? "1" : "0"); } catch {}
  }
  try {
    if (sessionStorage.getItem("credit_suite_brief_open") === "0") setBriefOpen(false);
  } catch {}
  els.btnToggleBrief.addEventListener("click", () => {
    setBriefOpen(els.execBriefGrid.hasAttribute("hidden"));
  });

  els.groupRadios.forEach((radio) => {
    radio.addEventListener("change", () => {
      if (!radio.checked) return;
      state.groupFilter = radio.value;
      renderTargetRail(state.groupFilter);
      const firstInput = els.targetRail.querySelector("input");
      if (firstInput && !els.targetRail.querySelector(`input[value="${state.currentTarget}"]`)) {
        loadTargetSnapshot(firstInput.value);
      }
    });
  });

  els.horizonRadios.forEach((radio) => {
    radio.addEventListener("change", async () => {
      if (!radio.checked) return;
      els.sliderHorizon.value = radio.value;
      els.sliderHorizon.dispatchEvent(new Event("input"));
      await recomputeWithOverrides();
    });
  });

  els.btnApply.addEventListener("click", recomputeWithOverrides);
  els.btnReset.addEventListener("click", async () => {
    els.senioritySelect.value = "senior_unsecured";
    els.sliderShock.value = "0";
    els.sliderCirVol.value = "4.5";
    els.sliderHorizon.value = "5";
    els.sliderShock.dispatchEvent(new Event("input"));
    els.sliderCirVol.dispatchEvent(new Event("input"));
    els.sliderHorizon.dispatchEvent(new Event("input"));
    document.querySelector('input[name="quick-horizon"][value="5"]').checked = true;
    els.overrideStatus.textContent = "Reset to baseline assumptions.";
    await loadTargetSnapshot(state.currentTarget);
  });

  els.briefForm.addEventListener("submit", (e) => {
    e.preventDefault();
    generateCreditBrief();
  });
}

function renderTargetRail(group) {
  let items = [];
  if (group === "COHORTS") {
    items = state.summary.cohorts.map((c) => ({
      id: c.id,
      sub: `${c.oas_bps.toFixed(0)}bp`,
      pd: c.poisson_cum_pd_pct,
    }));
  } else {
    items = state.summary.issuers
      .filter((i) => group === "ISSUERS" || i.etf === group)
      .sort((a, b) => b.poisson_cum_pd_pct - a.poisson_cum_pd_pct)
      .map((i) => ({
        id: i.id,
        sub: `${i.poisson_cum_pd_pct.toFixed(1)}%`,
        pd: i.poisson_cum_pd_pct,
      }));
  }

  els.targetRail.innerHTML = "";
  for (const item of items) {
    const label = document.createElement("label");
    label.className = "ticker-choice";
    const checked = item.id === state.currentTarget ? "checked" : "";
    const dotCls = item.pd > 9 ? "dot-warn" : item.pd >= 6 ? "dot-mid" : "dot-safe";
    label.innerHTML = `
      <input type="radio" name="target-choice" value="${escapeHtml(item.id)}" ${checked} />
      <span>${escapeHtml(item.id)} <small>${escapeHtml(item.sub)}<i class="risk-dot ${dotCls}"></i></small></span>
    `;
    const input = label.querySelector("input");
    input.addEventListener("change", () => {
      if (input.checked) loadTargetSnapshot(item.id);
    });
    els.targetRail.appendChild(label);
  }
}

async function loadTargetSnapshot(targetId) {
  state.currentTarget = targetId;
  els.briefOutput.hidden = true;
  els.overrideStatus.textContent = "";

  const match = els.targetRail.querySelector(`input[value="${targetId}"]`);
  if (match) match.checked = true;

  const resp = await fetch(`./snapshots/${targetId}.json`);
  if (!resp.ok) return;
  const data = await resp.json();
  state.currentData = data;
  renderAll(data);
  highlightActiveRow(targetId);
}

async function recomputeWithOverrides() {
  if (!state.currentData) return;

  const payload = {
    target: state.currentTarget,
    horizon_years: Number(els.sliderHorizon.value),
    seniority: els.senioritySelect.value,
    spread_shock_bps: Number(els.sliderShock.value),
    cir_vol: Number(els.sliderCirVol.value) / 100.0,
    exposure_m: 100.0,
  };

  if (state.apiAvailable) {
    els.overrideStatus.textContent = "Recomputing...";
    try {
      const resp = await fetch("/api/v1/hazard/override", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (resp.ok) {
        const updated = await resp.json();
        state.currentData = updated;
        renderAll(updated);
        els.overrideStatus.textContent = "Updated with custom assumptions.";
        return;
      }
    } catch {
      // Fallback below
    }
  }
  els.overrideStatus.textContent = "Connect to the live model service for custom parameter overrides.";
}

async function generateCreditBrief() {
  const accessCode = (els.briefCodeInput.value || "").trim();
  if (!accessCode) {
    els.briefOutput.hidden = false;
    els.briefOutput.innerHTML = `<p class="muted-copy">Enter the access code provided with the application to generate a brief.</p>`;
    els.briefCodeInput.focus();
    return;
  }

  els.btnBrief.disabled = true;
  els.btnBrief.textContent = "Generating...";
  els.briefOutput.hidden = false;

  if (!state.apiAvailable) {
    els.briefOutput.innerHTML = `<p class="muted-copy">Executive brief generation is available when connected to the live model service.</p>`;
    els.btnBrief.disabled = false;
    els.btnBrief.textContent = "Generate credit brief";
    return;
  }

  try {
    const resp = await fetch(`/api/v1/hazard/${state.currentTarget}/brief`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ access_code: accessCode }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "Unable to generate brief.");

    const { brief, verification, usage } = data;
    const bulletsHtml = (brief.bullets || []).map((b) => `<li>${escapeHtml(b)}</li>`).join("");
    const verifyText = verification.passed
      ? "All figures verified against current model outputs."
      : `Verification note: review ${verification.unverified_floats.join(", ")}.`;
    const quotaText = usage ? ` Remaining allowance: ${usage.remaining} of ${usage.limit}.` : "";

    els.briefOutput.innerHTML = `
      <p><strong>${escapeHtml(brief.headline || "")}</strong></p>
      <ul>${bulletsHtml}</ul>
      <p><strong>Primary risk:</strong> ${escapeHtml(brief.key_risk || "")}</p>
      <p class="muted-copy">${escapeHtml(verifyText + quotaText)}</p>
    `;
  } catch (err) {
    els.briefOutput.innerHTML = `<p class="muted-copy">${escapeHtml(err.message)}</p>`;
  } finally {
    els.btnBrief.disabled = false;
    els.btnBrief.textContent = "Generate credit brief";
  }
}

function renderAll(data) {
  const { entity, summary, term_structure, migration, recovery, market_context } = data;
  const H = summary.horizon_years;

  els.heading.innerHTML =
    entity.kind === "issuer"
      ? `${escapeHtml(entity.name)} <span class="font-quant" style="font-size:0.84em;color:var(--ink-muted);font-weight:600;">(${escapeHtml(entity.id)})</span>`
      : escapeHtml(entity.name);
  els.meta.innerHTML = `${escapeHtml(entity.sector)} &middot; Rating <span class="font-quant" style="color:var(--ink);">${escapeHtml(entity.rating)}</span> &middot; OAS <span class="font-quant" style="color:var(--ink);">${entity.issuer_oas_bps.toFixed(
    1
  )} bps</span> &middot; Benchmark ${escapeHtml(market_context.as_of_date || "Latest")}`;

  // KPIs
  els.kpiPdLabel.textContent = `${H}Y cumulative default prob.`;
  els.kpiPd.textContent = `${summary.poisson_cum_pd_pct.toFixed(2)}%`;
  els.kpiSurv.textContent = `${summary.poisson_survival_pct.toFixed(2)}% surv`;
  els.kpiCirPd.textContent = `CIR ${summary.cir_cum_pd_pct.toFixed(2)}%`;
  els.kpiRatingFoot.textContent = `Rating tier: ${entity.rating} (${recovery.seniority.replace("_", " ")})`;
  if (els.kpiRelContext) {
    const b = entity.spread_basis_bps || 0;
    const bSign = b >= 0 ? "+" : "\u2212";
    els.kpiRelContext.innerHTML =
      entity.kind === "issuer"
        ? `vs. ${escapeHtml(entity.rating)} tier OAS <span class="font-quant" style="color:var(--ink);font-weight:600;">${entity.tier_oas_bps.toFixed(0)}bp</span> (${bSign}${Math.abs(b).toFixed(0)}bp)`
        : `US Corporate ${escapeHtml(entity.rating)} benchmark cohort`;
  }

  els.kpiHazard.textContent = `${summary.avg_hazard_bps.toFixed(1)} bps/yr`;
  els.kpiOas.textContent = `${summary.fair_par_spread_bps.toFixed(0)} bps par`;
  els.kpiSpotHazard.textContent = `1Y spot intensity: ${summary.spot_hazard_bps.toFixed(1)} bps/yr`;

  els.kpiMigLabel.textContent = `${H}Y downgrade & fallen-angel risk`;
  els.kpiDowngrade.textContent = `${migration.downgrade_pct.toFixed(1)}%`;
  const faText =
    migration.fallen_angel_pct > 0
      ? `${migration.fallen_angel_pct.toFixed(1)}% IG→HY`
      : `${migration.rising_star_pct.toFixed(1)}% HY→IG`;
  els.kpiFallen.textContent = faText;
  els.kpiUpgrade.textContent = `Upgrade ${migration.upgrade_pct.toFixed(1)}% | Stable ${migration.stable_pct.toFixed(1)}%`;

  els.kpiEl.textContent = `$${summary.expected_loss_m.toFixed(2)}M`;
  els.kpiTail.textContent = `99% tail $${summary.tail_loss_99_m.toFixed(1)}M`;
  els.kpiUl.textContent = `Unexpected loss $${summary.unexpected_loss_m.toFixed(2)}M | 95% LGD ${summary.lgd_95_pct.toFixed(0)}%`;

  // Specs
  els.specBeta.textContent = `\u03b1 = ${recovery.beta_alpha.toFixed(2)}, \u03b2 = ${recovery.beta_beta.toFixed(2)}`;
  els.specR05.textContent = `${recovery.p05_recovery_pct.toFixed(1)}% recovery`;
  els.specVpd.textContent = `${summary.vasicek_pd_99_pct.toFixed(2)}%`;

  els.migrationTitle.textContent = `${H}Y rating migration & recovery distribution`;
  renderTermChart(term_structure);
  renderMigrationBars(migration);
  renderRecoveryChart(recovery);
  renderDiagnostics(market_context, entity);
}

function renderTermChart(points) {
  const W = 580;
  const H = 265;
  const pad = { top: 20, right: 52, bottom: 32, left: 54 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const minSurv = Math.max(0, Math.min(...points.map((p) => Math.min(p.poisson_survival_pct, p.cir_survival_pct))) - 3);
  const maxSurv = 100;
  const maxHaz = Math.max(...points.map((p) => p.forward_hazard_bps)) * 1.25;

  const xScale = (i) => pad.left + (i / (points.length - 1)) * plotW;
  const ySurv = (v) => pad.top + plotH - ((v - minSurv) / Math.max(maxSurv - minSurv, 1e-6)) * plotH;
  const yHaz = (v) => pad.top + plotH - (v / Math.max(maxHaz, 1)) * (plotH * 0.48);

  const poissonPath = points
    .map((p, i) => `${i === 0 ? "M" : "L"}${xScale(i).toFixed(1)},${ySurv(p.poisson_survival_pct).toFixed(1)}`)
    .join(" ");
  const cirPath = points
    .map((p, i) => `${i === 0 ? "M" : "L"}${xScale(i).toFixed(1)},${ySurv(p.cir_survival_pct).toFixed(1)}`)
    .join(" ");

  const bars = points
    .map((p, i) => {
      const bw = 24;
      const x = xScale(i) - bw / 2;
      const y = yHaz(p.forward_hazard_bps);
      const h = pad.top + plotH - y;
      return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${bw}" height="${h.toFixed(1)}" rx="3" fill="#e4e4e7" />`;
    })
    .join("");

  const xLabels = points
    .map(
      (p, i) =>
        `<text x="${xScale(i).toFixed(1)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#71717a">${p.tenor_years}Y</text>`
    )
    .join("");

  const lastIdx = points.length - 1;

  els.termChart.innerHTML = `
    <svg id="hazard-svg" viewBox="0 0 ${W} ${H}">
      <line x1="${pad.left}" y1="${pad.top}" x2="${W - pad.right}" y2="${pad.top}" stroke="#e4e4e7" stroke-width="1" />
      <line x1="${pad.left}" y1="${pad.top + plotH / 2}" x2="${W - pad.right}" y2="${pad.top + plotH / 2}" stroke="#e4e4e7" stroke-width="1" />
      <line x1="${pad.left}" y1="${pad.top + plotH}" x2="${W - pad.right}" y2="${pad.top + plotH}" stroke="#d4d4d8" stroke-width="1" />

      ${bars}
      <path d="${poissonPath}" fill="none" stroke="#09090b" stroke-width="2.2" />
      <path d="${cirPath}" fill="none" stroke="#52525b" stroke-width="1.6" stroke-dasharray="4 4" />

      <circle id="term-dot" cx="${xScale(3).toFixed(1)}" cy="${ySurv(points[3].poisson_survival_pct).toFixed(1)}" r="4.5" fill="#09090b" stroke="#ffffff" stroke-width="2" />

      <text x="${pad.left - 8}" y="${pad.top + 4}" text-anchor="end" font-size="11" fill="#71717a">100%</text>
      <text x="${pad.left - 8}" y="${pad.top + plotH}" text-anchor="end" font-size="11" fill="#71717a">${minSurv.toFixed(0)}%</text>
      <text x="${W - pad.right + 8}" y="${pad.top + plotH * 0.52}" text-anchor="start" font-size="11" fill="#71717a">${maxHaz.toFixed(0)}bp</text>
      <text x="${W - pad.right + 8}" y="${pad.top + plotH}" text-anchor="start" font-size="11" fill="#71717a">0bp</text>
      ${xLabels}
    </svg>
  `;

  const svg = document.getElementById("hazard-svg");
  const dot = document.getElementById("term-dot");

  function setTenor(idx) {
    const pt = points[idx];
    dot.setAttribute("cx", xScale(idx).toFixed(1));
    dot.setAttribute("cy", ySurv(pt.poisson_survival_pct).toFixed(1));
    els.termReadout.textContent = `${pt.tenor_years}Y Tenor | OAS ${pt.oas_bps.toFixed(
      0
    )} bps | Fwd Hazard ${pt.forward_hazard_bps.toFixed(1)} bps/yr | Poisson Surv ${pt.poisson_survival_pct.toFixed(
      2
    )}% | CIR Surv ${pt.cir_survival_pct.toFixed(2)}%`;
  }

  setTenor(Math.min(3, lastIdx));

  svg.addEventListener("pointermove", (e) => {
    const rect = svg.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * W;
    const clamped = Math.max(pad.left, Math.min(W - pad.right, relX));
    const idx = Math.round(((clamped - pad.left) / plotW) * (points.length - 1));
    setTenor(idx);
  });
}

function renderMigrationBars(migration) {
  const maxPct = Math.max(...migration.distribution.map((d) => d.probability_pct), 1);
  els.migrationBars.innerHTML = migration.distribution
    .map((d) => {
      const width = Math.max(1, (d.probability_pct / maxPct) * 100);
      const cls =
        d.rating === migration.initial_rating
          ? "is-current"
          : d.rating === "D"
          ? "is-default"
          : "";
      return `
        <div class="mig-row">
          <span class="mig-label">${escapeHtml(d.rating)}</span>
          <div class="mig-track"><div class="mig-fill ${cls}" style="width:${width.toFixed(1)}%"></div></div>
          <span class="mig-pct">${d.probability_pct.toFixed(2)}%</span>
        </div>
      `;
    })
    .join("");
}

function renderRecoveryChart(recovery) {
  const pts = recovery.curve;
  const W = 480;
  const H = 120;
  const pad = { top: 10, right: 16, bottom: 24, left: 16 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const maxD = Math.max(...pts.map((p) => p.density), 0.1);
  const xS = (pct) => pad.left + (pct / 100.0) * plotW;
  const yS = (d) => pad.top + plotH - (d / maxD) * plotH;

  const line = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xS(p.recovery_pct).toFixed(1)},${yS(p.density).toFixed(1)}`).join(" ");
  const area = `${line} L${xS(pts[pts.length - 1].recovery_pct).toFixed(1)},${(pad.top + plotH).toFixed(1)} L${xS(pts[0].recovery_pct).toFixed(1)},${(pad.top + plotH).toFixed(1)} Z`;
  const meanX = xS(recovery.mean_pct).toFixed(1);

  els.recoveryChart.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" aria-hidden="true">
      <path d="${area}" fill="#18181b" fill-opacity="0.08" />
      <path d="${line}" fill="none" stroke="#18181b" stroke-width="1.8" />
      <line x1="${meanX}" y1="${pad.top}" x2="${meanX}" y2="${pad.top + plotH}" stroke="#09090b" stroke-width="1.2" stroke-dasharray="3 3" />
      <text x="${pad.left}" y="${H - 6}" font-size="11" fill="#71717a">0%</text>
      <text x="${meanX}" y="${H - 6}" text-anchor="middle" font-size="11" fill="#09090b">Mean ${recovery.mean_pct.toFixed(0)}%</text>
      <text x="${W - pad.right}" y="${H - 6}" text-anchor="end" font-size="11" fill="#71717a">100%</text>
    </svg>
  `;
}

function renderDiagnostics(ctx, entity) {
  els.diagOasList.innerHTML = Object.entries(ctx.all_tier_oas_bps)
    .map(([tier, val]) => `<div><dt>${escapeHtml(tier)} Corporate OAS</dt><dd>${Number(val).toFixed(1)} bps</dd></div>`)
    .join("");

  const tsy = Object.entries(ctx.treasury_pct)
    .map(([k, v]) => `${k}: ${Number(v).toFixed(2)}%`)
    .join(" | ");

  els.diagMetaList.innerHTML = `
    <div><dt>Active target</dt><dd>${escapeHtml(entity.name)} (${escapeHtml(entity.rating)})</dd></div>
    <div><dt>Issuer spread basis</dt><dd>${entity.spread_basis_bps > 0 ? "+" : ""}${entity.spread_basis_bps.toFixed(1)} bps vs. tier</dd></div>
    <div><dt>Spread benchmark source</dt><dd>${escapeHtml(ctx.source)}</dd></div>
    <div><dt>Benchmark observation date</dt><dd>${escapeHtml(ctx.as_of_date || "Latest")}</dd></div>
    <div><dt>US Treasury curve</dt><dd>${escapeHtml(tsy)}</dd></div>
  `;
}

function renderUniverseTable() {
  els.universeTbody.innerHTML = "";
  const sorted = [...state.summary.issuers].sort(
    (a, b) => b.poisson_cum_pd_pct - a.poisson_cum_pd_pct
  );
  for (const row of sorted) {
    const tr = document.createElement("tr");
    tr.dataset.id = row.id;
    tr.innerHTML = `
      <th scope="row">${escapeHtml(row.id)} &middot; ${escapeHtml(row.name)}</th>
      <td>${escapeHtml(row.etf)}</td>
      <td>${escapeHtml(row.rating)}</td>
      <td>${row.oas_bps.toFixed(1)}</td>
      <td>${row.avg_hazard_bps.toFixed(1)} bps/yr</td>
      <td><strong>${row.poisson_cum_pd_pct.toFixed(2)}%</strong></td>
      <td>${row.fallen_angel_pct.toFixed(1)}%</td>
      <td>$${row.expected_loss_m.toFixed(2)}M</td>
      <td>$${row.tail_loss_99_m.toFixed(1)}M</td>
    `;
    tr.addEventListener("click", async () => {
      await loadTargetSnapshot(row.id);
      document.getElementById("tab-overview").click();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    els.universeTbody.appendChild(tr);
  }
}

function highlightActiveRow(id) {
  document.querySelectorAll("#universe-tbody tr").forEach((tr) => {
    tr.classList.toggle("active-row", tr.dataset.id === id);
  });
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

init();
