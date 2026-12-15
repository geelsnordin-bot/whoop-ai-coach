// My WHOOP AI Coach – dashboard (vanilla JS, no build step)
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const state = { status: null, date: null, range: 30, charts: {} };
const ZONE = { green: "good", yellow: "warn", red: "bad" };
const ZONE_LABEL = { green: "Green", yellow: "Yellow", red: "Red" };
const WD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

async function api(path, opts = {}) {
  let res;
  try {
    res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...opts,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    throw new Error("No connection to the app. Check your internet and try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : data.detail;
    throw new Error(detail || `Error ${res.status}`);
  }
  return data;
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), 3500);
}

const fmtSleep = (h) => {
  if (h == null) return "–";
  const m = Math.round(h * 60);
  return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`;
};
const fmtDate = (iso, opts = { weekday: "short", day: "numeric", month: "short" }) =>
  new Date(iso + "T12:00:00").toLocaleDateString("en-GB", opts);
const addDays = (iso, n) => {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
};
const zoneOf = (r) => (r == null ? null : r >= 67 ? "green" : r >= 34 ? "yellow" : "red");
const typeLabel = (t) => (t === "gym (heavy)" ? "gym+" : t === "gym+cardio" ? "gym·run" : t === "free" ? "–" : t);
const typeClass = (t) => (t === "gym+cardio" ? "t-combo" : "t-" + String(t).split(" ")[0]);

// ---------- tabs ----------
function showTab() {
  let [name, query] = (location.hash.slice(1) || "today").split("?");
  if (name === "workouts") name = "log";   // old link
  const tab = $("#tab-" + name) ? name : "today";
  $$(".tab").forEach((s) => (s.hidden = s.id !== "tab-" + tab));
  $$(".tabs a").forEach((a) => a.classList.toggle("on", a.dataset.tab === tab));
  const params = new URLSearchParams(query || "");
  if (params.get("whoop_error")) toast("WHOOP: " + params.get("whoop_error"));
  if (params.get("synced")) toast("WHOOP data synced");
  if (tab === "today") loadDay();
  if (tab === "trends") loadTrends();
  if (tab === "log") loadLog();
  if (tab === "history") loadHistory();
  if (tab === "plans") loadPlans();
  if (tab === "settings") loadSettings();
}

// ---------- status ----------
// The version of this script, from "?v=..." in its URL. If the server has a newer one (after a
// deploy) and the page was left open, reload once so the new screens show up.
const LOADED_VERSION = new URL(document.currentScript?.src || location.href).searchParams.get("v");

function reloadIfNewVersion() {
  const latest = state.status && state.status.asset_version;
  if (!latest || !LOADED_VERSION || latest === LOADED_VERSION) return;
  if (sessionStorage.getItem("reloaded-for") === latest) return;
  sessionStorage.setItem("reloaded-for", latest);
  location.reload();
}

async function loadStatus() {
  state.status = await api("/api/status");
  reloadIfNewVersion();
  const b = $("#mode-badge");
  b.textContent = state.status.mode === "whoop" ? "WHOOP synced" : "Demo data";
  b.classList.toggle("live", state.status.mode === "whoop");
  $("#sched-label").textContent = state.status.season === "offseason" ? "· training week" : "· rugby schedule";
  if (!state.date) state.date = state.status.latest_date || state.status.today;
}

// ---------- today ----------
async function loadDay() {
  const date = state.date;
  $("#day-picker").value = date;
  $("#next-day").disabled = date >= lastDay();
  $("#day-picker").max = lastDay();
  $("#past-banner").hidden = date >= state.status.today;
  $("#past-text").textContent = `Past day: what you add is saved on ${fmtDate(date)}.`;
  const d = await api("/api/day/" + date);
  const day = d.day;
  const isLatest = date === state.status.latest_date;
  $("#day-title").textContent = fmtDate(date, { weekday: "long", day: "numeric", month: "long" });
  const sub = [];
  if (date === state.status.today) sub.push("today");
  else if (isLatest) sub.push("latest WHOOP data");
  if (day.yesterday.type === "match") sub.push("day after match");
  else if (day.type !== "rest") sub.push(typeLabel(day.type) + " day");
  $("#day-sub").textContent = sub.join(" · ");

  const z = day.zone;
  $("#v-recovery").textContent = day.recovery ?? "–";
  $("#kpi-recovery").className = "kpi kpi-hero " + (ZONE[z] || "");
  const chip = $("#zone-chip");
  chip.className = "chip " + (ZONE[z] || "");
  chip.textContent = z ? ZONE_LABEL[z] : "no data";
  $("#v-strain").textContent = day.yesterday.strain ?? "–";
  $("#l-strain").textContent = day.yesterday.type === "match" ? "Match strain" : "Strain yesterday";
  $("#v-sleep").textContent = fmtSleep(day.sleep_hours);
  const dh = day.hrv_vs_baseline;
  $("#v-hrv").textContent = dh == null ? "–" : (dh > 0 ? "+" : dh < 0 ? "−" : "") + Math.abs(Math.round(dh)) + " ms";
  const base = day.baseline_14d;
  $("#baseline-line").textContent =
    base.recovery != null ? `14-day average: recovery ${Math.round(base.recovery)}% · HRV ${Math.round(base.hrv)} ms · sleep ${fmtSleep(base.sleep_hours)}` : "";

  $("#week-past").innerHTML = d.week
    .map((w) => {
      const zz = ZONE[zoneOf(w.recovery)];
      return `<div class="wd clickable ${w.date === date ? "sel" : ""}" data-date="${w.date}" title="${esc(w.date)}">
        <b>${w.weekday}</b><span class="t ${typeClass(w.type)}">${esc(typeLabel(w.type))}</span>
        <span class="r">${w.recovery != null ? `<i class="rdot ${zz}"></i>${w.recovery}` : "–"}</span>${targetBadge(w.target)}</div>`;
    })
    .join("");
  $$("#week-past .wd").forEach((el) => (el.onclick = () => setDate(el.dataset.date)));
  $("#week-next").innerHTML = d.upcoming
    .map((u) => `<div class="wd"><b>${u.weekday}</b><span class="t ${typeClass(u.fixed)}">${esc(typeLabel(u.fixed))}</span>
      <span class="r">${fmtDate(u.date, { day: "numeric" })}</span>
      <input class="tgt" type="number" inputmode="numeric" min="1" max="100" placeholder="–"
        aria-label="Recovery target ${esc(u.date)}" data-date="${esc(u.date)}" value="${u.target_recovery ?? ""}"></div>`)
    .join("");
  $$("#week-next .tgt").forEach((el) => (el.onchange = async () => {
    const v = el.value.trim();
    const n = v === "" ? null : Math.round(+v);
    if (n != null && !(n >= 1 && n <= 100)) { toast("Target must be 1–100%"); return; }
    await api(`/api/targets/${el.dataset.date}`, { method: "PUT", body: { recovery: n } });
    toast(n == null ? "Target removed" : `Target ${fmtDate(el.dataset.date)}: ${n}% recovery`);
  }));

  renderPlan(d.plan, d.data_gaps);
  loadLimit();
  loadFood();
  loadTraining();
  renderSimilar(d.similar_days);
  renderHardDays(d.after_hard_days);
  $("#day-note").value = day.note || "";
  if (state.scrollTo) {
    $(state.scrollTo).scrollIntoView({ block: "start" });
    state.scrollTo = null;
  }
}

function targetBadge(t) {
  if (!t) return "";
  const cls = t.met == null ? "" : t.met ? "hit" : "miss";
  const word = t.met == null ? "goal" : t.met ? "goal met" : "goal missed";
  return `<span class="tg ${cls}" title="Recovery goal ${t.target}% (${word})">≥${t.target}</span>`;
}

// The last day I can open: today (to log it), or the latest WHOOP day if that is later.
const lastDay = () => [state.status.today, state.status.latest_date].filter(Boolean).sort().pop();

function setDate(date) {
  if (date > lastDay()) return;
  state.date = date;
  loadDay();
}

function renderSimilar(sims) {
  if (!sims.length) {
    $("#similar").innerHTML = `<p class="muted small">Not enough history to compare this day yet.</p>`;
    return;
  }
  $("#similar").innerHTML = `<div class="table-wrap"><table>
    <tr><th>Day</th><th>Rec.</th><th>Then did</th><th>Next morning</th><th>Day after</th></tr>
    ${sims
      .map((s) => `<tr><td>${fmtDate(s.date, { day: "numeric", month: "short" })}
        <div class="muted small">after <span class="${typeClass(s.yesterday_type)}">${esc(typeLabel(s.yesterday_type))}</span> ${s.yesterday_strain}</div></td>
        <td>${s.recovery}%</td>
        <td><span class="${typeClass(s.what_i_did)}">${esc(typeLabel(s.what_i_did))}</span></td>
        <td>${recCell(s.next_day_recovery)} <span class="muted small ${typeClass(s.next_day_type)}">${esc(typeLabel(s.next_day_type))}</span></td>
        <td>${recCell(s.recovery_2_days_later)}</td></tr>`)
      .join("")}
  </table></div><p class="muted small">gym+ = heavy gym (day strain ≥ 13).</p>`;
}

const recCell = (r) => (r == null ? "–" : `<i class="rdot ${ZONE[zoneOf(r)]}"></i>${Math.round(r)}%`);

function renderHardDays(h) {
  const block = (title, g) =>
    `<h3 class="small">${title}</h3><div class="table-wrap"><table><tr><th>I did</th><th>Times</th><th>Recovery next morning</th><th>Red</th></tr>
    ${Object.entries(g)
      .map(([k, v]) => `<tr><td class="${typeClass(k)}">${esc(typeLabel(k))}</td><td>${v.times}</td><td>${recCell(v.avg_recovery_next_morning)} avg
        <div class="muted small">${v.mornings.map((m) => `${fmtDate(m.date, { day: "numeric", month: "short" })}: ${Math.round(m.recovery)}%`).join(" · ")}</div></td><td>${v.red_mornings}</td></tr>`)
      .join("")}</table></div>`;
  $("#hard-days").innerHTML =
    `<p class="muted small">Your last ${h.hard_days_counted} days with day strain ≥ 17 (from WHOOP). For each one: what you did
      1 and 2 days later (from your tagged sessions) and your WHOOP recovery the morning after that.</p>` +
    (h.hard_days_counted < 5 ? `<p class="gaps small">Only ${h.hard_days_counted} hard day(s) so far: too few to draw conclusions. This gets more useful as you log more weeks.</p>` : "") +
    block("1 day after", h["1_day_after"]) + block("2 days after", h["2_days_after"]);
}

function renderPlan(plan, gaps) {
  const body = $("#coach-body");
  $("#ask-coach").textContent = plan ? "New plan" : "Make my plan";
  if (!plan) {
    body.className = "muted";
    body.innerHTML = "Fill in the recovery you want tomorrow and when you sleep, then press Make my plan: a training plan for today that stays under that strain." +
      (gaps && gaps.length ? `<div class="gaps"><b>Data gaps</b><ul>${gaps.map((g) => `<li>${esc(g)}</li>`).join("")}</ul></div>` : "");
    return;
  }
  body.className = "";
  body.innerHTML = planHtml(plan) + feedbackHtml(plan);
  wireFeedback(body, plan);
}

function planHtml(plan) {
  // Simple on purpose: what to do, how hard, when to sleep. Everything else sits behind "Why this plan?".
  const p = plan.plan[0];
  if (!p) return `<p class="muted">No plan.</p>`;
  const lim = plan.today_limit, tm = plan.tomorrow;
  const maxS = lim && lim.max_strain != null ? lim.max_strain : null;
  const ex = p.exercises && p.exercises.length
    ? `<table class="todo"><tbody>${p.exercises.map((e) => `<tr><td>${esc(e.name)}</td><td class="num">${e.sets}×${esc(e.reps)}</td><td class="muted">${esc(e.load || "")}</td></tr>`).join("")}</tbody></table>` : "";
  const run = p.run
    ? `<div class="todo-run"><span class="muted">Run</span> ${p.run.distance_km} km · ${esc(p.run.pace_min_per_km)} /km${p.run.max_hr ? ` · HR under ${p.run.max_hr}` : ""} <span class="muted">(${esc(p.run.kind)})</span></div>` : "";
  const nums = [
    p.target_strain != null ? `<div><span>Strain today</span><b>${esc(String(p.target_strain))}</b>${maxS != null ? `<small>max ${maxS}</small>` : ""}</div>` : "",
    tm && tm.expected_recovery != null ? `<div><span>Recovery tomorrow</span><b>${tm.expected_recovery}%</b>${tm.target != null ? `<small>goal ${tm.target}%${tm.expected_recovery >= tm.target ? " · on track" : ""}</small>` : ""}</div>` : "",
    p.bedtime || p.wake_time ? `<div><span>Sleep</span><b>${esc(p.bedtime || "–")}</b><small>up ${esc(p.wake_time || "–")}</small></div>` : "",
  ].join("");
  const why = [
    `<p><span class="chip ${ZONE[plan.readiness]}">${ZONE_LABEL[plan.readiness]}</span> ${esc(plan.headline)}</p>`,
    `<p>${esc(plan.insight)}</p>`,
    plan.target_check ? `<p><b>Goals:</b> ${esc(plan.target_check)}</p>` : "",
    plan.recovery_model && plan.recovery_model.in_words ? `<p><b>Model:</b> ${esc(plan.recovery_model.in_words)}</p>` : "",
    plan.principles && plan.principles.length ? `<p><b>Research</b></p><ul>${plan.principles.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "",
    plan.data_gaps && plan.data_gaps.length ? `<p><b>Missing data</b></p><ul>${plan.data_gaps.map((g) => `<li>${esc(g)}</li>`).join("")}</ul>` : "",
  ].join("");
  return `<div class="today-plan">
    <div class="tp-title ${typeClass(p.type)}">${esc(p.title)}</div>
    <div class="tp-nums">${nums}</div>
    ${ex}${run}
    ${p.details ? `<p class="tp-tip">${esc(p.details)}</p>` : ""}
    <details class="tp-why"><summary>Why this plan?</summary>${why}
      <p class="muted small">Made ${esc(plan.created_at.replace("T", " "))} · ${esc(plan.model || "")}</p></details>
  </div>`;
}

