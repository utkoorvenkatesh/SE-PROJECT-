// FinCycle front end: hash routes, live agent status by polling, no framework.
const $ = (s) => document.querySelector(s);
const AGENTS = [["A", "Analyst", "Follow-ups, retrieval, requirements"], ["U", "Auditor", "Controls, risks, traceability"], ["P", "Planner", "SDLC ranking and workflow"]];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const short = (name) => name.replace(/^Approved (.*?) knowledge — /, "$1 ");
const av = (letter, state) => `<div class="av" data-s="${state}"><span class="ring"></span><span class="core">${letter}</span></div>`;
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
let timers = [];
const stopTimers = () => { timers.forEach(clearInterval); timers = []; };

async function api(path, options = {}) {
  const res = await fetch(path, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`);
  return body;
}
const post = (path, data) => api(path, data instanceof FormData ? { method: "POST", body: data } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data || {}) });

// ---------- shared chrome ----------
function setAgents(states = {}) {
  $("#mini").innerHTML = AGENTS.map(([l, n]) => av(l, states[n] || "idle")).join("");
  AGENTS.forEach(([l, n]) => {
    const box = document.getElementById("av-" + n), st = document.getElementById("st-" + n);
    if (box) box.innerHTML = av(l, states[n] || "idle");
    if (st) st.textContent = states[n] || "idle";
  });
}
async function refreshPill() {
  try {
    const s = await api("/api/status");
    const label = { online: "Groq online", fallback: "Fallback model", "evidence-only": "Evidence-only", offline: "Groq offline" }[s.mode] || s.mode;
    const cls = s.mode === "online" ? "" : s.mode === "offline" ? "off" : "warn";
    $("#pill").innerHTML = `<span class="dot ${cls}"></span><span class="mono">${esc(label)}${s.last_latency_ms ? " · " + (s.last_latency_ms / 1000).toFixed(1) + " s" : ""}</span>`;
    $("#pill").title = s.models.length ? "Chain: " + s.models.join(" > ") + " > evidence-only" : "No LLM key: evidence-only drafts";
    $("#chain").textContent = s.models.length ? `${s.models.join(", then ")}, then evidence-only mode.` : "No key set, so drafts come straight from the evidence.";
  } catch { $("#pill").innerHTML = '<span class="dot off"></span><span class="mono">Server offline</span>'; }
}
$("#theme").onclick = () => { const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = t; store.set("theme", t); };
function stepper() { document.querySelectorAll(".stp").forEach((e) => { const n = +e.dataset.n; e.innerHTML = ["Brief", "Follow-ups", "Analysis", "Result"].map((t, i) => `<span class="${i + 1 === n ? "on" : i + 1 < n ? "ok" : ""}">${i + 1} ${t}</span>`).join(""); }); }

// Countdown for the current LLM call and any rate-limit wait, from the last poll.
function clock(status, clockEl, bannerEl) {
  const t0 = Date.now(), left = (s) => Math.max(0, Math.ceil(s - (Date.now() - t0) / 1000));
  const draw = () => {
    clockEl.textContent = status.deadline_in != null ? `${status.model} · timeout in ${left(status.deadline_in)} s` : "";
    const r = status.rate_limit;
    bannerEl.classList.toggle("on", !!r); bannerEl.classList.add("warn");
    if (r) bannerEl.textContent = left(r.retry_in) ? `Groq rate limit on ${r.model}. Retrying in ${left(r.retry_in)} s.` : `Groq rate limit on ${r.model}. Switching model.`;
  };
  draw();
  return draw;
}

// ---------- pages ----------
async function home() {
  if ($("#tpls").dataset.ok) return;
  const samples = await api("/api/samples");
  $("#tpls").dataset.ok = 1;
  $("#tpls").innerHTML = samples.map((s, i) => `<div class="tpl"><div><b>${esc(s.title)}</b><small>${esc(s.tagline)}</small></div><button class="btn g" type="button" data-i="${i}">Use</button></div>`).join("");
  $("#tpls").onclick = (e) => {
    const s = samples[e.target.dataset.i]; if (!s) return;
    Object.entries(s.form).forEach(([k, v]) => { $("#" + k).value = v; });
    $("#functionality").focus();
  };
}
$("#brief").onsubmit = async (e) => {
  e.preventDefault();
  const form = e.target;
  if (!form.reportValidity()) return;
  $("#go").disabled = true; $("#formErr").textContent = "";
  try {
    const { project_id } = await post("/api/projects", new FormData(form));
    location.hash = "#ask/" + project_id;
  } catch (err) { $("#formErr").textContent = err.message; }
  $("#go").disabled = false;
};

async function ask(id) {
  stepper();
  $("#q").textContent = ""; $("#qn").textContent = ""; $("#ans").value = ""; $("#askBanner").className = "banner";
  const answers = [];
  let qs = [], i = 0;
  const setAnalyst = (state) => { $("#askAv").innerHTML = av("A", state); $("#askSt").textContent = "Analyst · " + state; setAgents({ Analyst: state }); };
  const show = () => {
    if (i >= qs.length) return finish();
    setAnalyst("speaking");
    $("#q").textContent = qs[i].question;
    $("#qn").textContent = `Question ${i + 1} of ${qs.length}`;
    $("#ans").value = ""; $("#ans").focus();
    setTimeout(() => location.hash.startsWith("#ask/") && setAnalyst("listening"), 1200);
  };
  const finish = async () => {
    $("#send").disabled = $("#skipAll").disabled = true;
    try { await post(`/api/projects/${id}/answers`, { answers }); location.hash = "#run/" + id; }
    catch (err) { $("#askBanner").className = "banner bad on"; $("#askBanner").textContent = err.message; }
    $("#send").disabled = $("#skipAll").disabled = false;
  };
  $("#ansForm").onsubmit = (e) => { e.preventDefault(); answers[i] = $("#ans").value.trim(); i++; show(); };
  $("#skipQ").onclick = () => { answers[i] = ""; i++; show(); };
  $("#skipAll").onclick = () => finish();

  const project = await api(`/api/projects/${id}`);
  if (project.followups.length) { qs = project.followups; return show(); }
  // Analyst is thinking: poll its live status while the questions request runs.
  setAnalyst("working");
  $("#q").innerHTML = '<div class="skel" style="width:28ch"></div><div class="skel" style="width:20ch"></div>';
  $("#qn").textContent = "Reading your brief";
  let draw = () => {};
  timers.push(setInterval(async () => { try { draw = clock(await api(`/api/projects/${id}/status`), $("#askClock"), $("#askBanner")); } catch {} }, 700));
  timers.push(setInterval(() => draw(), 250));
  try { qs = await post(`/api/projects/${id}/questions`); }
  catch (err) { $("#q").textContent = err.message; return; }
  finally { stopTimers(); $("#askClock").textContent = ""; $("#askBanner").classList.remove("on"); }
  show();
}

async function run(id) {
  stepper();
  $("#ags").innerHTML = AGENTS.map(([, n, d]) => `<div><div class="ag"><span id="av-${n}"></span><div><b>${n}</b><small>${d}</small><span class="st" id="st-${n}"></span></div></div><div class="log" id="log-${n}" aria-live="polite"></div></div>`).join("");
  ["#errBanner", "#noticeBanner", "#rateBanner", "#doneBanner"].forEach((b) => $(b).classList.remove("on"));
  setAgents({});
  let draw = () => {};
  const poll = async () => {
    let s;
    try { s = await api(`/api/projects/${id}/status`); } catch (err) { return fail(err.message); }
    setAgents(s.agents);
    AGENTS.forEach(([, n]) => { $("#log-" + n).innerHTML = (s.logs?.[n] || []).map((l) => `<div>${esc(l)}</div>`).join(""); });
    draw = clock(s, $("#runClock"), $("#rateBanner"));
    $("#runElapsed").textContent = s.elapsed != null ? `elapsed ${s.elapsed} s` : "";
    $("#noticeBanner").classList.toggle("on", !!s.notice); $("#noticeBanner").textContent = s.notice || "";
    if (s.state === "done") {  // keep finished agents and logs on screen briefly before opening the result
      stopTimers();
      const open = () => location.hash === "#run/" + id && (location.hash = "#results/" + id);
      $("#doneBanner").classList.add("on"); $("#openNow").onclick = open;
      setTimeout(open, 3000);
    }
    else if (s.state === "error") fail(s.error);
    else if (!s.live) fail("The run was interrupted (server restarted).");
  };
  const fail = (msg) => {
    stopTimers();
    $("#errBanner").classList.add("on");
    $("#errBanner").innerHTML = `${esc(msg)} <button class="btn g" id="retry">Retry</button>`;
    $("#retry").onclick = async () => {
      const p = await api(`/api/projects/${id}`);
      try { await post(`/api/projects/${id}/answers`, { answers: p.followups.map((f) => f.answer) }); run(id); } catch (err) { $("#errBanner").firstChild.textContent = err.message + " "; }
    };
  };
  timers.push(setInterval(poll, 700));
  timers.push(setInterval(() => draw(), 250));
  poll();
}

async function results(id) {
  id = id || store.get("last");
  $("#resEmpty").hidden = !!id; $("#res").hidden = !id;
  if (!id) return;
  let p;
  try { p = await api(`/api/projects/${id}`); } catch { $("#resEmpty").hidden = false; $("#res").hidden = true; return; }
  if (!p.sdlc) {  // still running: show live status instead of asking the questions again
    const s = await api(`/api/projects/${id}/status`).catch(() => ({}));
    location.hash = (s.live && s.state === "running" ? "#run/" : "#ask/") + id;
    return;
  }
  store.set("last", id);
  setAgents({});
  const s = p.sdlc, top = s.options[0].score || 1;
  $("#resMeta").textContent = [p.form.functionality, p.id, p.run?.total && `answered in ${p.run.total} s`, p.run?.mode].filter(Boolean).join(" · ");
  $("#resTitle").textContent = `${s.recommended_sdlc}, ranked first of nine.`;
  $("#resWhy").textContent = s.justification;
  $("#exportJson").href = `/api/projects/${id}/export`;
  const approved = p.approvals.some((a) => a.subject_type === "SDLC" && a.decision === "Approved");
  $("#approveSdlc").textContent = approved ? "SDLC approved" : "Approve SDLC";
  $("#approveSdlc").classList.toggle("ok", approved);
  $("#approveSdlc").style.pointerEvents = approved ? "none" : "";
  $("#approveSdlc").onclick = async () => { const f = new FormData(); f.append("status", "Approved"); await post(`/api/projects/${id}/sdlc/approval`, f); results(id); };
  $("#bars").innerHTML = s.options.map((o, i) => `<div class="b ${i ? "" : "top"}" title="${esc(o.suitability)}"><span>${esc(o.name)}</span><div class="tr"><i style="width:${Math.round((o.score / top) * 100)}%"></i></div><span class="mono">${o.score}</span></div>`).join("");
  $("#factors").innerHTML = "<tr><th>Factor</th><th>Score</th><th>Why</th></tr>" + s.factors.map((f) => `<tr><td>${esc(f.name)}</td><td class="mono">${f.score}/5 ${esc(f.value)}</td><td>${esc(f.rationale)}</td></tr>`).join("");
  const e = p.evaluation || {}, pct = (v) => Math.round((v || 0) * 100) + "%";
  $("#metrics").innerHTML = [["Cited", pct(e.citation_coverage)], ["Mapped to controls", pct(e.control_coverage)], ["Measurable", pct(e.measurable_acceptance_coverage)], ["Reviewed", pct(e.human_review_coverage)]].map(([k, v]) => `<div><b>${v}</b><span>${k}</span></div>`).join("");
  const chipCls = { Approved: "hi", Rejected: "bad" };
  $("#reqs").innerHTML = p.requirements.map((r) => `<div class="req" data-id="${r.id}">
      <div class="reqhead"><b>${r.id}</b><span class="chip ${chipCls[r.approval_status] || "n"}">${esc(r.approval_status)}</span><span class="hint mono">${esc(r.priority)} · risk ${esc(r.risk_level)} · confidence ${r.confidence.toFixed(2)}</span></div>
      <p class="stmt">${esc(r.statement)}</p>
      <div class="cite">${r.evidence.map((ev) => ev.source_url ? `<a href="${esc(ev.source_url)}" target="_blank" rel="noopener">${esc(short(ev.document_name))}</a>` : esc(ev.document_name)).join(", ")}</div>
      <div class="cite">${esc(r.categories.join(", "))}</div>
      ${r.acceptance_criteria.length ? `<div class="test"><b>Test:</b> ${esc(r.acceptance_criteria[0])}</div>` : ""}
      <div class="acts noprint"><button class="btn sm" data-a="Approved">Approve</button><button class="btn g" data-a="edit">Edit</button><button class="btn g" data-a="Needs review">Return</button><button class="btn g d" data-a="Rejected">Reject</button></div></div>`).join("");
  $("#reqs").onclick = async (ev) => {
    const a = ev.target.dataset.a, box = ev.target.closest(".req"); if (!a) return;
    if (a === "edit") {
      if (box.querySelector("textarea")) return;
      box.querySelector(".stmt").insertAdjacentHTML("afterend", `<textarea maxlength="500">${esc(box.querySelector(".stmt").textContent)}</textarea>`);
      ev.target.textContent = "Save"; ev.target.dataset.a = "save"; return;
    }
    const f = new FormData(); f.append("status", a === "save" ? "Needs review" : a);
    if (a === "save") f.append("statement", box.querySelector("textarea").value);
    await post(`/api/projects/${id}/requirements/${box.dataset.id}/review`, f);
    results(id);
  };
  $("#phases").innerHTML = s.workflow.map((w, i) => `<div class="ph"><em>${i + 1} · ${esc(w.phase)}</em><ul>${w.activities.map((x) => `<li>${esc(x)}</li>`).join("")}</ul><p>${esc(w.roles.join(", "))}</p><div class="gate">Gate: ${esc(w.gate)}</div></div>`).join("");
}

async function projects() {
  const list = await api("/api/projects");
  $("#plist").innerHTML = list.length ? list.map((p) => `<div class="proj" data-id="${p.id}"><div><b>${esc(p.title)}</b><div class="hint mono">${p.id} · ${new Date(p.created_at).toLocaleString()}</div></div>
      <span>${p.sdlc ? `<span class="chip">${esc(p.sdlc)} ${p.score}</span>` : '<span class="chip n">Not run</span>'}</span><span><span class="chip n">${p.approved ? "Approved" : "Needs review"}</span></span>
      <span class="mono hint">${p.requirements} requirements</span>
      <div class="acts"><button class="btn g" data-a="open">Open</button><button class="btn g" data-a="reset">Reset</button><button class="btn g d" data-a="delete">Delete</button></div></div>`).join("")
    : '<div class="empty" style="margin:12px 0">No projects yet. Start from the Home page or pick a template project.</div>';
  $("#plist").onclick = async (e) => {
    const a = e.target.dataset.a, id = e.target.closest(".proj")?.dataset.id; if (!a) return;
    if (a === "open") return (location.hash = "#results/" + id);
    if (!confirm(a === "delete" ? "Delete this project? This cannot be undone." : "Reset this project? Answers and results are cleared, the brief is kept.")) return;
    try { a === "delete" ? await api(`/api/projects/${id}`, { method: "DELETE" }) : await post(`/api/projects/${id}/reset`); } catch (err) { alert(err.message); }
    if (a === "delete" && store.get("last") === id) store.set("last", "");
    projects();
  };
}

async function about() {
  if ($("#sources").dataset.ok) return;
  // Inline the SVGs (our own static files) so their CSS variables follow the light/dark theme.
  document.querySelectorAll(".diagram").forEach(async (el) => { el.innerHTML = await (await fetch(`/static/diagrams/${el.dataset.svg}.svg`)).text(); });
  const kb = await api("/api/knowledge-base");
  $("#sources").dataset.ok = 1;
  $("#sources").innerHTML = "<tr><th>Source</th><th>Authority</th><th>Date</th><th>Scope</th></tr>" + kb.map((s) => `<tr><td><a href="${esc(s.source_url)}" target="_blank" rel="noopener">${esc(short(s.name))}</a></td><td>${esc(s.authority)}</td><td class="mono">${esc(s.effective_date)}</td><td>${esc(s.scope)}</td></tr>`).join("");
}

// ---------- router ----------
const pages = { home, ask, run, results, projects, about };
function route() {
  stopTimers();
  const [name, id] = (location.hash.slice(1) || "home").split("/");
  const page = pages[name] ? name : "home";
  document.querySelectorAll(".page").forEach((e) => e.classList.toggle("on", e.id === page));
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("on", a.dataset.p === page));
  if (id) store.set("last", id);
  setAgents({});
  scrollTo(0, 0);
  pages[page](id).catch((err) => console.error(err));
}
addEventListener("hashchange", route);
route();
refreshPill();
setInterval(refreshPill, 15000);
