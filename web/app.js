"use strict";

const state = {
  company: null,
  executives: [],
  locations: [],
  network: { nodes: [], edges: [] },
  secFilings: [],
  insights: [],
  dataQuality: null,
  leadershipChanges: null,
  fetchManifest: [],
  roleFilter: "All",
  deptFilter: "All",
  searchQuery: "",
  sortBy: "default",
  secFormFilter: "All",
  networkFilter: "All",
  regionFilter: "All",
  map: null,
  markers: [],
};

const esc = (str) =>
  String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");

async function loadJson(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`Failed to load ${path}: ${res.status}`);
  return res.json();
}

function fmtBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function fmtTime(iso) {
  if (!iso) return "--";
  try {
    return new Date(iso).toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function renderHeader() {
  const c = state.company;
  document.getElementById("company-name").textContent = c.name;
  document.getElementById("company-ticker").textContent = `${c.exchange}: ${c.ticker}`;
  document.getElementById("company-cik").textContent = `CIK ${c.sec_cik}`;
  document.getElementById("company-description").textContent = c.description;
  document.getElementById("official-site-link").href = c.website;
  document.getElementById("engine-pill").textContent = `Engine: ${c.enrichment_engine}`;
  document.getElementById("refreshed-pill").textContent = `Refreshed: ${fmtTime(c.last_refreshed)}`;

  const diff = state.leadershipChanges;
  const changesPill = document.getElementById("changes-pill");
  if (diff?.has_changes) {
    const count =
      (diff.added?.length || 0) +
      (diff.removed?.length || 0) +
      (diff.title_changed?.length || 0);
    changesPill.textContent = `Leadership Changes: ${count}`;
    changesPill.classList.add("badge-amber");
  } else {
    changesPill.textContent = diff?.is_initial_snapshot
      ? "Baseline Snapshot"
      : "No Leadership Changes";
    changesPill.classList.add("badge-green");
  }
  changesPill.addEventListener("click", () => {
    document.getElementById("automation").scrollIntoView({ behavior: "smooth" });
  });
}

function renderKPIs() {
  const grid = document.getElementById("kpi-grid");
  grid.innerHTML = (state.company.kpis || [])
    .map(
      (k) => `
      <article class="kpi-card" tabindex="0">
        <div class="kpi-tooltip">
          <strong>Source:</strong> ${esc(k.source)}<br />
          <strong>As of:</strong> ${esc(k.as_of)}
        </div>
        <div class="kpi-label">${esc(k.label)}</div>
        <div class="kpi-value">${esc(k.value)}</div>
        <div class="kpi-foot">
          <span>${esc(k.subtext)}</span>
          <span class="badge">${esc(k.as_of)}</span>
        </div>
      </article>`
    )
    .join("");
}

function renderAutomation() {
  const manifest = state.fetchManifest || [];
  document.getElementById("manifest-count").textContent = String(manifest.length);

  const allOk = manifest.length > 0 && manifest.every((m) => Number(m.status) === 200);
  const badge = document.getElementById("manifest-health-badge");
  badge.textContent = allOk ? `All ${manifest.length} Sources 200 OK` : "Check Source Warnings";
  badge.className = `badge ${allOk ? "badge-green" : "badge-amber"}`;

  document.getElementById("manifest-tbody").innerHTML = manifest
    .map(
      (m) => `
      <tr>
        <td>
          <strong>${esc(m.source)}</strong><br />
          <a href="${esc(m.url)}" target="_blank" rel="noopener noreferrer" class="muted-sm">${esc(m.url.slice(0, 48))}${m.url.length > 48 ? "..." : ""}</a>
        </td>
        <td><span class="badge ${Number(m.status) === 200 ? "badge-green" : "badge-amber"}">${esc(m.status)}</span></td>
        <td class="mono">${fmtBytes(m.bytes)}</td>
        <td class="mono">${esc(m.latency_s)}s</td>
        <td class="mono" title="${esc(m.sha256)}">${esc((m.sha256 || "").slice(0, 10))}...</td>
        <td class="mono">${esc(m.saved_as)}</td>
      </tr>`
    )
    .join("");

  const diff = state.leadershipChanges || {};
  const diffBox = document.getElementById("diff-summary");
  if (diff.is_initial_snapshot) {
    diffBox.innerHTML = `
      <span class="badge badge-green">Initial Baseline Recorded</span>
      <p class="muted-sm" style="margin-top:8px;">Tracking <strong>${esc(diff.total_current)}</strong> deduplicated leaders. Subsequent scheduled runs compare against <code>data/interim/previous_executives.json</code>.</p>
    `;
  } else if (!diff.has_changes) {
    diffBox.innerHTML = `
      <span class="badge badge-green">Zero Diffs Detected</span>
      <p class="muted-sm" style="margin-top:8px;">Compared ${esc(diff.total_current)} current vs ${esc(diff.total_previous)} prior records at ${esc(fmtTime(diff.checked_at))}.</p>
    `;
  } else {
    diffBox.innerHTML = `
      <span class="badge badge-amber">Changes Detected</span>
      <ul style="margin:8px 0 0;padding-left:18px;font-size:0.8rem;">
        <li>Added: ${esc(diff.added?.length || 0)}</li>
        <li>Removed: ${esc(diff.removed?.length || 0)}</li>
        <li>Title changed: ${esc(diff.title_changed?.length || 0)}</li>
      </ul>
    `;
  }
}

function renderCEOHero() {
  const ceo = state.executives.find((e) => e.is_ceo) || state.executives[0];
  if (!ceo) return;

  const container = document.getElementById("ceo-hero");
  const timelineHtml = (ceo.career_timeline || [])
    .map(
      (step) => `
      <div class="timeline-item">
        <strong>${esc(step.company)}</strong>
        <span>${esc(step.role)}${step.years ? ` &middot; ${esc(step.years)}` : ""}</span>
      </div>`
    )
    .join("");

  container.innerHTML = `
    <div class="ceo-grid">
      <img class="ceo-photo" src="${esc(ceo.photo_url || "")}" alt="${esc(ceo.name)}" />
      <div>
        <div class="ceo-header">
          <div>
            <div class="tags-row">
              <span class="badge badge-purple">CEO Profile</span>
              ${ceo.is_founder ? '<span class="badge badge-green">Co-Founder</span>' : ""}
              ${ceo.is_board_member ? '<span class="badge badge-cyan">Board Member</span>' : ""}
              ${ceo.tenure_start ? `<span class="badge badge-mono">Since ${esc(ceo.tenure_start)}</span>` : ""}
            </div>
            <h2>${esc(ceo.name)}</h2>
            <div class="ceo-title">${esc(ceo.title)}</div>
          </div>
          <div class="ceo-actions">
            ${
              ceo.linkedin_url
                ? `<a href="${esc(ceo.linkedin_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm">LinkedIn Profile &nearr;</a>`
                : '<span class="badge badge-amber">LinkedIn: Not publicly listed</span>'
            }
            <a href="${esc(ceo.source_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-secondary btn-sm">View Source &nearr;</a>
          </div>
        </div>

        <div class="ceo-summary">
          <strong>AI Summary (${esc(ceo.enrichment_engine)}):</strong> ${esc(ceo.summary)}
        </div>
        <p class="ceo-bio">${esc(ceo.bio)}</p>

        <div class="tags-row">
          ${(ceo.prior_companies || []).map((c) => `<span class="tag">Prior: ${esc(c)}</span>`).join("")}
          ${(ceo.education || []).map((ed) => `<span class="tag">Edu: ${esc(ed)}</span>`).join("")}
        </div>

        <div class="timeline-toggle">
          <button type="button" class="btn btn-secondary btn-sm" id="ceo-timeline-btn" aria-expanded="false">
            Show Career Timeline (${(ceo.career_timeline || []).length} steps)
          </button>
          <div id="ceo-timeline-panel" class="timeline-list hidden">${timelineHtml}</div>
        </div>
      </div>
    </div>
  `;

  const btn = document.getElementById("ceo-timeline-btn");
  const panel = document.getElementById("ceo-timeline-panel");
  btn.addEventListener("click", () => {
    const open = panel.classList.toggle("hidden");
    btn.setAttribute("aria-expanded", String(!open));
    btn.textContent = open
      ? `Show Career Timeline (${(ceo.career_timeline || []).length} steps)`
      : "Hide Career Timeline";
  });
}

function populateDeptDropdown() {
  const select = document.getElementById("dept-filter");
  const depts = [...new Set(state.executives.map((e) => e.department))].sort();
  depts.forEach((d) => {
    const opt = document.createElement("option");
    opt.value = d;
    opt.textContent = d;
    select.appendChild(opt);
  });
}

function matchesRoleFilter(exec, roleFilter) {
  if (roleFilter === "All") return true;
  if (roleFilter === "Founder") return exec.is_founder;
  if (roleFilter === "C-Suite") return exec.is_c_suite;
  if (roleFilter === "Board") return exec.is_board_member;
  return true;
}

function renderExecutives() {
  const q = state.searchQuery.trim().toLowerCase();
  let list = state.executives.filter((e) => {
    if (!matchesRoleFilter(e, state.roleFilter)) return false;
    if (state.deptFilter !== "All" && e.department !== state.deptFilter) return false;
    if (!q) return true;
    const hay = [
      e.name,
      e.title,
      e.department,
      e.bio,
      ...(e.prior_companies || []),
      ...(e.education || []),
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(q);
  });

  if (state.sortBy === "name") {
    list = [...list].sort((a, b) => a.name.localeCompare(b.name));
  } else if (state.sortBy === "companies") {
    list = [...list].sort(
      (a, b) => (b.prior_companies?.length || 0) - (a.prior_companies?.length || 0)
    );
  }

  document.getElementById("exec-count-label").textContent = `${list.length} of ${state.executives.length} shown`;

  const grid = document.getElementById("exec-grid");
  if (list.length === 0) {
    grid.innerHTML = '<p class="muted-sm">No leaders match the current search or filter.</p>';
    return;
  }

  grid.innerHTML = list
    .map(
      (e) => `
      <article class="exec-card">
        <div class="exec-top">
          <img class="exec-avatar" src="${esc(e.photo_url || "")}" alt="${esc(e.name)}" loading="lazy" />
          <div>
            <h3 class="exec-name">${esc(e.name)}</h3>
            <div class="exec-role">${esc(e.title)}</div>
          </div>
        </div>
        <div class="tags-row">
          ${e.is_ceo ? '<span class="badge badge-purple">CEO</span>' : ""}
          ${e.is_founder ? '<span class="badge badge-green">Founder</span>' : ""}
          ${e.is_c_suite ? '<span class="badge badge-cyan">C-Suite</span>' : ""}
          ${e.is_board_member ? '<span class="badge">Board</span>' : ""}
          <span class="badge">${esc(e.department)}</span>
        </div>
        <p class="exec-summary">${esc(e.summary || e.bio)}</p>
        <div class="tags-row">
          ${(e.prior_companies || []).slice(0, 3).map((c) => `<span class="tag">${esc(c)}</span>`).join("")}
          ${(e.investments || []).slice(0, 2).map((inv) => `<span class="badge badge-cyan">Inv: ${esc(inv)}</span>`).join("")}
        </div>
        <div class="exec-footer">
          ${
            e.linkedin_url
              ? `<a href="${esc(e.linkedin_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-secondary btn-sm">LinkedIn &nearr;</a>`
              : '<span class="badge badge-amber" title="Not publicly listed on official page">Not publicly listed</span>'
          }
          <button class="btn btn-primary btn-sm exec-detail-btn" data-id="${e.id}" type="button">Profile &rarr;</button>
        </div>
      </article>`
    )
    .join("");

  grid.querySelectorAll(".exec-detail-btn").forEach((btn) => {
    btn.addEventListener("click", () => openExecModal(Number(btn.dataset.id)));
  });
}

function openExecModal(id) {
  const e = state.executives.find((x) => x.id === id);
  if (!e) return;

  const modalBody = document.getElementById("modal-body");
  modalBody.innerHTML = `
    <div class="exec-top" style="margin-bottom:14px;">
      <img class="exec-avatar" style="width:76px;height:76px;" src="${esc(e.photo_url || "")}" alt="${esc(e.name)}" />
      <div>
        <h2 id="modal-name" style="margin:0;">${esc(e.name)}</h2>
        <div class="exec-role">${esc(e.title)} &middot; ${esc(e.department)}</div>
        <div class="tags-row" style="margin-top:6px;">
          ${e.is_founder ? '<span class="badge badge-green">Founder</span>' : ""}
          ${e.is_c_suite ? '<span class="badge badge-cyan">C-Suite</span>' : ""}
          ${e.is_board_member ? '<span class="badge">Board of Directors</span>' : ""}
          <span class="badge badge-mono">Engine: ${esc(e.enrichment_engine)}</span>
        </div>
      </div>
    </div>
    <div class="ceo-summary">
      <strong>Grounded Summary:</strong> ${esc(e.summary)}
    </div>
    <p class="ceo-bio">${esc(e.bio || "No official biography published.")}</p>
    <h4 class="subhead">Prior Employers (Verified Grounding)</h4>
    <div class="tags-row" style="margin-bottom:12px;">
      ${
        (e.prior_companies || []).length
          ? e.prior_companies.map((c) => `<span class="tag">${esc(c)}</span>`).join("")
          : '<span class="muted-sm">None explicitly stated in official bio.</span>'
      }
    </div>
    ${
      (e.investments || []).length
        ? `<h4 class="subhead">Backed / Portfolio Investments</h4>
           <div class="tags-row" style="margin-bottom:12px;">
             ${e.investments.map((inv) => `<span class="badge badge-cyan">${esc(inv)}</span>`).join("")}
           </div>`
        : ""
    }
    <h4 class="subhead">Education</h4>
    <div class="tags-row" style="margin-bottom:12px;">
      ${
        (e.education || []).length
          ? e.education.map((ed) => `<span class="tag">${esc(ed)}</span>`).join("")
          : '<span class="muted-sm">Not stated in official bio.</span>'
      }
    </div>
    <h4 class="subhead">Career Timeline</h4>
    <div class="timeline-list" style="margin-bottom:16px;">
      ${(e.career_timeline || [])
        .map(
          (step) => `
          <div class="timeline-item">
            <strong>${esc(step.company)}</strong>
            <span>${esc(step.role)}${step.years ? ` &middot; ${esc(step.years)}` : ""}</span>
          </div>`
        )
        .join("")}
    </div>
    <div style="display:flex;gap:10px;flex-wrap:wrap;justify-content:space-between;align-items:center;">
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        ${
          e.linkedin_url
            ? `<a href="${esc(e.linkedin_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm">Open LinkedIn &nearr;</a>`
            : '<span class="badge badge-amber">LinkedIn: Not publicly listed</span>'
        }
        <a href="${esc(e.source_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-secondary btn-sm">Official Source &nearr;</a>
      </div>
      <span class="muted-sm">Verified: ${esc(fmtTime(e.last_verified))}</span>
    </div>
  `;

  document.getElementById("exec-modal").classList.remove("hidden");
}

function setupModal() {
  const modal = document.getElementById("exec-modal");
  const close = () => modal.classList.add("hidden");
  document.getElementById("modal-close").addEventListener("click", close);
  document.getElementById("modal-backdrop").addEventListener("click", close);
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") close();
  });
}

function renderOrgTree() {
  const founders = state.executives.filter((e) => e.is_founder);
  const csuite = state.executives.filter((e) => e.is_c_suite && !e.is_founder);
  const board = state.executives.filter((e) => e.is_board_member && !e.is_c_suite);

  const groups = [
    { title: "Founders & Executive Leadership", members: founders, open: true },
    { title: "C-Suite & Functional Leaders", members: csuite, open: true },
    { title: "Independent & External Board Directors", members: board, open: false },
  ];

  const container = document.getElementById("org-container");
  container.innerHTML = groups
    .map(
      (g, idx) => `
      <div class="org-group">
        <button class="org-group-head" type="button" data-idx="${idx}" aria-expanded="${g.open}">
          <span>${esc(g.title)} <span class="badge">${g.members.length}</span></span>
          <span>${g.open ? "−" : "+"}</span>
        </button>
        <div class="org-nodes ${g.open ? "" : "hidden"}" id="org-nodes-${idx}">
          ${g.members
            .map(
              (m) => `
              <button class="org-node" type="button" data-id="${m.id}">
                <strong>${esc(m.name)}</strong>
                <small>${esc(m.title)}</small>
              </button>`
            )
            .join("")}
        </div>
      </div>`
    )
    .join("");

  container.querySelectorAll(".org-group-head").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(`org-nodes-${btn.dataset.idx}`);
      const isHidden = target.classList.toggle("hidden");
      btn.setAttribute("aria-expanded", String(!isHidden));
      btn.lastElementChild.textContent = isHidden ? "+" : "−";
    });
  });

  container.querySelectorAll(".org-node").forEach((node) => {
    node.addEventListener("click", () => openExecModal(Number(node.dataset.id)));
  });
}