function feedbackHtml(plan) {
  return `<div class="feedback">
    <button class="btn ${plan.rating === 1 ? "on" : ""}" data-rate="1">Useful</button>
    <button class="btn ${plan.rating === -1 ? "on" : ""}" data-rate="-1">Not right</button>
    <input type="text" class="fb-text" placeholder="What was wrong? (logged for weekly fixes)" value="${esc(plan.feedback || "")}">
    <button class="btn fb-save">Save</button></div>`;
}

function wireFeedback(root, plan) {
  $$("[data-rate]", root).forEach((b) => (b.onclick = async () => {
    const p = await api(`/api/plans/${plan.id}`, { method: "PATCH", body: { rating: +b.dataset.rate } });
    $$("[data-rate]", root).forEach((x) => x.classList.toggle("on", +x.dataset.rate === p.rating));
    toast("Rating saved");
  }));
  $(".fb-save", root).onclick = async () => {
    await api(`/api/plans/${plan.id}`, { method: "PATCH", body: { feedback: $(".fb-text", root).value } });
    toast("Feedback saved");
  };
}

// ---------- how hard can I train today? (my recovery model, live) ----------
function minusHours(t, h) {
  const [hh, mm] = t.split(":").map(Number);
  const m = ((hh * 60 + mm - h * 60) % 1440 + 1440) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

async function loadLimit() {
  const saved = JSON.parse(localStorage.getItem("sleep-plan") || "{}");
  const wake = saved.wake || (state.status.routine && state.status.routine.wake_time) || "07:30";
  $("#c-wake").value = wake;
  $("#c-bed").value = saved.bed || minusHours(wake, 8.5);
  const rm = await api("/api/recovery-model/" + state.date).catch(() => null);
  $("#c-target").value = rm && rm.target_tomorrow != null ? rm.target_tomorrow : "";
  showLimit(rm);
  let timer;
  $("#c-target").oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const t = $("#c-target").value.trim();
      showLimit(await api(`/api/recovery-model/${state.date}${t ? "?target=" + Math.round(+t) : ""}`).catch(() => null));
    }, 300);
  };
  const saveSleep = () => localStorage.setItem("sleep-plan", JSON.stringify({ bed: $("#c-bed").value, wake: $("#c-wake").value }));
  $("#c-bed").onchange = saveSleep;
  $("#c-wake").onchange = saveSleep;
}

function showLimit(rm) {
  const el = $("#c-limit");
  if (!rm || !rm.model) {
    el.innerHTML = `<span class="muted">Not enough days yet for my recovery model.</span>`;
    return;
  }
  const lim = rm.limit;
  if (!lim) {
    el.innerHTML = `<span class="muted">No HRV / resting HR for this day yet: sync first.</span>`;
    return;
  }
  const row = lim.strain_table.filter((r) => r.expected != null)
    .map((r) => `<span class="chip-s ${lim.target_tomorrow != null && r.expected >= lim.target_tomorrow ? "ok" : ""}">${r.strain} → ${r.expected}%</span>`).join("");
  if (lim.target_tomorrow == null) {
    el.innerHTML = `<span class="muted">Fill in the recovery you want tomorrow.</span>`;
    return;
  }
  const ch = lim.chance;
  const head = ch && ch.chance_easy < 25
    ? `≥${lim.target_tomorrow}% tomorrow is unlikely whatever I do (${ch.chance_easy}% even after an easy day). Max strain <b>${lim.max_strain}</b> keeps that chance.`
    : lim.max_strain == null
    ? `${lim.target_tomorrow}% tomorrow is out of reach even with a rest day.`
    : `Max strain today <b>${lim.max_strain}</b> <span class="muted">for ≥${lim.target_tomorrow}% tomorrow${ch ? ` · ${ch.chance_at_max}% chance` : ""}</span>`;
  const chance = !ch ? "" : `<p><b>From my real mornings</b> (${ch.days} days): chance of waking up with ≥${ch.target}%
    after an easy day (strain ${ch.easy_strain}) is ${ch.chance_easy}%, at strain ${ch.max_strain} it is ${ch.chance_at_max}%.
    Limit = the hardest day where my chance is still 50%+ or at most 15 points below an easy day (recent weeks count more).
    ${ch.no_drop_seen ? `That holds up to strain ${ch.top_strain}, the hardest I did often enough to tell.` : ""}</p>
    ${ch.proven_strain != null && ch.proven_strain > ch.fitted_max_strain ? `<p><b>My own proof:</b> the last 3 weeks I woke up with ≥${ch.target}% after strain ${ch.recent_hits.map((h) => h.strain).sort((x, y) => y - x).slice(0, 3).join(", ")}, so the limit is at least ${ch.proven_strain} (the fit alone said ${ch.fitted_max_strain}).</p>` : ""}
    <div class="strain-row">${ch.table.map((r) => `<span class="chip-s ${r.strain <= ch.max_strain ? "ok" : ""}">${r.strain} → ${r.chance}%</span>`).join("")}</div>
    <p class="muted">Days I really reached ≥${ch.target}%: ${ch.bands.filter((b) => b.days).map((b) => `strain ${b.strain}: ${b.reached}/${b.days}`).join(" · ")}</p>`;
  const h = lim.history;
  const hist = !h ? "" : `<p><b>Days that started like today</b> ${h.scope === "similar" ? `(${h.range[0]}–${h.range[1]}%)` : "(all days)"}:
    reached ≥${lim.target_tomorrow}% the next morning ${h.reached} of ${h.days} times${h.reached ? `, with strain ${h.strain_median} (up to ${h.strain_high})` : ""}.</p>`;
  el.innerHTML = `${head}<details class="tp-why"><summary>How is this calculated?</summary>
    <p>Recovery today ${lim.recovery_today}%.</p>${chance}${hist}
    <p class="muted">My model's average for tomorrow (±${rm.model.typical_error}%): ${row}</p>
    <p class="muted">The average sits close to my normal recovery because sleep and stress move it as much as strain does, so it is not used as the limit.</p></details>`;
}