function renderCharts() {
  if (typeof Chart === "undefined") return;
  Chart.defaults.color = "#94a3b8";
  Chart.defaults.borderColor = "rgba(148,163,184,0.14)";

  const palette = ["#8b5cf6", "#06b6d4", "#10b981", "#f59e0b", "#ec4899", "#6366f1", "#14b8a6", "#f43f5e"];

  // 1. Department split
  const deptCounts = {};
  state.executives.forEach((e) => {
    deptCounts[e.department] = (deptCounts[e.department] || 0) + 1;
  });
  const deptEntries = Object.entries(deptCounts).sort((a, b) => b[1] - a[1]);
  new Chart(document.getElementById("chart-departments"), {
    type: "bar",
    data: {
      labels: deptEntries.map((x) => x[0]),
      datasets: [{ label: "Count", data: deptEntries.map((x) => x[1]), backgroundColor: "#8b5cf6" }],
    },
    options: { indexAxis: "y", responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
  });

  // 2. Prior-company pedigree
  const coCounts = {};
  state.executives.forEach((e) => {
    (e.prior_companies || []).forEach((c) => {
      coCounts[c] = (coCounts[c] || 0) + 1;
    });
  });
  const coEntries = Object.entries(coCounts).sort((a, b) => b[1] - a[1]).slice(0, 8);
  new Chart(document.getElementById("chart-companies"), {
    type: "bar",
    data: {
      labels: coEntries.map((x) => x[0]),
      datasets: [{ label: "Alumni", data: coEntries.map((x) => x[1]), backgroundColor: "#06b6d4" }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
  });

  // 3. Education degrees
  const degCounts = { MBA: 0, MS: 0, BS: 0, BA: 0, PhD: 0, JD: 0 };
  state.executives.forEach((e) => {
    const joined = (e.education || []).join(" ");
    Object.keys(degCounts).forEach((deg) => {
      if (new RegExp(`\\b${deg}\\b`, "i").test(joined)) degCounts[deg] += 1;
    });
  });
  const degEntries = Object.entries(degCounts).filter((x) => x[1] > 0);
  new Chart(document.getElementById("chart-education"), {
    type: "doughnut",
    data: {
      labels: degEntries.map((x) => x[0]),
      datasets: [{ data: degEntries.map((x) => x[1]), backgroundColor: palette }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "right" } } },
  });

  // 4. Role Mix & LinkedIn Coverage
  const founders = state.executives.filter((e) => e.is_founder).length;
  const csuiteOnly = state.executives.filter((e) => e.is_c_suite && !e.is_founder).length;
  const boardOnly = state.executives.filter((e) => e.is_board_member && !e.is_c_suite).length;
  const liYes = state.executives.filter((e) => e.linkedin_url).length;
  const liNo = state.executives.length - liYes;
  new Chart(document.getElementById("chart-roles"), {
    type: "bar",
    data: {
      labels: ["Founders", "Non-Founder C-Suite", "External Board", "LinkedIn Published", "LinkedIn Unlisted"],
      datasets: [
        {
          data: [founders, csuiteOnly, boardOnly, liYes, liNo],
          backgroundColor: ["#10b981", "#8b5cf6", "#06b6d4", "#22c55e", "#f59e0b"],
        },
      ],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
  });
}

function renderNetwork() {
  if (typeof d3 === "undefined") return;
  const svgEl = document.getElementById("network-svg");
  const svg = d3.select(svgEl);
  svg.selectAll("*").remove();

  const width = svgEl.clientWidth || 900;
  const height = svgEl.clientHeight || 460;

  const filter = state.networkFilter;
  const nodes = (state.network.nodes || [])
    .filter((n) => filter === "All" || n.node_type === "Company" || n.node_type === filter)
    .map((d) => ({ ...d }));
  const nodeIds = new Set(nodes.map((n) => n.id));
  const links = (state.network.edges || [])
    .filter((e) => nodeIds.has(e.source) && nodeIds.has(e.target))
    .map((d) => ({ ...d }));

  const colorMap = {
    Company: "#8b5cf6",
    Founder: "#10b981",
    Investor: "#f59e0b",
    Acquisition: "#06b6d4",
    Partner: "#ec4899",
  };

  const tooltip = document.getElementById("network-tooltip");

  const sim = d3
    .forceSimulation(nodes)
    .force("link", d3.forceLink(links).id((d) => d.id).distance(115))
    .force("charge", d3.forceManyBody().strength(-240))
    .force("center", d3.forceCenter(width / 2, height / 2))
    .force("collide", d3.forceCollide(26));

  const link = svg
    .append("g")
    .attr("stroke", "rgba(148,163,184,0.3)")
    .attr("stroke-width", 1.3)
    .selectAll("line")
    .data(links)
    .join("line");

  const node = svg
    .append("g")
    .selectAll("g")
    .data(nodes)
    .join("g")
    .style("cursor", "grab")
    .call(
      d3
        .drag()
        .on("start", (event, d) => {
          if (!event.active) sim.alphaTarget(0.3).restart();
          d.fx = d.x;
          d.fy = d.y;
        })
        .on("drag", (event, d) => {
          d.fx = event.x;
          d.fy = event.y;
        })
        .on("end", (event, d) => {
          if (!event.active) sim.alphaTarget(0);
          d.fx = null;
          d.fy = null;
        })
    );

  node
    .append("circle")
    .attr("r", (d) => (d.node_type === "Company" ? 20 : 11))
    .attr("fill", (d) => colorMap[d.node_type] || "#94a3b8")
    .attr("stroke", "#0b0d14")
    .attr("stroke-width", 2);

  node
    .append("text")
    .text((d) => d.label)
    .attr("x", 14)
    .attr("y", 4)
    .attr("fill", "#e2e8f0")
    .attr("font-size", (d) => (d.node_type === "Company" ? "13px" : "11px"))
    .attr("font-weight", (d) => (d.node_type === "Company" ? "700" : "500"));

  node
    .on("mouseenter", (event, d) => {
      tooltip.classList.remove("hidden");
      tooltip.innerHTML = `
        <strong>${esc(d.label)}</strong> <span class="badge">${esc(d.node_type)}</span><br />
        ${d.date ? `<small>Date: ${esc(d.date)}</small><br />` : ""}
        <small>${esc(d.subtitle || "")}</small>
      `;
    })
    .on("mousemove", (event) => {
      const rect = svgEl.getBoundingClientRect();
      tooltip.style.left = `${Math.min(rect.width - 220, event.clientX - rect.left + 14)}px`;
      tooltip.style.top = `${Math.max(8, event.clientY - rect.top - 10)}px`;
    })
    .on("mouseleave", () => tooltip.classList.add("hidden"));

  sim.on("tick", () => {
    link
      .attr("x1", (d) => d.source.x)
      .attr("y1", (d) => d.source.y)
      .attr("x2", (d) => d.target.x)
      .attr("y2", (d) => d.target.y);
    node.attr("transform", (d) => `translate(${Math.max(20, Math.min(width - 90, d.x))},${Math.max(20, Math.min(height - 20, d.y))})`);
  });
}

function setupOfficesRegions() {
  const chips = document.getElementById("region-chips");
  const regions = [...new Set(state.locations.map((l) => l.region))];
  regions.forEach((r) => {
    const btn = document.createElement("button");
    btn.className = "chip";
    btn.type = "button";
    btn.dataset.region = r;
    btn.textContent = r;
    chips.appendChild(btn);
  });

  chips.addEventListener("click", (ev) => {
    const btn = ev.target.closest("button[data-region]");
    if (!btn) return;
    state.regionFilter = btn.dataset.region;
    chips.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === btn));
    renderOffices();
  });
}

function renderOffices() {
  const filtered = state.locations.filter(
    (l) => state.regionFilter === "All" || l.region === state.regionFilter
  );

  const listEl = document.getElementById("offices-list");
  listEl.innerHTML = filtered
    .map(
      (o) => `
      <div class="office-item" data-city="${esc(o.city)}">
        <strong>
          <span>${esc(o.city)}${o.country ? `, ${esc(o.country)}` : ""}</span>
          ${o.is_hq ? `<span class="badge badge-purple">${esc(o.hq_label || "HQ")}</span>` : `<span class="badge">${esc(o.region)}</span>`}
        </strong>
        <small>${esc(o.address)}</small>
      </div>`
    )
    .join("");

  if (typeof L === "undefined") return;

  if (!state.map) {
    state.map = L.map("offices-map", { scrollWheelZoom: false }).setView([25, 10], 2);
    L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
      attribution: "&copy; OpenStreetMap &copy; CARTO",
      maxZoom: 18,
    }).addTo(state.map);
  }

  state.markers.forEach((m) => m.remove());
  state.markers = [];

  const markerByCity = {};
  filtered.forEach((o) => {
    if (!o.lat && !o.lon) return;
    const marker = L.circleMarker([o.lat, o.lon], {
      radius: o.is_hq ? 8 : 5,
      color: o.is_hq ? "#a78bfa" : "#06b6d4",
      fillColor: o.is_hq ? "#8b5cf6" : "#22d3ee",
      fillOpacity: 0.85,
      weight: 2,
    })
      .addTo(state.map)
      .bindPopup(
        `<strong>${esc(o.city)}</strong>${o.is_hq ? ` (${esc(o.hq_label)})` : ""}<br />${esc(o.address)}<br /><a href="${esc(o.maps_url)}" target="_blank" rel="noopener noreferrer">Google Maps &nearr;</a>`
      );
    state.markers.push(marker);
    markerByCity[o.city] = marker;
  });

  listEl.querySelectorAll(".office-item").forEach((item) => {
    item.addEventListener("click", () => {
      const m = markerByCity[item.dataset.city];
      if (m && state.map) {
        state.map.setView(m.getLatLng(), 6, { animate: true });
        m.openPopup();
      }
    });
  });
}