async function askCoach() {
  const btn = $("#ask-coach");
  btn.disabled = true;
  $("#coach-body").className = "muted";
  $("#coach-body").innerHTML = `<span class="spinner"></span>Making the plan (takes up to a minute)…`;
  try {
    const t = $("#c-target").value.trim();
    const body = { date: state.date, bedtime: $("#c-bed").value || null, wake_time: $("#c-wake").value || null,
                   target_tomorrow: t ? Math.round(+t) : null };
    const { job } = await api("/api/coach/start", { method: "POST", body });
    const started = Date.now();
    let misses = 0;
    for (;;) {
      await new Promise((r) => setTimeout(r, 3000));
      let st;
      try {
        st = await api("/api/coach/job/" + job);
        misses = 0;
      } catch (e) {
        // a short network hiccup (phone screen off, switching wifi) should not lose the plan
        if (/No connection/.test(e.message) && ++misses < 20) continue;
        throw e;
      }
      if (st.status === "done") { renderPlan(st.plan); break; }
      if (st.status === "error") throw new Error(st.error);
      if (Date.now() - started > 10 * 60 * 1000) throw new Error("The coach took too long. Try again.");
    }
  } catch (e) {
    $("#coach-body").innerHTML = `<div class="gaps"><b>The coach could not answer.</b><br>${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false;
  }
}

// ---------- food log ----------
async function loadFoods() {
  state.foods = await api("/api/foods");
  state.foodByName = Object.fromEntries(state.foods.map((f) => [f.name, f]));
}

async function loadFood() {
  if (!state.foods) await loadFoods();
  renderFood(await api("/api/food/" + state.date));
  loadPantry();
}

function foodUnits() {
  const f = state.foodByName[$("#food-pick").value];
  $("#food-unit").innerHTML = (f && f.piece_g ? `<option value="${f.piece_g}">pcs (${f.piece_g} g)</option>` : "") + `<option value="1">g</option>`;
  $("#food-qty").value = f && f.piece_g ? 1 : 100;
}
// Search-as-you-type list under a food field. Our own list instead of <datalist>, which does
// not show a list on iPhone/iPad Safari.
function attachCombo(input, onPick) {
  const list = document.createElement("ul");
  list.className = "combo-list";
  list.hidden = true;
  input.parentElement.appendChild(list);
  let items = [], active = -1;
  const show = () => {
    const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
    items = (state.foods || []).filter((f) => words.every((w) => f.name.toLowerCase().includes(w))).slice(0, 40);
    if (state.foodByName[input.value] && items.length === 1) items = [];
    active = -1;
    list.innerHTML = items.length
      ? items.map((f, i) => `<li data-i="${i}">${esc(f.name)}${f.custom ? ' <span class="muted">(mine)</span>' : ""}</li>`).join("")
      : (words.length && !state.foodByName[input.value] ? '<li class="muted none">Not in the list. Use "Or type it" below, or add your own product.</li>' : "");
    list.hidden = !list.innerHTML;
  };
  const pick = (i) => {
    if (!items[i]) return;
    input.value = items[i].name;
    list.hidden = true;
    onPick && onPick();
  };
  // On a phone or iPad the keyboard covers the bottom half: move the field up so the list fits above it
  const fitAboveKeyboard = () => {
    const vv = window.visualViewport;
    const r = list.getBoundingClientRect();
    if (!list.hidden && vv && r.bottom > vv.height) input.scrollIntoView({ block: "start", behavior: "smooth" });
  };
  input.addEventListener("focus", () => { input.select(); show(); setTimeout(fitAboveKeyboard, 350); });
  input.addEventListener("input", () => { show(); onPick && onPick(); });
  // Close only on a tap outside the field and the list (not on blur: on iPad, touching the list to
  // scroll it closes the keyboard and blurs the field).
  document.addEventListener("pointerdown", (e) => {
    if (!list.hidden && !input.parentElement.contains(e.target)) list.hidden = true;
  });
  input.addEventListener("keydown", (e) => {
    if (list.hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = Math.max(0, Math.min(items.length - 1, active + (e.key === "ArrowDown" ? 1 : -1)));
      list.querySelectorAll("li").forEach((li, i) => li.classList.toggle("active", i === active));
    } else if (e.key === "Enter") {
      e.preventDefault();
      pick(active >= 0 ? active : 0);
    } else if (e.key === "Escape") list.hidden = true;
  });
  // "click" only fires for a real tap, not when the finger moves to scroll the list
  list.addEventListener("click", (e) => {
    const li = e.target.closest("li[data-i]");
    if (!li) return;
    pick(Number(li.dataset.i));
    input.blur();
  });
}
attachCombo($("#food-pick"), foodUnits);
attachCombo($("#pantry-pick"));

function renderFood(day) {
  const t = day.target, e = day.totals;
  const bar = (label, got, want) => {
    const pct = want ? Math.min(100, Math.round((got / want) * 100)) : 0;
    return `<div class="fbar"><span>${label}</span><div class="track"><i style="width:${pct}%"></i></div>
      <b>${Math.round(got)} / ${want ?? "–"}</b></div>`;
  };
  const past = day.date < state.status.today;
  $("#food-type").textContent = t ? `targets for a ${typeLabel(day.day_type)} day` : "";
  $("#food-summary").innerHTML = t
    ? `${bar("Protein", e.protein, t.protein_g)}${bar("Carbs", e.carbs, t.carbs_g)}${bar("Fat", e.fat, t.fat_g)}${bar("kcal", e.kcal, t.kcal)}
      <p class="muted">${past ? "Short of target" : "Still to eat"}: ${day.remaining.protein} g protein · ${day.remaining.carbs} g carbs · ${day.remaining.fat} g fat</p>`
    : `<p class="muted">Add your weight in Settings to see targets. Logged: ${Math.round(e.protein)} g protein · ${Math.round(e.carbs)} g carbs · ${Math.round(e.fat)} g fat.</p>`;
  $("#food-list").innerHTML = day.eaten.length ? day.eaten
    .map((x) => `<li data-id="${x.id}"><input class="e-time" type="time" value="${esc(x.time || "")}" aria-label="Time">
      <span class="e-name">${esc(x.name)}<span class="muted"> P ${Math.round(x.protein)} · C ${Math.round(x.carbs)} · F ${Math.round(x.fat)}</span></span>
      <span class="e-g"><input class="e-grams" type="number" min="1" max="3000" inputmode="decimal" value="${Math.round(x.grams)}" aria-label="Grams"> g</span>
      <button class="icon-x" aria-label="Remove">✕</button></li>`).join("")
    : `<li class="muted empty">Nothing logged for this day.</li>`;
  $$("#food-list li[data-id]").forEach((li) => {
    const id = li.dataset.id;
    $(".icon-x", li).onclick = async () => {
      await api(`/api/food/entry/${id}`, { method: "DELETE" });
      loadFood();
    };
    $(".e-grams", li).onchange = async (ev) => {
      const g = +ev.target.value;
      if (!(g > 0)) return;
      renderFood(await api(`/api/food/entry/${id}`, { method: "PATCH", body: { grams: g } }));
    };
    $(".e-time", li).onchange = async (ev) => {
      renderFood(await api(`/api/food/entry/${id}`, { method: "PATCH", body: { time: ev.target.value } }));
    };
  });
  $("#food-suggest").hidden = past;
  if (past) $("#food-suggestions").innerHTML = "";
  $("#food-copy").textContent = `Copy ${fmtDate(addDays(day.date, -1), { weekday: "short" })}'s food`;
}

const foodTime = () => $("#food-time").value || null;

$("#food-add").onclick = async () => {
  const f = state.foodByName[$("#food-pick").value];
  if (!f) { toast("Pick a food from the list, or type what you ate below"); return; }
  const grams = +$("#food-qty").value * +$("#food-unit").value;
  renderFood(await api("/api/food/" + state.date, { method: "POST", body: { food: f.name, grams, time: foodTime() } }));
  $("#food-pick").value = "";
  toast(`Added ${f.name}`);
};
$("#food-text-add").onclick = async (ev) => {
  const text = $("#food-text").value.trim();
  if (!text) return;
  ev.target.disabled = true;
  try {
    renderFood(await api("/api/food/" + state.date, { method: "POST", body: { text, time: foodTime() } }));
    $("#food-text").value = "";
    toast("Added");
  } catch (err) {
    toast(err.message);
  } finally {
    ev.target.disabled = false;
  }
};
$("#food-copy").onclick = async () => {
  const from = addDays(state.date, -1);
  try {
    renderFood(await api(`/api/food/${state.date}/copy`, { method: "POST", body: { from_date: from } }));
    toast(`Copied food from ${fmtDate(from)}`);
  } catch (err) {
    toast(err.message);
  }
};

// ---------- training this day (WHOOP sessions + ones I add myself) ----------
const TAGS = ["gym", "cardio", "rugby", "match", "other"];
const hhmm = (iso) => (iso ? iso.slice(11, 16) : "");
const minutesOf = (w) => (w.start && w.end_time ? Math.round((new Date(w.end_time) - new Date(w.start)) / 60000) : null);

async function loadTraining() {
  const date = state.date;
  const ws = await api("/api/workouts?date=" + date);
  if (date !== state.date) return;
  $("#train-sum").textContent = ws.length ? `${ws.length} session${ws.length > 1 ? "s" : ""}` : "";
  $("#train-list").innerHTML = ws.length ? ws.map((w) => {
    const min = minutesOf(w);
    const meta = [hhmm(w.start), min ? `${min} min` : "", w.strain != null ? `strain ${w.strain}` : "",
      w.source === "manual" ? "added by you" : "WHOOP"].filter(Boolean).join(" · ");
    return `<li data-id="${esc(w.id)}">
      <div class="e-main"><b>${esc(w.sport_name || "Workout")}</b><span class="muted small">${esc(meta)}</span></div>
      <select class="e-tag" aria-label="Type">${TAGS.map((t) => `<option ${t === w.tag ? "selected" : ""}>${t}</option>`).join("")}${w.tag ? "" : "<option selected value=''>untagged</option>"}</select>
      ${w.source === "manual" ? `<button class="icon-x" aria-label="Delete">✕</button>` : ""}
      <input class="e-note" type="text" placeholder="Note" value="${esc(w.note || "")}"></li>`;
  }).join("") : `<li class="muted empty">No sessions on this day.</li>`;
  $$("#train-list li[data-id]").forEach((li) => {
    const id = encodeURIComponent(li.dataset.id);
    const save = async (body) => { await api(`/api/workouts/${id}`, { method: "PATCH", body }); toast("Saved"); loadDay(); };
    $(".e-tag", li).onchange = (e) => e.target.value && save({ tag: e.target.value });
    $(".e-note", li).onchange = (e) => save({ note: e.target.value });
    const x = $(".icon-x", li);
    if (x) x.onclick = async () => { await api(`/api/workouts/${id}`, { method: "DELETE" }); toast("Session deleted"); loadDay(); };
  });
}

$("#t-add").onclick = async () => {
  const body = { date: state.date, tag: $("#t-tag").value, time: $("#t-time").value || null,
                 minutes: $("#t-min").value ? Math.round(+$("#t-min").value) : null, note: $("#t-note").value || null };
  try {
    await api("/api/workouts", { method: "POST", body });
  } catch (err) {
    toast(err.message);
    return;
  }
  ["#t-time", "#t-min", "#t-note"].forEach((id) => ($(id).value = ""));
  toast(`Added ${body.tag} on ${fmtDate(state.date)}`);
  loadDay();
};
$("#to-today").onclick = () => setDate(state.status.today);

$("#cf-save").onclick = async () => {
  const num = (id) => ($(id).value === "" ? null : +$(id).value);
  const body = { name: $("#cf-name").value, protein: num("#cf-p") ?? 0, carbs: num("#cf-c") ?? 0, fat: num("#cf-f") ?? 0, piece_g: num("#cf-piece") };
  await api("/api/foods", { method: "POST", body });
  await loadFoods();
  $("#food-pick").value = body.name.trim();
  foodUnits();
  ["#cf-name", "#cf-p", "#cf-c", "#cf-f", "#cf-piece"].forEach((id) => ($(id).value = ""));
  toast("Product saved. You can add it now.");
};
$("#food-suggest").onclick = async (ev) => {
  ev.target.disabled = true;
  $("#food-suggestions").innerHTML = `<span class="spinner"></span>Working out what you still need…`;
  try {
    const s = await api(`/api/food/${state.date}/suggest`, { method: "POST" });
    $("#food-suggestions").innerHTML = `<ul>${s.suggestions.map((x) => `<li><b>${esc(x.time)}</b> ${esc(x.what)}
      <span class="muted">(P ${Math.round(x.protein_g)} · C ${Math.round(x.carbs_g)} · F ${Math.round(x.fat_g)})</span></li>`).join("")}</ul>
      <p class="muted">${esc(s.note)}</p>`;
  } catch (err) {
    $("#food-suggestions").innerHTML = `<div class="gaps">${esc(err.message)}</div>`;
  } finally {
    ev.target.disabled = false;
  }
};

// ---------- what I have at home ----------
async function loadPantry() {
  state.pantry = await api("/api/pantry");
  $("#pantry-other").value = state.pantry.other || "";
  renderPantry();
}

function renderPantry() {
  $("#pantry-list").innerHTML = Object.entries(state.pantry.items)
    .map(([name, g]) => `<li>${esc(name)} <span class="muted">${g != null ? Math.round(g) + " g" : "amount unknown"}</span>
      <button class="icon-x" data-name="${esc(name)}" aria-label="Remove">✕</button></li>`).join("")
    || `<li class="muted">Nothing yet.</li>`;
  $$("#pantry-list .icon-x").forEach((b) => (b.onclick = () => {
    state.pantry.items = Object.fromEntries(Object.entries(state.pantry.items).filter(([k]) => k !== b.dataset.name));
    renderPantry();
  }));
}

$("#pantry-add").onclick = () => {
  const name = $("#pantry-pick").value;
  if (!state.foodByName[name]) { toast("Pick a food from the list (or add your own product above)"); return; }
  const g = $("#pantry-g").value;
  state.pantry.items[name] = g ? +g : null;
  $("#pantry-pick").value = "";
  $("#pantry-g").value = "";
  renderPantry();
};
$("#pantry-save").onclick = async () => {
  state.pantry = await api("/api/pantry", { method: "PUT", body: { items: state.pantry.items, other: $("#pantry-other").value } });
  renderPantry();
  toast("Saved what you have at home");
};

// ---------- weekly shopping at E-Mart ----------
const won = (n) => "₩" + Math.round(n).toLocaleString("en-US");
const SHOP_GROUP = { protein: "Protein", carbs: "Carbs", veg: "Vegetables", fruit: "Fruit", fat: "Fats" };

async function makeShopList(budget) {
  const out = $("#shop-out");
  out.innerHTML = `<p class="muted">Making your list…</p>`;
  try {
    const r = await api("/api/shopping" + (budget ? `?budget=${budget}` : ""));
    $("#shop-budget").value = r.budget;
    out.innerHTML = shopHtml(r);
  } catch (err) {
    out.innerHTML = `<div class="gaps">${esc(err.message)}</div>`;
  }
}

function shopHtml(r) {
  const cov = (m) => `${r.coverage[m]}%`;
  const types = r.days.map((d) => d.type).reduce((a, t) => ({ ...a, [t]: (a[t] || 0) + 1 }), {});
  const head = r.fits
    ? `<b>${won(r.total)}</b> of ${won(r.budget)} <span class="muted">(${won(r.left)} left)</span>`
    : `<b class="tag bad">${won(r.total)}</b> is over your ${won(r.budget)} budget`;
  let rows = "", group = "";
  for (const it of r.items) {
    if (it.group !== group) {
      group = it.group;
      rows += `<tr><th colspan="3">${SHOP_GROUP[group]}</th></tr>`;
    }
    rows += `<tr><td>${it.count} × <a href="${esc(it.url)}" target="_blank" rel="noopener">${esc(it.name)}</a>${it.keeps ? ` <span class="muted">· lasts 2+ weeks</span>` : ""}
      <span class="muted small" style="display:block">${won(it.price)} each, checked ${esc(it.checked)}${it.sale ? ` (₩${esc(it.sale)})` : ""}</span></td>
      <td class="num muted">${it.protein} g P</td><td class="num">${won(it.cost)}</td></tr>`;
  }
  const short = r.scale < 1
    ? `<div class="gaps">Your budget covers about ${cov("protein")} of your protein and ${cov("carbs")} of your carbs this week. Everything would cost about <b>${won(r.min_budget_full)}</b>. Protein is kept as high as possible.</div>`
    : "";
  const extras = r.extras.length
    ? `<div class="gaps">Money left? Good extras: <ul>${r.extras.map((e) => `<li><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.name)}</a> <span class="muted">${won(e.price)}</span></li>`).join("")}</ul></div>`
    : "";
  const home = r.at_home.length ? `<p class="muted">Already counted from Food at home: ${r.at_home.map((h) => `${esc(h.food)} ${Math.round(h.grams)} g`).join(", ")}.</p>` : "";
  return `<p>${head}</p>
    <p class="muted">Next 7 days: ${Object.entries(types).map(([t, n]) => `${n}× ${esc(t)}`).join(", ")}.
      Per day you need about ${r.need_day.protein} g protein, ${r.need_day.carbs} g carbs, ${r.need_day.fat} g fat.
      This list gives ${cov("protein")} protein, ${cov("carbs")} carbs, ${cov("fat")} fat of the week.</p>
    ${short}${home}
    <div class="table-wrap"><table class="todo"><tbody>${rows}</tbody>
      <tfoot><tr><td><b>Total</b></td><td></td><td class="num"><b>${won(r.total)}</b></td></tr></tfoot></table></div>
    ${extras}
    <p class="muted">${esc(r.price_note)} Cheapest protein per gram is bought first.</p>`;
}

$("#shop-make").onclick = () => {
  const b = +$("#shop-budget").value;
  if (!b || b < 10000) { toast("Give a budget of at least 10,000 won"); return; }
  makeShopList(b);
};
$("#shop-card").addEventListener("toggle", (e) => {
  if (e.target.open && !$("#shop-out").innerHTML) makeShopList();
});

// ---------- trends ----------
function css(v) {
  return getComputedStyle(document.documentElement).getPropertyValue(v).trim();
}

function renderModelCard(rm) {
  const m = rm && rm.model;
  if (!m) {
    $("#model-card").innerHTML = `<h3>My recovery model</h3><p class="muted small">Not enough days yet (needs 30 days with HRV and resting HR).</p>`;
    return;
  }
  const sig = Object.keys(m.step1.weights);
  const w = sig.map((k) => `<tr><td>${esc(m.labels[k])}</td><td>${m.signals_available[k] ? (m.step1.weights[k] > 0 ? "+" : "") + m.step1.weights[k] : "<span class='muted'>not measured</span>"}</td><td>${m.step2[k].strain > 0 ? "+" : ""}${m.step2[k].strain}</td></tr>`).join("");
  $("#model-card").innerHTML = `<h3>My recovery model</h3>
    <p class="small">Built on the five signals WHOOP uses: HRV, resting HR, respiratory rate, SpO2 and skin temperature, each compared with my own 30-day normal. Fitted on all my history (${esc(m.first_day)} to ${esc(m.last_day)}, ${m.pairs} days).</p>
    <table class="small"><tr><th>Signal</th><th>Recovery per unit above normal</th><th>Change tomorrow per strain point</th></tr>${w}</table>
    <p class="small"><b>How accurate?</b> Tested only on days after the ones it learned from:</p>
    <table class="small">
      <tr><td>Five signals → today's recovery</td><td>±${m.step1.typical_error}%</td></tr>
      <tr><td><b>My model: tomorrow's recovery</b></td><td><b>±${m.typical_error}%</b></td></tr>
      <tr><td>Guess "same as today"</td><td>±${m.baselines.same_as_today}%</td></tr>
      ${m.baselines.my_30d_average != null ? `<tr><td>Guess "my 30-day average"</td><td>±${m.baselines.my_30d_average}%</td></tr>` : ""}
      ${m.after_red_days ? `<tr><td>Day after a red day (${m.after_red_days.days}×): actual ${m.after_red_days.actual}%, model ${m.after_red_days.model}%</td><td>±${m.after_red_days.model_error}% <span class="muted">(same as today: ±${m.after_red_days.same_as_today_error}%)</span></td></tr>` : ""}
    </table>
    <p class="muted small">${esc(m.in_words)}</p>
    <p class="small"><b>What really happened</b> (all my history): recovery the next morning after</p>
    <table class="small"><tr><th>Strain</th><th>Days</th><th>Next recovery</th><th>Change</th><th>Green next</th></tr>${rm.evidence
      .map((e) => `<tr><td>${e.strain}</td><td>${e.days}</td><td>${e.avg_next_recovery ?? "–"}${e.avg_next_recovery != null ? "%" : ""}</td><td>${e.avg_change != null ? (e.avg_change > 0 ? "+" : "") + e.avg_change : "–"}</td><td>${e.share_green_next ?? "–"}${e.share_green_next != null ? "%" : ""}</td></tr>`).join("")}</table>`;
}