function renderSecFilings() {
  const list = state.secFilings.filter(
    (f) => state.secFormFilter === "All" || f.form === state.secFormFilter
  );
  const tbody = document.getElementById("sec-tbody");
  tbody.innerHTML = list
    .map(
      (f) => `
      <tr>
        <td><span class="badge ${f.form === "10-K" ? "badge-purple" : f.form === "10-Q" ? "badge-cyan" : f.form === "DEF 14A" ? "badge-green" : ""}">${esc(f.form)}</span></td>
        <td class="mono">${esc(f.filing_date)}</td>
        <td class="mono">${esc(f.report_date || "--")}</td>
        <td class="mono">${esc(f.accession_number)}</td>
        <td><a href="${esc(f.url)}" target="_blank" rel="noopener noreferrer">${esc(f.primary_document || "View Filing")} &nearr;</a></td>
      </tr>`
    )
    .join("");
}

function renderInsights() {
  document.getElementById("insights-grid").innerHTML = (state.insights || [])
    .map(
      (ins) => `
      <article class="insight-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <span class="badge badge-purple">${esc(ins.category)}</span>
          <span class="badge badge-green" title="Sources: ${esc((ins.sources || []).join(", "))}">
            Grounded in ${esc(ins.grounded_sources)} sources
          </span>
        </div>
        <h3>${esc(ins.title)}</h3>
        <p>${esc(ins.takeaway)}</p>
      </article>`
    )
    .join("");
}

function renderDataQuality() {
  const dq = state.dataQuality || { issues: [] };
  const summary = document.getElementById("dq-summary");
  summary.innerHTML = `
    <div class="dq-stat"><small>Enrichment Engine</small><strong>${esc(dq.enrichment_engine || "rules")}</strong></div>
    <div class="dq-stat"><small>LinkedIn Coverage</small><strong>${esc(dq.linkedin_coverage)} / ${esc(dq.total_executives)}</strong></div>
    <div class="dq-stat"><small>Audit Items Logged</small><strong>${esc((dq.issues || []).length)}</strong></div>
    <div class="dq-stat"><small>Last Refreshed</small><strong style="font-size:0.9rem;">${esc(fmtTime(dq.last_refreshed))}</strong></div>
  `;

  document.getElementById("dq-tbody").innerHTML = (dq.issues || [])
    .map(
      (item) => `
      <tr>
        <td><span class="badge ${item.severity === "warning" ? "badge-amber" : "badge-cyan"}">${esc(item.severity)}</span></td>
        <td><strong>${esc(item.entity_name)}</strong></td>
        <td class="mono">${esc(item.field)}</td>
        <td>${esc(item.issue)}</td>
        <td><a href="${esc(item.source_url)}" target="_blank" rel="noopener noreferrer">Source &nearr;</a></td>
      </tr>`
    )
    .join("");
}