async function loadTrends() {
  if (!window.Chart) {
    $("#trend-table").innerHTML = "<p class='muted'>Charts could not load.</p>";
  }
  const [rows, sum] = await Promise.all([api(`/api/days?n=${state.range}`), api("/api/strain-summary")]);
  api("/api/recovery-model/" + (state.date || state.status.today)).then(renderModelCard).catch(() => {});
  $("#strain-summary").innerHTML = sum.days_with_strain
    ? `<h3>All my history</h3><p class="small">${sum.days_with_strain} days with strain, ${fmtDate(sum.first_date, { day: "numeric", month: "short", year: "numeric" })} – ${fmtDate(sum.last_date, { day: "numeric", month: "short", year: "numeric" })}. Highest: ${sum.max_strain}.</p>
      <div class="kpis">${Object.entries(sum.at_least).map(([t, n]) => `<div class="kpi"><div class="kpi-value">${n}</div><div class="kpi-label">days ≥ ${t}</div></div>`).join("")}</div>`
    : "";
  const labels = rows.map((r) => fmtDate(r.date, { day: "numeric", month: "short" }));
  const zoneColor = (r) => ({ green: css("--good"), yellow: css("--warn"), red: css("--bad") }[zoneOf(r)] || css("--muted"));
  const grid = css("--border"), ink = css("--text-2"), blue = css("--strain"), surface = css("--surface");

  const base = (extra = {}) => ({
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: "index", intersect: false },
    plugins: { legend: { display: false }, tooltip: { displayColors: false, ...extra.tooltip } },
    scales: {
      x: { grid: { display: false }, ticks: { color: ink, maxRotation: 0, autoSkipPadding: 12 } },
      y: { grid: { color: grid }, border: { display: false }, ticks: { color: ink, maxTicksLimit: 5 }, ...extra.y },
    },
  });
  const make = (id, cfg) => {
    if (!window.Chart) return;
    state.charts[id]?.destroy();
    state.charts[id] = new Chart($("#" + id), cfg);
  };
  const extraInfo = (i) => {
    const r = rows[i];
    return [`Did: ${typeLabel(r.type)}`];
  };
  make("c-recovery", {
    type: "bar",
    data: { labels, datasets: [{ data: rows.map((r) => r.recovery), backgroundColor: rows.map((r) => zoneColor(r.recovery)), borderRadius: 4, borderSkipped: "start", maxBarThickness: 18, borderColor: surface, borderWidth: { left: 1, right: 1 } }] },
    options: base({ y: { min: 0, max: 100 }, tooltip: { callbacks: { label: (c) => `Recovery ${c.raw}% (${ZONE_LABEL[zoneOf(c.raw)] || "–"})`, afterLabel: (c) => extraInfo(c.dataIndex) } } }),
  });
  make("c-hrv", {
    type: "line",
    data: { labels, datasets: [{ data: rows.map((r) => r.hrv), borderColor: blue, borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, tension: 0.3 }] },
    options: base({ tooltip: { callbacks: { label: (c) => `HRV ${c.raw} ms` } } }),
  });
  make("c-strain", {
    type: "bar",
    data: { labels, datasets: [{ data: rows.map((r) => r.strain), backgroundColor: blue, borderRadius: 4, borderSkipped: "start", maxBarThickness: 18 }] },
    options: base({ y: { min: 0, max: 21 }, tooltip: { callbacks: { label: (c) => `Strain ${c.raw}`, afterLabel: (c) => extraInfo(c.dataIndex) } } }),
  });
  make("c-sleep", {
    type: "line",
    data: { labels, datasets: [{ data: rows.map((r) => r.sleep_hours), borderColor: blue, borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, tension: 0.3 }] },
    options: base({ y: { suggestedMin: 4, suggestedMax: 9 }, tooltip: { callbacks: { label: (c) => `Sleep ${fmtSleep(c.raw)}` } } }),
  });
  $("#trend-table").innerHTML = `<table><tr><th>Date</th><th>Recovery</th><th>HRV</th><th>Strain</th><th>Sleep</th><th>Did</th></tr>
    ${rows.slice().reverse().map((r) => `<tr><td>${fmtDate(r.date)}</td><td>${recCell(r.recovery)}</td><td>${r.hrv ?? "–"}</td><td>${r.strain ?? "–"}</td><td>${fmtSleep(r.sleep_hours)}</td><td class="${typeClass(r.type)}">${esc(typeLabel(r.type))}</td></tr>`).join("")}</table>`;
}

// ---------- log: fill in past days ----------
state.logRange = 14;
async function loadLog() {
  const days = await api("/api/log-status?n=" + state.logRange);
  const cell = (ok, text) => `<span class="${ok ? "" : "missing"}">${text}</span>`;
  $("#log-days").innerHTML = `<table class="log-table"><thead><tr><th>Day</th><th>Training</th><th class="num">kcal</th><th class="num">Protein</th><th></th></tr></thead><tbody>
    ${days.map((d) => `<tr data-date="${d.date}">
      <td><b>${d.weekday}</b> <span class="muted">${fmtDate(d.date, { day: "numeric" })}</span></td>
      <td>${d.sessions ? `<span class="${typeClass(d.type)}">${esc(typeLabel(d.type))}</span>${d.untagged ? ` <span class="missing">· untagged</span>` : ""}` : cell(false, "none")}</td>
      <td class="num">${d.food_entries ? d.kcal : cell(false, "none")}</td>
      <td class="num">${d.food_entries ? `${d.protein} g` : ""}</td>
      <td class="num"><button class="btn sm">${d.food_entries && d.sessions ? "Edit" : "Fill in"}</button></td></tr>`).join("")}
  </tbody></table>`;
  $$("#log-days tr[data-date]").forEach((tr) => (tr.onclick = () => {
    state.date = tr.dataset.date;
    state.scrollTo = "#train-card";
    location.hash = "#today";
  }));
  loadWorkouts();
}
$$("#log-range button").forEach((b) => (b.onclick = () => {
  state.logRange = +b.dataset.n;
  $$("#log-range button").forEach((x) => x.classList.toggle("on", x === b));
  loadLog();
}));

async function loadWorkouts() {
  const ws = await api("/api/workouts");
  if (!ws.length) {
    $("#workout-list").innerHTML = `<p class="muted">No sessions yet.</p>`;
    return;
  }
  $("#workout-list").innerHTML = ws
    .map((w) => `<div class="card workout" data-id="${esc(w.id)}">
      <div><b>${fmtDate(w.date)}</b> · ${esc(w.sport_name || "Workout")}${w.source === "manual" ? ` <span class="tag">added by you</span>` : ""}
        <div class="meta">Strain ${w.strain ?? "–"}${w.avg_hr ? ` · avg HR ${Math.round(w.avg_hr)}` : ""}${w.distance_m ? ` · ${(w.distance_m / 1000).toFixed(1)} km` : ""}</div></div>
      <select aria-label="Tag">${TAGS.map((t) => `<option ${t === w.tag ? "selected" : ""}>${t}</option>`).join("")}</select>
      <input type="text" placeholder="Note, e.g. sore shoulder" value="${esc(w.note || "")}">
    </div>`)
    .join("");
  $$("#workout-list .workout").forEach((el) => {
    const save = async (body) => {
      try {
        await api(`/api/workouts/${encodeURIComponent(el.dataset.id)}`, { method: "PATCH", body });
        toast("Saved");
      } catch (e) {
        toast(e.message);
      }
    };
    $("select", el).onchange = (e) => save({ tag: e.target.value });
    $("input", el).onchange = (e) => save({ note: e.target.value });
  });
}

// ---------- history: what I trained, and the recovery the next morning ----------
state.histRange = 30;
const cap = (x) => x.charAt(0).toUpperCase() + x.slice(1);
const signed = (v, unit = "") => (v == null ? "–" : `${v > 0 ? "+" : ""}${v}${unit}`);

function dayWhat(d) {
  if (d.muscles.length) return d.muscles.map(cap).join(" + ");
  if (!d.sessions.length) return "Rest";
  return cap(typeLabel(d.type));
}

async function loadHistory() {
  loadEffect();
  const h = await api("/api/history?n=" + state.histRange);
  state.muscleList = h.muscles;
  $("#hist-days").innerHTML = h.days.map((d) => {
    const sessions = d.sessions.map((s) => {
      const meta = [s.time, s.minutes ? `${s.minutes} min` : "", s.strain != null ? `strain ${s.strain}` : "",
        s.source === "manual" ? "added by you" : s.source === "whoop" ? "WHOOP" : ""].filter(Boolean).join(" · ");
      const chips = (s.tag === "gym" || s.tag === "other" || s.muscles.length)
        ? `<div class="mchips" data-id="${esc(s.id)}">${h.muscles.map((m) => `<button class="mchip ${s.muscles.includes(m) ? (s.muscles_guessed ? "guess" : "on") : ""}" data-m="${m}">${esc(m)}</button>`).join("")}</div>` : "";
      return `<div class="hsess"><b>${esc(s.sport_name || "Workout")}</b> <span class="muted small">${esc(meta)}</span>
        ${s.note ? `<div class="small muted">${esc(s.note)}</div>` : ""}${chips}</div>`;
    }).join("");
    const plan = d.plan ? `<div class="small"><span class="muted">Plan:</span> ${esc(d.plan.title || d.plan.type || "")}${d.plan.target_strain != null ? `, strain ${d.plan.target_strain}` : ""}
      ${d.followed_plan === true ? `<span class="tag ok">followed</span>` : d.followed_plan === false ? `<span class="tag bad">not followed</span>` : ""}
      ${d.plan.expected_recovery != null ? `<span class="muted"> · predicted next morning ${d.plan.expected_recovery}%</span>` : ""}</div>` : "";
    return `<details class="hday${d.with_app ? " with-app" : ""}">
      <summary><span class="hdate"><b>${d.weekday}</b> <span class="muted">${fmtDate(d.date, { day: "numeric", month: "short" })}</span></span>
        <span class="hwhat ${d.muscles.length ? "" : typeClass(d.type)}">${esc(dayWhat(d))}</span>
        <span class="hstrain muted small">${d.strain != null ? `strain ${d.strain}` : ""}</span>
        <span class="hnext" title="Recovery the next morning">${d.next_recovery != null ? "→ " + recCell(d.next_recovery) : `<span class="muted small">${d.date === state.status.today ? "tomorrow" : "–"}</span>`}</span></summary>
      <div class="hbody">${sessions || `<p class="muted small">No sessions.</p>`}${plan}</div></details>`;
  }).join("");
  $$("#hist-days .mchips").forEach((box) => $$(".mchip", box).forEach((b) => (b.onclick = async () => {
    // Tapping a guessed tag confirms the guess first; after that taps toggle.
    const guessed = $$(".mchip.guess", box).map((x) => x.dataset.m);
    let set = new Set($$(".mchip.on", box).map((x) => x.dataset.m));
    if (guessed.length) set = new Set(guessed);
    if (!guessed.length || !guessed.includes(b.dataset.m)) set.has(b.dataset.m) ? set.delete(b.dataset.m) : set.add(b.dataset.m);
    // "full body" and single groups exclude each other
    if (set.has(b.dataset.m)) b.dataset.m === "full body" ? (set = new Set(["full body"])) : set.delete("full body");
    try {
      await api(`/api/workouts/${encodeURIComponent(box.dataset.id)}`, { method: "PATCH", body: { muscles: [...set] } });
      toast("Saved");
      loadHistory();
    } catch (err) {
      toast(err.message);
    }
  })));
}
$$("#hist-range button").forEach((b) => (b.onclick = () => {
  state.histRange = +b.dataset.n;
  $$("#hist-range button").forEach((x) => x.classList.toggle("on", x === b));
  loadHistory();
}));

async function loadEffect(e) {
  e = e || await api("/api/history/effect");
  $("#effect-start").value = e.start || "";
  $("#effect-start-reset").hidden = e.start_source !== "set by you";
  if (!e.before) {
    $("#effect-body").innerHTML = `<p>${esc(e.caveat)}</p>`;
  } else {
    const b = e.before, a = e.after, c = e.change || {}, p = e.plans;
    const row = (label, k, unit, better) => {
      const ch = c[k];
      const cls = ch == null || ch === 0 || !better ? "" : (ch > 0) === (better === "up") ? "up-good" : "up-bad";
      return `<tr><td>${label}</td><td class="num">${b[k] ?? "–"}${b[k] != null ? unit : ""}</td><td class="num"><b>${a[k] ?? "–"}${a[k] != null ? unit : ""}</b></td><td class="num ${cls}">${signed(ch, unit === "%" ? " pts" : unit)}</td></tr>`;
    };
    const span = (x) => `${fmtDate(x.from, { day: "numeric", month: "short" })} – ${fmtDate(x.to, { day: "numeric", month: "short" })}`;
    $("#effect-body").classList.remove("muted");
    $("#effect-body").innerHTML = `<div class="table-wrap"><table class="effect-table">
      <thead><tr><th></th><th class="num">Before</th><th class="num">With app</th><th class="num">Change</th></tr></thead>
      <tbody>${row("Recovery (avg)", "recovery", "%", "up")}${row("Green days", "green_pct", "%", "up")}${row("Red days", "red_pct", "%", "down")}
      ${row("HRV", "hrv", " ms", "up")}${row("Resting HR", "rhr", " bpm", "down")}${row("Strain (avg)", "strain", "", "")}${row("Sleep", "sleep_hours", " h", "up")}</tbody></table></div>
      <p class="muted small">Before: ${span(b)} (${b.days} days with recovery). With the app: ${span(a)} (${a.days} days).</p>
      ${p && p.days_with_plan ? `<ul class="small effect-plans">
        <li>${p.days_with_plan} day${p.days_with_plan > 1 ? "s" : ""} with a plan.</li>
        ${p.predictions_checked ? `<li>Predicted vs real recovery next morning: off by <b>${p.predicted_vs_actual_error} points</b> on average (${p.predictions_checked} checked).</li>` : ""}
        ${p.targets_checked ? `<li>Recovery goal reached on <b>${p.targets_met} of ${p.targets_checked}</b> mornings.</li>` : ""}
        ${p.followed || p.not_followed ? `<li>Next-morning recovery when I followed the plan (strain within ±${p.follow_margin}): <b>${p.next_recovery_when_followed ?? "–"}${p.next_recovery_when_followed != null ? "%" : ""}</b> (${p.followed} d), when I did not: <b>${p.next_recovery_when_not_followed ?? "–"}${p.next_recovery_when_not_followed != null ? "%" : ""}</b> (${p.not_followed} d).</li>` : ""}
      </ul>` : ""}
      <p class="muted small">${esc(e.caveat)}</p>`;
  }
  drawEffectChart(e);
}
$("#effect-start").onchange = async (ev) => loadEffect(await api("/api/history/start", { method: "PUT", body: { date: ev.target.value || null } }));
$("#effect-start-reset").onclick = async () => loadEffect(await api("/api/history/start", { method: "PUT", body: {} }));

async function drawEffectChart(e) {
  if (!window.Chart || !e.before) {
    $("#c-effect").parentElement.hidden = true;
    return;
  }
  $("#c-effect").parentElement.hidden = false;
  const rows = (await api(`/api/days?n=${Math.min(120, Math.round((new Date(e.after.to) - new Date(e.before.from)) / 864e5) + 1)}`)).filter((r) => r.date >= e.before.from);
  const grey = css("--muted"), blue = css("--strain"), ink = css("--text-2"), grid = css("--border");
  const before = rows.map((r) => (r.date < e.start ? r.recovery : null));
  const after = rows.map((r, i) => (r.date >= e.start || rows[i + 1]?.date === e.start ? r.recovery : null));
  const avgLine = (val, from, to) => rows.map((r) => (r.date >= from && r.date <= to ? val : null));
  state.charts["c-effect"]?.destroy();
  state.charts["c-effect"] = new Chart($("#c-effect"), {
    type: "line",
    data: { labels: rows.map((r) => fmtDate(r.date, { day: "numeric", month: "short" })), datasets: [
      { label: "Before", data: before, borderColor: grey, borderWidth: 1.5, pointRadius: 0, tension: 0.3 },
      { label: "With the app", data: after, borderColor: blue, borderWidth: 2, pointRadius: 0, tension: 0.3 },
      { label: "Average before", data: avgLine(e.before.recovery, e.before.from, e.before.to), borderColor: grey, borderDash: [5, 4], borderWidth: 1, pointRadius: 0 },
      { label: "Average with the app", data: avgLine(e.after.recovery, e.after.from, e.after.to), borderColor: blue, borderDash: [5, 4], borderWidth: 1, pointRadius: 0 },
    ] },
    options: { responsive: true, maintainAspectRatio: false, animation: false, spanGaps: true,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: true, labels: { color: ink, boxWidth: 14, font: { size: 11 } } }, tooltip: { displayColors: false, filter: (c) => c.datasetIndex < 2 && c.raw != null, callbacks: { label: (c) => `Recovery ${c.raw}%` } } },
      scales: { x: { grid: { display: false }, ticks: { color: ink, maxRotation: 0, autoSkipPadding: 12 } },
                y: { min: 0, max: 100, grid: { color: grid }, border: { display: false }, ticks: { color: ink, maxTicksLimit: 5 } } } },
  });
}

// ---------- plans ----------
async function loadPlans() {
  const plans = await api("/api/plans");
  if (!plans.length) {
    $("#plan-list").innerHTML = `<p class="muted">No plans yet. Go to Today and ask the coach.</p>`;
    return;
  }
  $("#plan-list").innerHTML = plans
    .map((p) => `<details class="card" data-id="${p.id}"><summary>${fmtDate(p.date)} · ${esc(p.headline)}
      ${p.rating === 1 ? `<span class="tag ok">useful</span>` : p.rating === -1 ? `<span class="tag bad">not right</span>` : ""}</summary><div class="pbody"></div></details>`)
    .join("");
  $$("#plan-list details").forEach((el, i) => {
    const p = plans[i];
    const body = $(".pbody", el);
    body.innerHTML = planHtml(p) + feedbackHtml(p);
    wireFeedback(body, p);
  });
}