function bindEvents() {
  document.getElementById("exec-search").addEventListener("input", (ev) => {
    state.searchQuery = ev.target.value;
    renderExecutives();
  });

  document.getElementById("dept-filter").addEventListener("change", (ev) => {
    state.deptFilter = ev.target.value;
    renderExecutives();
  });

  document.getElementById("exec-sort").addEventListener("change", (ev) => {
    state.sortBy = ev.target.value;
    renderExecutives();
  });

  document.getElementById("role-chips").addEventListener("click", (ev) => {
    const btn = ev.target.closest("button[data-role]");
    if (!btn) return;
    state.roleFilter = btn.dataset.role;
    document.querySelectorAll("#role-chips .chip").forEach((c) => c.classList.toggle("active", c === btn));
    renderExecutives();
  });

  document.getElementById("network-chips").addEventListener("click", (ev) => {
    const btn = ev.target.closest("button[data-ntype]");
    if (!btn) return;
    state.networkFilter = btn.dataset.ntype;
    document.querySelectorAll("#network-chips .chip").forEach((c) => c.classList.toggle("active", c === btn));
    renderNetwork();
  });

  document.getElementById("sec-chips").addEventListener("click", (ev) => {
    const btn = ev.target.closest("button[data-form]");
    if (!btn) return;
    state.secFormFilter = btn.dataset.form;
    document.querySelectorAll("#sec-chips .chip").forEach((c) => c.classList.toggle("active", c === btn));
    renderSecFilings();
  });
}

async function init() {
  try {
    const [
      company,
      executives,
      locations,
      network,
      secFilings,
      insights,
      dataQuality,
      leadershipChanges,
      fetchManifest,
    ] = await Promise.all([
      loadJson("./data/company.json"),
      loadJson("./data/executives.json"),
      loadJson("./data/locations.json"),
      loadJson("./data/network.json"),
      loadJson("./data/sec_filings.json"),
      loadJson("./data/insights.json"),
      loadJson("./data/data_quality.json"),
      loadJson("./data/leadership_changes.json"),
      loadJson("./data/fetch_manifest.json"),
    ]);

    state.company = company;
    state.executives = executives;
    state.locations = locations;
    state.network = network;
    state.secFilings = secFilings;
    state.insights = insights;
    state.dataQuality = dataQuality;
    state.leadershipChanges = leadershipChanges;
    state.fetchManifest = fetchManifest;

    renderHeader();
    renderKPIs();
    renderAutomation();
    renderCEOHero();
    populateDeptDropdown();
    renderExecutives();
    setupModal();
    renderOrgTree();
    renderCharts();
    renderNetwork();
    setupOfficesRegions();
    renderOffices();
    renderSecFilings();
    renderInsights();
    renderDataQuality();
    bindEvents();
  } catch (err) {
    console.error(err);
    document.querySelector("main").innerHTML = `
      <section class="panel">
        <h2>Dashboard Data Load Error</h2>
        <p class="muted-sm">Serve <code>web/</code> over HTTP (e.g., <code>python -m http.server 8000 --directory web</code>) and ensure <code>python run_pipeline.py</code> has generated <code>web/data/*.json</code>.</p>
        <pre class="mono">${esc(err.message)}</pre>
      </section>
    `;
  }
}

init();