// ---------- settings ----------
async function loadSettings() {
  await loadStatus();
  const s = state.status;
  const ws = $("#whoop-status");
  const actions = $("#whoop-actions");
  if (s.whoop_connected) {
    ws.innerHTML = `<p>Connected to WHOOP. ${s.days_count} days in the database.${s.last_sync ? ` Last sync: ${esc(s.last_sync.replace("T", " "))}.` : ""}</p>`;
    actions.innerHTML = `<button class="btn primary" id="sync">Sync now</button><button class="btn" id="disconnect">Disconnect</button>`;
  } else if (s.whoop_configured) {
    ws.innerHTML = `<p>Showing ${s.mode === "demo" ? "demo data" : "saved WHOOP data"}. Connect your WHOOP to use your own data. The first sync replaces the demo data.</p>`;
    actions.innerHTML = `<a class="btn primary" href="/auth/whoop/login">Connect WHOOP</a>`;
  } else {
    ws.innerHTML = `<p>Showing demo data. To use your own WHOOP data, add <code>WHOOP_CLIENT_ID</code> and <code>WHOOP_CLIENT_SECRET</code> to the <code>.env</code> file and restart (see README).</p>`;
    actions.innerHTML = "";
  }
  actions.insertAdjacentHTML("beforeend", `<button class="btn" id="reset-demo">Reset to demo data</button>`);
  $("#sync") && ($("#sync").onclick = async (e) => {
    e.target.disabled = true;
    e.target.textContent = "Syncing…";
    try {
      const r = await api("/api/sync", { method: "POST" });
      toast(`Synced ${r.days} days and ${r.workouts} sessions${r.full_history ? " (whole history)" : ""}`);
      state.date = null;
      await loadStatus();
      loadSettings();
    } catch (err) {
      toast(err.message);
      e.target.disabled = false;
      e.target.textContent = "Sync now";
    }
  });
  $("#disconnect") && ($("#disconnect").onclick = async () => {
    await api("/api/whoop/disconnect", { method: "POST" });
    loadSettings();
  });
  $("#reset-demo").onclick = async () => {
    const real = s.mode === "whoop";
    if (real && !confirm("This deletes your synced WHOOP data and your own session tags and notes. " +
      "A new sync brings the WHOOP numbers back, but not your tags and notes. Continue?")) return;
    try {
      await api("/api/demo/reset" + (real ? "?confirm=true" : ""), { method: "POST" });
    } catch (err) {
      toast(err.message);
      return;
    }
    state.date = null;
    await loadStatus();
    toast("Demo data loaded");
    loadSettings();
  };

  $("#claude-status").innerHTML = s.anthropic_configured
    ? `<p>API key set. Model: <code>${esc(s.model)}</code>.</p>`
    : `<p>No <code>ANTHROPIC_API_KEY</code> yet. The dashboard works, but the coach needs a key (see README).</p>`;
  $("#lang").value = s.language;
  $("#lang").onchange = async (e) => {
    await api("/api/settings", { method: "PUT", body: { language: e.target.value } });
    toast("Coach language: " + e.target.value);
  };

  const off = s.season === "offseason";
  $("#season").value = s.season;
  $("#season-help").textContent = off
    ? "Off-season: the coach plans no rugby and builds strength and fitness for when you play again."
    : "Rugby season: the coach plans gym, cardio and rest around your rugby training and matches.";
  $("#season").onchange = async (e) => {
    await api("/api/settings", { method: "PUT", body: { season: e.target.value } });
    toast(e.target.value === "offseason" ? "Off-season mode on" : "Rugby season mode on");
    await loadStatus();
    loadSettings();
  };
  $("#tz").innerHTML = [...new Set([s.timezone, ...s.timezones])]
    .map((z) => `<option ${z === s.timezone ? "selected" : ""}>${esc(z)}</option>`).join("");
  $("#tz").onchange = async (e) => {
    await api("/api/settings", { method: "PUT", body: { timezone: e.target.value } });
    toast("Time zone: " + e.target.value);
    await loadStatus();
  };

  const r = s.routine;
  $("#wake").value = r.wake_time;
  $("#train").value = r.training_time;
  $("#weight").value = r.weight_kg ?? "";
  const saveRoutine = async (body, label) => {
    await api("/api/settings", { method: "PUT", body });
    toast(label);
  };
  $("#wake").onchange = (e) => e.target.value && saveRoutine({ wake_time: e.target.value }, "Wake-up time saved");
  $("#train").onchange = (e) => e.target.value && saveRoutine({ training_time: e.target.value }, "Training time saved");
  $("#weight").onchange = async (e) => {
    if (!e.target.value) return;
    await saveRoutine({ weight_kg: +e.target.value }, "Weight saved");
    loadSettings();
  };
  $("#food-region").innerHTML = s.food_regions
    .map((f) => `<option ${f === r.food_region ? "selected" : ""}>${esc(f)}</option>`).join("");
  $("#food-region").onchange = (e) => saveRoutine({ food_region: e.target.value }, "Meals based on food in " + e.target.value);
  $("#food-notes").value = r.food_notes || "";
  const mt = s.macro_targets;
  $("#macro-table").innerHTML = Object.keys(mt).length
    ? `<table><tr><th>Day</th><th>Protein</th><th>Carbs</th><th>Fat</th><th>kcal</th></tr>${Object.entries(mt)
        .filter(([t]) => s.season !== "offseason" || !["rugby", "match"].includes(t))
        .map(([t, m]) => `<tr><td class="${typeClass(t)}">${esc(typeLabel(t))}</td><td>${m.protein_g} g</td><td>${m.carbs_g} g</td><td>${m.fat_g} g</td><td>${m.kcal}</td></tr>`).join("")}</table>
      <p class="muted small">Per day, from your weight: protein ~2 g/kg, fat ~1 g/kg, carbs higher on harder days. General guidance, not a dietitian.</p>`
    : `<p class="muted small">Fill in your weight to see how much protein, carbs and fat to eat per day.</p>`;
  $("#food-notes").onchange = (e) => saveRoutine({ food_notes: e.target.value }, "Food notes saved");

  const prof = await api("/api/profile");
  const pf = ["goal", "equipment", "experience", "injuries", "cardio"];
  pf.forEach((k) => ($("#p-" + k).value = prof[k] || ""));
  $("#p-min").value = prof.session_minutes ?? "";
  $("#p-gym-photos").onclick = () => {
    $("#p-equipment").value = prof.gym_from_photos;
    toast("Filled in from your gym photos. Check it, then press Save.");
  };
  $("#p-save").onclick = async () => {
    const body = Object.fromEntries(pf.map((k) => [k, $("#p-" + k).value]));
    body.session_minutes = $("#p-min").value ? +$("#p-min").value : null;
    await api("/api/profile", { method: "PUT", body });
    toast("Training profile saved");
  };

  $("#sched-title").textContent = off ? "My training week" : "My rugby schedule";
  $("#sched-help").textContent = off
    ? "The days you want to do gym, cardio or rest. The coach keeps them and sets how hard each one is."
    : "Fixed days. The coach plans gym, cardio and rest around these.";
  const choices = off
    ? [["free", "Free (coach decides)"], ["gym", "Gym"], ["cardio", "Cardio"], ["gym+cardio", "Gym + cardio"], ["rest", "Rest"]]
    : [["free", "Free (coach decides)"], ["rugby", "Rugby training"], ["match", "Match"], ["gym", "Gym"], ["cardio", "Cardio"], ["gym+cardio", "Gym + cardio"], ["rest", "Rest (fixed)"]];
  const sched = await api("/api/schedule");
  $("#schedule").innerHTML = sched
    .map((d) => `<label for="s${d.weekday}">${d.name}</label><select id="s${d.weekday}" data-wd="${d.weekday}">
      ${choices.map(([v, l]) => `<option value="${v}" ${v === d.activity ? "selected" : ""}>${l}</option>`).join("")}</select>`)
    .join("");
  $$("#schedule select").forEach((el) => (el.onchange = async () => {
    await api("/api/schedule", { method: "PUT", body: [{ weekday: +el.dataset.wd, activity: el.value }] });
    toast("Schedule saved");
  }));
}

// ---------- wiring ----------
$("#prev-day").onclick = () => setDate(addDays(state.date, -1));
$("#next-day").onclick = () => setDate(addDays(state.date, 1));
$("#day-picker").onchange = (e) => e.target.value && setDate(e.target.value);
$("#ask-coach").onclick = askCoach;
$("#save-note").onclick = async () => {
  await api(`/api/notes/${state.date}`, { method: "PUT", body: { note: $("#day-note").value } });
  toast("Note saved");
};
$$("#range button").forEach((b) => (b.onclick = () => {
  state.range = +b.dataset.n;
  $$("#range button").forEach((x) => x.classList.toggle("on", x === b));
  loadTrends();
}));
window.addEventListener("hashchange", showTab);
// Any failed save or load that is not handled on the spot still shows a message,
// so nothing fails silently (a note, feedback or schedule change that did not save).
window.addEventListener("unhandledrejection", (e) => {
  toast("Not saved / not loaded: " + (e.reason?.message || e.reason || "unknown error"));
});
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
  if (!$("#tab-trends").hidden) loadTrends();
});

async function autoSync() {
  // Fresh WHOOP data when I open the app, without pressing "Sync now".
  if (!state.status?.sync_due) return;
  try {
    const r = await api("/api/sync", { method: "POST" });
    state.date = null;
    await loadStatus();
    if (r.days) showTab();
  } catch (e) {
    toast("WHOOP sync: " + e.message);
  }
}

loadStatus().then(showTab).then(autoSync).catch((e) => toast(e.message));
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") api("/api/status").then((st) => { state.status = st; reloadIfNewVersion(); }).catch(() => {});
});
