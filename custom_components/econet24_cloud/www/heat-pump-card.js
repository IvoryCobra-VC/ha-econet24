// econet24 Heat Pump card: a whole heat pump dashboard (Overview / Control / Detail tabs)
// for Grant Aerona / Plum ecoMAX360i heat pumps exposed by the econet24_cloud integration.
// Cream in light mode, warm dark in dark mode (follows HA's own dark-mode setting).
// Entities are discovered from the entity registry by translation key: no entity ids to configure.
// Single file, no dependencies, no build step.

const CARD_VERSION = "1.2.1";
const PLATFORM = "econet24_cloud";

// Series colours, validated on the panel surface in each mode.
const SERIES = {
  light: ["#C2603F", "#3F6FAF", "#A8841A", "#7A5BA8", "#5E8B63", "#B0476E"],
  dark: ["#E07A55", "#6E9BE0", "#B8902A", "#A783D8", "#86B08A", "#D9779C"],
};

const pad = (n) => String(n).padStart(2, "0");
const hhmm = (d) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const minToHHMM = (m) => `${pad(Math.floor(m / 60) % 24)}:${pad(m % 60)}`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const numOf = (s) => (s && s.state !== "" && !isNaN(parseFloat(s.state)) && isFinite(s.state) ? parseFloat(s.state) : null);
const fmt = (v, d = 1) => (v == null || isNaN(v) ? "–" : Number(v).toFixed(d));
const dur = (ms) => { const m = Math.round(ms / 60000); return m >= 60 ? `${Math.floor(m / 60)}h ${pad(m % 60)}m` : `${m}m`; };
const toMin = (s) => { const m = /^(\d{1,2}):(\d{2})/.exec(String(s ?? "").trim()); return m ? ((+m[1]) * 60 + (+m[2])) % 1440 : null; };

// Bucket a [[t, v], ...] series into at most n averaged points so 24 h of 60 s samples stays light.
function downsample(points, t0, t1, n = 288) {
  const size = (t1 - t0) / n, out = [];
  let b = -1, sum = 0, cnt = 0, bt = 0;
  for (const [t, v] of points) {
    const k = Math.floor((t - t0) / size);
    if (k !== b) { if (cnt) out.push([bt / cnt, sum / cnt]); b = k; sum = 0; cnt = 0; bt = 0; }
    sum += v; cnt++; bt += t;
  }
  if (cnt) out.push([bt / cnt, sum / cnt]);
  return out;
}

// Two nodes count as the same one if they match on type and on what they do. A button never turns
// into a different button, so a tap can't land on another action.
const nodeKey = (n) => n.nodeType !== 1 ? "" : [n.id, n.dataset.act, n.dataset.tab, n.dataset.chart, (n.getAttribute("class") || "").split(" ")[0]].join("~");
const sameNode = (a, b) => a.nodeType === b.nodeType && a.nodeName === b.nodeName && nodeKey(a) === nodeKey(b);

// Make `cur` look like `next`, touching only what differs. Rebuilding the whole card on every
// update loses the page's scroll position in some browsers.
function patchNode(cur, next, root) {
  if (cur.nodeType !== 1) { if (cur.nodeValue !== next.nodeValue) cur.nodeValue = next.nodeValue; return; }
  for (const { name } of [...cur.attributes]) if (!next.hasAttribute(name)) cur.removeAttribute(name);
  for (const { name, value } of [...next.attributes]) {
    if (cur.getAttribute(name) === value) continue;
    cur.setAttribute(name, value);
    if (name === "value" && cur !== root.activeElement) cur.value = value;
  }
  // Custom elements (ha-icon) look after their own contents.
  if (!cur.nodeName.includes("-")) patchChildren(cur, next, root);
}

function patchChildren(cur, next, root) {
  let at = cur.firstChild;
  for (const want of [...next.childNodes]) {
    let match = at;
    while (match && !sameNode(match, want)) match = match.nextSibling;
    if (!match) { cur.insertBefore(want, at); continue; }
    while (at !== match) { const gone = at; at = at.nextSibling; gone.remove(); }
    at = match.nextSibling;
    patchNode(match, want, root);
  }
  while (at) { const gone = at; at = at.nextSibling; gone.remove(); }
}

class Econet24HeatPumpCard extends HTMLElement {
  static getStubConfig() { return {}; }

  setConfig(config) {
    if (config && typeof config !== "object") throw new Error("Invalid configuration");
    this._config = { ...(config || {}) };
    if (this._config.rooms != null && !Array.isArray(this._config.rooms)) throw new Error("`rooms` must be a list");
    const tabs = this._tabs();
    const want = (location.hash.match(/tab=(\w+)/) || [])[1] || localStorage.getItem("econet24-hp-card-tab") || "overview";
    this._tab = tabs.some((t) => t[0] === want) ? want : "overview";
    this._hist = {};
    this._daily = [];
    this._costDaily = [];
    this._charts = {};
    this._armed = null;
    this._pendingNum = {};
    this._draft = {};
    this._histKey = null;
    if (this._hass) { this._fetchHistory(); this._render(true); }
  }

  connectedCallback() {
    if (this._config?.load_fonts !== false && !document.getElementById("econet24-hp-card-fonts")) {
      const link = document.createElement("link");
      link.id = "econet24-hp-card-fonts";
      link.rel = "stylesheet";
      link.href = "https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,400;8..60,500;8..60,600&family=Inter:wght@400;500;600&display=swap";
      document.head.appendChild(link);
    }
    clearInterval(this._tick); clearInterval(this._histTimer);
    this._tick = setInterval(() => this._render(), 30000);
    this._histTimer = setInterval(() => this._fetchHistory(), 5 * 60000);
  }

  disconnectedCallback() {
    clearInterval(this._tick);
    clearInterval(this._histTimer);
  }

  set hass(hass) {
    this._hass = hass;
    this._buildMap();
    // Fetch history as soon as entities are known, and again if the set of charted entities changes.
    const key = this._historyIds().join(",");
    if (key && key !== this._histKey) { this._histKey = key; this._fetchHistory(); }
    if (!this._pending) {
      this._pending = true;
      setTimeout(() => { this._pending = false; this._render(); }, 1000);
    }
  }

  getCardSize() { return 12; }
  getGridOptions() { return { columns: "full", rows: "auto", min_columns: 6 }; }

  // ---------- entity discovery ----------

  // translation_key -> entity_id, per domain, for the configured (or first) econet24_cloud device.
  _buildMap() {
    const ents = this._hass && this._hass.entities;
    if (!ents) { this._map = {}; return; }
    if (ents === this._entsRef && this._map && this._mapDevice === this._config?.device) return;
    this._entsRef = ents;
    this._mapDevice = this._config?.device;
    const ours = Object.values(ents).filter((e) => e && e.platform === PLATFORM && e.translation_key);
    let device = this._config?.device;
    if (!device) {
      const first = ours.find((e) => e.device_id);
      device = first ? first.device_id : undefined;
    }
    const map = {};
    for (const e of ours) {
      if (device && e.device_id !== device) continue;
      const domain = e.entity_id.split(".")[0];
      (map[domain] = map[domain] || {})[e.translation_key] = e.entity_id;
    }
    this._map = map;
  }

  // Entity id for a translation key (domain defaults to sensor), or undefined.
  _id(key, domain = "sensor") { return this._map && this._map[domain] && this._map[domain][key]; }
  _st(id) { return id && this._hass ? this._hass.states[id] : undefined; }
  _s(key, domain) { return this._st(this._id(key, domain)); }
  _n(key, domain) { return numOf(this._s(key, domain)); }
  // Some controllers don't fill in the 0.1 °C readings: use the whole-degree ones there.
  _preciseOr(precise, whole) {
    const p = this._id(precise), w = this._id(whole);
    return p && (numOf(this._st(p)) != null || numOf(this._st(w)) == null) ? p : w || p;
  }
  _flowId() { return this._preciseOr("flow_temp_precise", "flow_temp"); }
  _retId() { return this._preciseOr("return_temp_precise", "return_temp"); }
  _dark() { return !!(this._hass && this._hass.themes && this._hass.themes.darkMode); }
  _rooms() { return (this._config.rooms || []).filter((r) => r && r.temperature); }
  _roomTarget() {
    if (this._config.room_target != null) return Number(this._config.room_target);
    const a = this._s("curve_recommendation")?.attributes?.room_target;
    return a != null && !isNaN(parseFloat(a)) ? parseFloat(a) : 18;
  }
  _currency() { return this._config.tariff?.currency ?? "£"; }
  _formatState(stateObj, state) {
    try { if (this._hass.formatEntityState) return this._hass.formatEntityState(stateObj, state); } catch (e) { /* fall through */ }
    return state ?? stateObj.state;
  }

  _historyIds() {
    const ids = [this._flowId(), this._retId(), this._id("outdoor_temp"), this._id("dhw_temp"),
      this._id("electric_power"), this._id("heat_output"), this._id("compressor_freq"),
      ...this._rooms().map((r) => r.temperature)];
    return [...new Set(ids.filter(Boolean))];
  }

  async _fetchHistory() {
    if (!this._hass || !this._hass.callWS || !this._config) return;
    const ids = this._historyIds();
    if (ids.length) {
      const end = new Date(), start = new Date(end - 24 * 3600e3);
      try {
        const res = await this._hass.callWS({
          type: "history/history_during_period", start_time: start.toISOString(), end_time: end.toISOString(),
          entity_ids: ids, minimal_response: true, no_attributes: true, significant_changes_only: false,
        });
        const hist = {};
        for (const id of ids) {
          const pts = [];
          for (const e of res[id] || []) {
            const v = parseFloat(e.s), t = (e.lu ?? e.lc) * 1000;
            if (!isNaN(v) && t) pts.push([Math.max(t, +start), v]);
          }
          // Sensors only record changes: carry the last value on to now.
          if (pts.length) pts.push([+end, pts[pts.length - 1][1]]);
          hist[id] = downsample(pts, +start, +end);
        }
        this._hist = hist;
        this._range = [+start, +end];
      } catch (e) { /* keep last good data */ }
    }
    const heatId = this._id("heat_delivered"), elecId = this._id("electricity_from_power");
    if (heatId && elecId) {
      try {
        const d0 = new Date(); d0.setHours(0, 0, 0, 0); d0.setDate(d0.getDate() - 6);
        let since = null;
        const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(this._config.cop_since || ""));
        if (m) since = new Date(+m[1], +m[2] - 1, +m[3]);
        const st = await this._hass.callWS({
          type: "recorder/statistics_during_period", start_time: d0.toISOString(), period: "day",
          statistic_ids: [heatId, elecId], types: ["change"],
        });
        const heat = st[heatId] || [], elec = st[elecId] || [];
        this._daily = heat.map((h) => {
          const e = elec.find((x) => x.start === h.start);
          return { day: new Date(h.start), heat: h.change, elec: e ? e.change : null };
        }).filter((d) => d.heat != null && d.elec > 0.5 && (!since || d.day >= since));
      } catch (e) { /* ignore */ }
    }
    const costIds = [this._config.cost_today, this._compare()?.cost_today].filter(Boolean);
    if (costIds.length) {
      try {
        const d0 = new Date(); d0.setHours(0, 0, 0, 0); d0.setDate(d0.getDate() - 6);
        const st = await this._hass.callWS({
          type: "recorder/statistics_during_period", start_time: d0.toISOString(), period: "day",
          statistic_ids: costIds, types: ["state"],
        });
        const days = [];
        for (let i = 0; i < 7; i++) { const d = new Date(d0); d.setDate(d.getDate() + i); days.push(d); }
        const pick = (id, d) => {
          const row = (st[id] || []).find((x) => new Date(x.start).toDateString() === d.toDateString());
          return row && row.state != null ? row.state : null;
        };
        const [a, b] = [this._config.cost_today, this._compare()?.cost_today];
        const today = new Date().toDateString();
        const live = (id) => (id ? numOf(this._st(id)) : null);
        this._costDaily = days.map((d) => {
          const isToday = d.toDateString() === today;
          const main = a ? (isToday ? live(a) ?? pick(a, d) : pick(a, d)) : null;
          const cmp = b ? (isToday ? live(b) ?? pick(b, d) : pick(b, d)) : null;
          return { day: d, main, cmp };
        }).filter((x) => (x.main ?? 0) > 0.005 || (x.cmp ?? 0) > 0.005);
      } catch (e) { /* ignore */ }
    }
    this._render();
  }

  // ---------- small building blocks ----------

  _colours() { return SERIES[this._dark() ? "dark" : "light"]; }

  // SVG line chart. Lines use non-scaling strokes so the viewBox can stretch to any width;
  // axis labels are HTML so text never distorts.
  _lineChart(id, series, opts = {}) {
    series = series.filter((s) => s.points);
    const [t0, t1] = this._range || [Date.now() - 864e5, Date.now()];
    const all = series.flatMap((s) => s.points.map((p) => p[1]));
    if (!all.length) return `<div class="chart empty-chart">Loading history…</div>`;
    const stepY = opts.stepY || 5;
    let lo = Math.min(...all), hi = Math.max(...all);
    if (opts.min != null) lo = Math.min(lo, opts.min);
    const span = hi - lo || 1;
    lo = Math.floor((lo - span * 0.08) / stepY) * stepY;
    hi = Math.ceil((hi + span * 0.08) / stepY) * stepY;
    if (opts.min != null && lo < opts.min) lo = opts.min;
    if (hi <= lo) hi = lo + stepY;
    const W = 1000, H = opts.h || 200;
    const x = (t) => ((t - t0) / (t1 - t0)) * W, y = (v) => H - ((v - lo) / (hi - lo)) * H;
    const ticksY = [];
    const nY = (hi - lo) / stepY;
    const every = Math.max(1, Math.ceil(nY / 4));
    for (let v = lo; v <= hi + 1e-9; v += stepY * every) ticksY.push(+v.toFixed(6));
    const ticksX = [];
    const first = new Date(t0); first.setMinutes(0, 0, 0); first.setHours(Math.ceil((first.getHours() + 1) / 6) * 6);
    for (let t = +first; t < t1; t += 6 * 3600e3) ticksX.push(t);
    this._charts[id] = { series, t0, t1, unit: opts.unit || "", dp: opts.dp ?? 1 };
    const paths = series.filter((s) => s.points.length).map((s) => `<path d="${s.points.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("")}"
      fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`).join("");
    const grid = ticksY.map((v) => `<line x1="0" x2="${W}" y1="${y(v)}" y2="${y(v)}" class="grid" vector-effect="non-scaling-stroke"/>`).join("");
    const legend = series.length > 1 ? `<div class="legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>` : "";
    return `${legend}<div class="chart" data-chart="${id}" style="--h:${H}px">
      <div class="yax">${ticksY.map((v) => `<span style="top:${(y(v) / H) * 100}%">${v}${opts.unitShort ?? ""}</span>`).join("")}</div>
      <div class="plot">
        <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${grid}${paths}</svg>
        <div class="xax">${ticksX.map((t) => `<span style="left:${(x(t) / W) * 100}%">${hhmm(new Date(t))}</span>`).join("")}</div>
        <div class="cross"></div><div class="tip"></div>
      </div></div>`;
  }

  _showTip(plot, clientX) {
    const el = plot.closest(".chart[data-chart]");
    const c = el && this._charts[el.dataset.chart];
    if (!c) return;
    const cross = el.querySelector(".cross"), tip = el.querySelector(".tip");
    const r = plot.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (clientX - r.left) / r.width));
    const t = c.t0 + f * (c.t1 - c.t0);
    const rows = c.series.map((s) => {
      let best = null;
      for (const p of s.points) if (!best || Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
      return best ? `<div><i style="background:${s.color}"></i>${esc(s.name)}<b>${best[1].toFixed(c.dp)}${c.unit}</b></div>` : "";
    }).join("");
    cross.style.left = tip.style.left = `${f * 100}%`;
    tip.classList.toggle("flip", f > 0.6);
    tip.innerHTML = `<div class="tt">${hhmm(new Date(t))}</div>${rows}`;
    el.classList.add("hover");
    this._hovering = true;
  }

  // One set of listeners for the whole card, so they survive redraws.
  _bind(root) {
    root.addEventListener("click", (e) => {
      const b = e.target.closest("[data-tab], [data-act]");
      if (!b) return;
      if (b.dataset.act) { this._onAction(b.dataset.act); return; }
      this._tab = b.dataset.tab;
      try { localStorage.setItem("econet24-hp-card-tab", this._tab); } catch (err) { /* private mode */ }
      this._render(true);
    });
    root.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.id === "sched") this._onAction("sched"); });
    const move = (e) => { const plot = e.target.closest(".plot"); if (plot) this._showTip(plot, e.clientX); };
    root.addEventListener("pointermove", move);
    root.addEventListener("pointerdown", move);
    root.addEventListener("pointerout", (e) => {
      const plot = e.target.closest(".plot");
      if (!plot || (e.relatedTarget && plot.contains(e.relatedTarget))) return;
      plot.closest(".chart").classList.remove("hover");
      this._hovering = false;
    });
  }

  _status() {
    const runningS = this._s("compressor_running", "binary_sensor");
    const hz = this._n("compressor_freq");
    const on = runningS ? runningS.state === "on" : hz != null && hz > 0;
    const dhw = this._s("three_way_valve")?.state === "hot_water";
    const ws = this._s("work_state")?.state;
    const off = typeof ws === "string" && ws.toLowerCase() === "off";
    return {
      on, dhw,
      label: off ? "Off" : !on ? "Idle" : dhw ? "Heating hot water" : "Heating the house",
      icon: !on ? "heat-pump-outline" : dhw ? "water-boiler" : "radiator",
    };
  }

  // ---------- tariff ----------

  _bands() {
    const t = this._config.tariff;
    if (!t || !Array.isArray(t.bands) || !t.bands.length) return null;
    const bands = t.bands.map((b, i) => {
      const from = toMin(b.from), to = toMin(b.to);
      return { name: String(b.name || `Band ${i + 1}`), from, to, timed: from != null && to != null, rateSrc: b.rate, color: b.color, i };
    });
    for (const b of bands) b.rate = typeof b.rateSrc === "number" ? b.rateSrc
      : typeof b.rateSrc === "string" && b.rateSrc.trim() !== "" && isFinite(b.rateSrc) ? parseFloat(b.rateSrc)
      : typeof b.rateSrc === "string" ? numOf(this._st(b.rateSrc.trim())) : null;
    // Colour: explicit, else cheaper than the catch-all band = green, dearer = red, else a palette.
    const base = bands.find((b) => !b.timed);
    const pal = this._colours();
    for (const b of bands) {
      if (b.color && CSS.supports("color", String(b.color))) { b.bg = esc(b.color); continue; }
      if (!b.timed) { b.bg = "var(--off)"; continue; }
      const ref = base && base.rate != null ? base.rate : null;
      if (ref != null && b.rate != null && b.rate < ref) b.bg = "var(--super)";
      else if (ref != null && b.rate != null && b.rate > ref) b.bg = "var(--peak)";
      else b.bg = pal[(b.i + 1) % pal.length];
    }
    return bands;
  }

  _bandAt(bands, m) {
    for (const b of bands) {
      if (!b.timed) continue;
      if (b.from === b.to) return b;
      if (b.from < b.to ? m >= b.from && m < b.to : m >= b.from || m < b.to) return b;
    }
    return bands.find((b) => !b.timed) || null;
  }

  _rateText(v) {
    if (v == null) return "–";
    const minor = this._config.tariff?.minor_unit;
    if (minor) return `${(v * 100).toFixed(2)}${esc(minor)}`;
    return `${esc(this._currency())}${v.toFixed(v < 1 ? 4 : 2)}`;
  }

  // Optional second tariff to compare against: { name, rate (number or entity, per kWh, all day),
  // cost_today, cost_month }. Its costs come from your own sensors, priced on the same kWh.
  _compare() {
    const c = this._config.compare;
    return c && typeof c === "object" && (c.cost_today || c.cost_month) ? c : null;
  }

  _rateOf(src) {
    if (typeof src === "number") return src;
    if (typeof src === "string" && src.trim() !== "") return isFinite(src) ? parseFloat(src) : numOf(this._st(src.trim()));
    return null;
  }

  _compareBlock() {
    const cmp = this._compare();
    const cur = esc(this._currency());
    const mainName = esc(this._config.tariff?.short_name || this._config.tariff?.name || "This tariff");
    const cmpName = esc(cmp.short_name || cmp.name || "Other tariff");
    const val = (id) => (id ? numOf(this._st(id)) : null);
    const rows = [["Today", this._config.cost_today, cmp.cost_today], ["This month", this._config.cost_month, cmp.cost_month]]
      .filter((r) => r[1] || r[2]);
    const c = this._colours();
    const body = rows.map(([lbl, a, b]) => {
      const va = val(a), vb = val(b);
      const diff = va != null && vb != null ? vb - va : null;
      const note = diff == null || Math.abs(diff) < 0.005 ? ""
        : `<span class="cmp-d">${diff > 0 ? mainName : cmpName} ${cur}${Math.abs(diff).toFixed(2)} cheaper</span>`;
      return `<div class="cmp-r"><span class="cmp-l">${lbl}</span><b>${a ? `${cur}${fmt(va, 2)}` : "–"}</b><b>${b ? `${cur}${fmt(vb, 2)}` : "–"}</b>${note}</div>`;
    }).join("");
    const rate = this._rateOf(cmp.rate);
    return `<div class="cmp">
      <div class="cmp-r cmp-h"><span class="cmp-l">Heat pump</span><span><i style="background:${c[0]}"></i>${mainName}</span><span><i style="background:${c[1]}"></i>${cmpName}</span></div>
      ${body}
      ${rate != null ? `<div class="cmp-rate">${esc(cmp.name || cmpName)}: <b>${this._rateText(rate)}</b> all day</div>` : ""}
    </div>`;
  }

  _costBars() {
    const d = this._costDaily, cmp = this._compare();
    if (!d.length) return `<div class="chart empty-chart">Builds up day by day</div>`;
    const c = this._colours(), cur = this._currency();
    const max = Math.max(0.01, ...d.flatMap((x) => [x.main ?? 0, x.cmp ?? 0]));
    const mainName = this._config.tariff?.short_name || this._config.tariff?.name || "This tariff";
    const cmpName = cmp ? cmp.short_name || cmp.name || "Other tariff" : null;
    const legend = cmp ? `<div class="legend"><span><i style="background:${c[0]}"></i>${esc(mainName)}</span><span><i style="background:${c[1]}"></i>${esc(cmpName)}</span></div>` : "";
    const bars = d.map((x) => {
      const lbl = x.day.toLocaleDateString(this._hass?.locale?.language || undefined, { weekday: "short" });
      const one = (v, col) => `<i style="height:${v == null ? 0 : (v / max) * 100}%;background:${col}"></i>`;
      const tip = `${lbl}: ${esc(mainName)} ${x.main == null ? "–" : cur + x.main.toFixed(2)}${cmp ? ` · ${esc(cmpName)} ${x.cmp == null ? "–" : cur + x.cmp.toFixed(2)}` : ""}`;
      const top = x.main != null ? x.main : x.cmp;
      return `<div class="bar" title="${esc(tip)}"><span class="bv">${top == null ? "" : this._money(top, cur)}</span>
        <div class="pair">${one(x.main, c[0])}${cmp ? one(x.cmp, c[1]) : ""}</div><span class="bl">${esc(lbl)}</span></div>`;
    }).join("");
    return `${legend}<div class="bars">${bars}</div>`;
  }

  _costRow() {
    if (this._compare()) return this._compareBlock();
    const today = this._config.cost_today, month = this._config.cost_month;
    if (!today && !month) return "";
    const c = esc(this._currency());
    const v = (id) => fmt(numOf(this._st(id)), 2);
    return `<div class="kv-row">${today ? `<span>Heat pump today</span><b>${c}${v(today)}</b>` : ""}${month ? `<span>This month</span><b>${c}${v(month)}</b>` : ""}</div>`;
  }

  _tariff(now) {
    const bands = this._bands();
    if (!bands) {
      const cost = this._costRow();
      return cost ? `<section class="tariff"><h2>Cost</h2>${cost}</section>` : "";
    }
    const m = now.getHours() * 60 + now.getMinutes();
    const cur = this._bandAt(bands, m);
    // When does the current band end, and when does the cheapest band next start?
    let endIn = null;
    for (let k = 1; k <= 1440; k++) if (this._bandAt(bands, (m + k) % 1440) !== cur) { endIn = k; break; }
    const priced = bands.filter((b) => b.rate != null);
    const cheap = priced.length ? priced.reduce((a, b) => (b.rate < a.rate ? b : a)) : null;
    let cheapIn = null;
    if (cheap && cheap !== cur) for (let k = 1; k <= 1440; k++) if (this._bandAt(bands, (m + k) % 1440) === cheap) { cheapIn = k; break; }
    const endTxt = endIn != null ? ` · ends ${hhmm(new Date(+now + endIn * 60000 - now.getSeconds() * 1000))}` : "";
    const headline = !cur ? "No band covers this time"
      : cheap && cur === cheap ? `${esc(cur.name)} now (cheapest)${endTxt}`
      : `${esc(cur.name)} now${endTxt}${cheapIn != null ? ` · ${esc(cheap.name)} in ${dur(cheapIn * 60000)}` : ""}`;
    const segs = [];
    for (let i = 0; i < 48; i++) {
      const b = this._bandAt(bands, i * 30);
      segs.push(`<i style="background:${b ? b.bg : "var(--bar)"}" title="${minToHHMM(i * 30)} ${esc(b ? b.name : "")}"></i>`);
    }
    const nowPct = (m / 1440) * 100;
    const rows = bands.map((b) => `<div class="band ${b === cur ? "cur" : ""}"><i class="sw" style="background:${b.bg}"></i><span class="bn">${esc(b.name)}</span>
      <span class="bw">${b.timed ? `${minToHHMM(b.from)} – ${minToHHMM(b.to)}` : "all other times"}</span><b>${this._rateText(b.rate)}</b></div>`).join("");
    return `<section class="tariff">
      <h2>${esc(this._config.tariff.name || "Tariff")}</h2>
      <div class="now-band"><span class="dot" style="background:${cur ? cur.bg : "var(--muted)"}"></span>${headline}</div>
      <div class="timeline"><div class="segs">${segs.join("")}</div><div class="needle" style="left:${nowPct}%"></div>
        <div class="tl-ax"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div></div>
      <div class="bands">${rows}</div>
      ${this._costRow()}
    </section>`;
  }

  // ---------- Overview ----------

  _overview(now) {
    const c = this._colours();
    const st = this._status();
    const flowId = this._flowId(), retId = this._retId();
    const flow = numOf(this._st(flowId)), ret = numOf(this._st(retId));
    const rate = this._n("flow_rate");
    const dt = flow != null && ret != null ? flow - ret : null;
    const cylS = this._s("dhw_temp");
    const cyl = numOf(cylS), cylSet = this._n("dhw_setpoint") ?? this._n("dhw_target", "number");
    const kw = this._n("electric_power"), out = this._n("heat_output");
    const cylPct = cyl == null ? 0 : Math.min(100, Math.max(0, ((cyl - 10) / 50) * 100));
    const target = this._roomTarget();

    const chips = [
      dt != null ? `<span>ΔT <b>${fmt(dt, flowId === this._id("flow_temp_precise") ? 1 : 0)}°</b></span>` : "",
      this._id("flow_rate") ? `<span>Flow rate <b>${fmt(rate, 0)} L/min</b></span>` : "",
      this._id("electric_power") ? `<span>In <b>${fmt(kw)} kW</b></span>` : "",
      this._id("heat_output") ? `<span>Out <b>${fmt(out)} kW</b></span>` : "",
    ].join("");

    const stateSec = `<section class="state ${st.on ? "on" : ""}">
        <div class="st-head"><ha-icon icon="mdi:${st.icon}"></ha-icon><span>${st.label}</span></div>
        <div class="fr">
          ${flowId ? `<div><span class="lbl">Flow</span><span class="big">${fmt(flow, 0)}<small>°</small></span></div>` : ""}
          ${flowId && retId ? `<ha-icon class="arr" icon="mdi:arrow-right"></ha-icon>` : ""}
          ${retId ? `<div><span class="lbl">Return</span><span class="big">${fmt(ret, 0)}<small>°</small></span></div>` : ""}
        </div>
        ${chips ? `<div class="chips">${chips}</div>` : ""}
      </section>`;

    const cylSec = cylS ? `<section class="cyl">
        <h2>Hot water</h2>
        <div class="cyl-body">
          <div class="tank"><i style="height:${cylPct}%"></i>${cylSet != null ? `<b style="bottom:${Math.min(100, Math.max(0, ((cylSet - 10) / 50) * 100))}%"></b>` : ""}</div>
          <div><span class="big">${fmt(cyl)}<small>°</small></span>${cylSet != null ? `<span class="sub">target ${fmt(cylSet, 0)}°</span>` : ""}</div>
        </div>
      </section>` : "";

    const effBig = [
      this._id("cop_today") ? `<div><span class="big">${fmt(this._n("cop_today"), 2)}</span><span class="lbl">COP today</span></div>` : "",
      this._id("scop_measured") ? `<div><span class="big">${fmt(this._n("scop_measured"), 2)}</span><span class="lbl">SCOP measured</span></div>` : "",
    ].join("");
    const effSub = [
      this._id("cop_live") ? `now ${fmt(this._n("cop_live"), 1)}` : "",
      this._id("heat_today") && this._id("electricity_today") ? `${fmt(this._n("heat_today"), 1)} kWh heat for ${fmt(this._n("electricity_today"), 1)} kWh today` : "",
    ].filter(Boolean).join(" · ");
    const effSec = effBig || effSub ? `<section class="eff">
        <h2>Efficiency</h2>
        ${effBig ? `<div class="eff-row">${effBig}</div>` : ""}
        <div class="sub">Measured from flow × ΔT${effSub ? ` · ${effSub}` : ""}</div>
      </section>` : "";

    const heroParts = [stateSec, cylSec, effSec].filter(Boolean);
    const heroCls = heroParts.length === 3 ? "hero" : heroParts.length === 2 ? "row2" : "";

    const rooms = this._rooms();
    const roomTiles = rooms.map((r) => {
      const v = numOf(this._st(r.temperature)), h = r.humidity ? numOf(this._st(r.humidity)) : null;
      const d = v == null ? null : v - target;
      const cls = d == null ? "" : d < -1 ? "cold" : d > 1.5 ? "warm" : "ok";
      return `<div class="room ${cls}"><div class="rn">${esc(r.name || this._st(r.temperature)?.attributes?.friendly_name || r.temperature)}${r.note ? ` <em>${esc(r.note)}</em>` : ""}</div>
        <div class="rv">${fmt(v)}<small>°</small></div>
        <div class="rs">${d == null ? "" : `${d >= 0 ? "+" : ""}${d.toFixed(1)}° vs ${target}`}${h != null ? ` · ${Math.round(h)}%` : ""}</div></div>`;
    }).join("");
    const roomsSec = rooms.length ? `<section class="rooms-p"><h2>Rooms <span class="h-sub">target ${target}°</span></h2>
      <div class="rooms" style="--rcols:${Math.min(3, rooms.length)}">${roomTiles}</div></section>` : "";
    const tariffSec = this._tariff(now);

    const H = this._hist;
    const tempSeries = [
      flowId && { name: "Flow", color: c[0], points: H[flowId] || [] },
      retId && { name: "Return", color: c[2], points: H[retId] || [] },
      cylS && { name: "Cylinder", color: c[3], points: H[this._id("dhw_temp")] || [] },
      this._id("outdoor_temp") && { name: "Outdoor", color: c[1], points: H[this._id("outdoor_temp")] || [] },
    ].filter(Boolean);
    const temps = tempSeries.length ? this._lineChart("temps", tempSeries, { unit: "°C", unitShort: "°", stepY: 5, h: 210 }) : "";
    const roomChart = rooms.length ? this._lineChart("rooms", rooms.map((r, i) => ({ name: r.name || r.temperature, color: c[i % c.length], points: H[r.temperature] || [] })),
      { unit: "°C", unitShort: "°", stepY: 1, h: 170 }) : "";
    const copSec = this._id("heat_delivered") && this._id("electricity_from_power")
      ? `<section><h2>Daily COP <span class="h-sub">last 7 days</span></h2>${this._dailyBars()}</section>` : "";
    const costSec = this._config.cost_today
      ? `<section class="wide"><h2>Cost per day <span class="h-sub">heat pump · last 7 days</span></h2>${this._costBars()}</section>` : "";
    const roomChartSec = roomChart ? `<section><h2>Rooms <span class="h-sub">last 24 h</span></h2>${roomChart}</section>` : "";

    const pair = (a, b) => (a && b ? `<div class="row2">${a}${b}</div>` : a || b || "");
    return `
      ${heroParts.length ? `<div class="${heroCls}">${heroParts.join("")}</div>` : ""}
      ${pair(roomsSec, tariffSec)}
      ${temps ? `<section class="wide"><h2>Temperatures <span class="h-sub">last 24 h</span></h2>${temps}</section>` : ""}
      ${pair(roomChartSec, copSec)}
      ${costSec}`;
  }

  // Short money label so seven bars fit a phone: 58p, £8.24, £10.
  _money(v, cur) {
    if (cur === "£" && v < 1) return `${Math.round(v * 100)}p`;
    return esc(cur) + v.toFixed(v >= 10 ? 0 : 2);
  }

  _dailyBars() {
    const d = this._daily;
    if (!d.length) return `<div class="chart empty-chart">Builds up day by day</div>`;
    const c = this._colours()[0];
    const max = Math.max(5, ...d.map((x) => x.heat / x.elec));
    const bars = d.map((x) => {
      const cop = x.heat / x.elec;
      const lbl = x.day.toLocaleDateString(this._hass?.locale?.language || undefined, { weekday: "short" });
      return `<div class="bar" title="${esc(lbl)}: ${x.heat.toFixed(1)} kWh heat / ${x.elec.toFixed(1)} kWh electricity">
        <span class="bv">${cop.toFixed(1)}</span><i style="height:${(cop / max) * 100}%;background:${c}"></i><span class="bl">${esc(lbl)}</span></div>`;
    }).join("");
    return `<div class="bars">${bars}</div>`;
  }

  // ---------- Control ----------

  _select(key, label) {
    const id = this._id(key, "select");
    const s = this._st(id);
    if (!s || s.state === "unavailable") return ""; // not used in the current mode
    const opts = s.attributes.options || [];
    return `<div class="ctl"><span class="cl">${label}</span><div class="seg">${opts.map((o) => {
      const act = `sel|${id}|${o}`;
      const cur = s.state === o, armed = this._armed === act;
      return `<button data-act="${esc(act)}" class="${cur ? "cur" : ""} ${armed ? "armed" : ""}">${armed ? "Confirm" : esc(this._formatState(s, o))}</button>`;
    }).join("")}</div></div>`;
  }

  // A yes/no setting, as two buttons that need a second tap.
  _switch(key, label, hint) {
    const id = this._id(key, "switch");
    const s = this._st(id);
    if (!s || s.state === "unavailable") return "";
    return `<div class="ctl"><span class="cl">${label}</span>${hint ? `<span class="hint">${esc(hint)}</span>` : ""}
      <div class="seg">${[["on", "Yes"], ["off", "No"]].map(([o, text]) => {
        const act = `sw|${id}|${o}`, armed = this._armed === act;
        return `<button data-act="${esc(act)}" class="${s.state === o ? "cur" : ""} ${armed ? "armed" : ""}">${armed ? "Confirm" : text}</button>`;
      }).join("")}</div></div>`;
  }

  // confirm: the arrows only prepare a value, and nothing is sent until Set is tapped.
  _number(key, label, hint, confirm = false) {
    const id = this._id(key, "number");
    const s = this._st(id);
    if (!s || s.state === "unavailable") return "";
    const draft = this._draft[id];
    const v = draft ?? this._pendingNum[id] ?? numOf(s);
    const kind = confirm ? "draft" : "num";
    const step = s.attributes.step || 1;
    const dp = step < 1 ? 1 : 0;
    return `<div class="ctl num"><div><span class="cl">${label}</span>${hint ? `<span class="hint">${esc(hint)}</span>` : ""}</div>
      <div class="stepper"><button data-act="${kind}|${id}|-1" aria-label="Decrease"><ha-icon icon="mdi:minus"></ha-icon></button>
      <span class="nv ${draft != null || this._pendingNum[id] != null ? "pending" : ""}">${fmt(v, dp)}<small>${esc(s.attributes.unit_of_measurement || "")}</small></span>
      <button data-act="${kind}|${id}|1" aria-label="Increase"><ha-icon icon="mdi:plus"></ha-icon></button>
      ${draft != null ? `<button data-act="set|${id}" class="set armed">Set</button>` : ""}</div></div>`;
  }

  // Installer settings: only there when a service password is set in the integration options.
  _installer() {
    const two = !!this._st(this._id("circuit2_regulation", "select"));
    const circuit = (n) => {
      const pre = two ? `Circuit ${n}: ` : "", cap = (s) => (two ? pre + s[0].toLowerCase() + s.slice(1) : s);
      return [
        this._select(`circuit${n}_regulation`, cap("Regulation method")),
        this._switch(`circuit${n}_pump_blockade`, cap("Thermostat pump blockade"), "yes = the pump stops when the room reaches its target"),
        this._number(`circuit${n}_night_flow_reduction`, cap("Night flow reduction"), "fixed flow only", true),
        this._number(`circuit${n}_room_correction`, cap("Room temperature correction"), "", true),
      ];
    };
    const left = [...circuit(1), ...circuit(2)].join("");
    const right = [
      this._number("dhw_flow_correction", "Hot water temperature correction", "extra flow above the cylinder target", true),
      this._number("circuit_flow_correction", "Circuit temperature correction", "extra flow above what the circuit asks for", true),
      this._switch("heating_off_during_dhw", "Heating off during hot water"),
      this._number("circuit_critical_ignore_time", "Ignore circuit critical temperature after hot water", "", true),
      this._number("summer_start_temp", "Summer mode from", "outdoor temperature", true),
      this._number("winter_start_temp", "Winter mode from", "outdoor temperature", true),
    ].join("");
    if (!left && !right) return "";
    return `<section class="wide"><h2>Installer settings <span class="h-sub">change one at a time</span></h2>
      <p class="note">Wrong values here can leave you without heating. Note the old value first. Nothing is sent until you confirm.</p>
      <div class="inst"><div>${left}</div><div>${right}</div></div></section>`;
  }

  _control() {
    const schedS = this._s("dhw_schedule", "text");
    const sched = schedS && schedS.state !== "unavailable" ? schedS : null;
    const boostBtn = this._id("dhw_boost", "button");
    const boost = this._s("dhw_boost_active", "binary_sensor")?.state === "on";
    const warn = this._config.control_warning;
    const banner = warn ? `<div class="banner"><ha-icon icon="mdi:alert-outline"></ha-icon><span>${esc(warn)}</span></div>` : "";
    const heating = [
      this._select("hp_mode", "Heat pump"),
      this._select("season_mode", "Season"),
      this._select("circuit1_mode", "Circuit 1"),
      this._number("circuit1_day_temp", "Day room temperature"),
      this._number("circuit1_night_temp", "Night room temperature"),
      this._number("fixed_flow_temp", "Fixed flow temperature", "only used without weather compensation"),
      this._number("circuit1_curve", "Heating curve", "higher = hotter radiators, most in cold weather"),
      this._number("circuit1_curve_shift", "Curve shift", "moves the whole curve up or down"),
      this._number("circuit1_hysteresis", "Room hysteresis"),
    ].join("");
    const installer = this._config.show_installer === false ? "" : this._installer();
    const custom = sched && sched.state === "custom";
    const water = [
      this._select("dhw_mode", "Mode"),
      this._number("dhw_target", "Cylinder target", this._config.dhw_hint),
      this._number("dhw_hysteresis", "Hysteresis", "reheats when this far below target"),
      sched ? `<div class="ctl"><span class="cl">Schedule (every day)</span>
        ${custom ? `<span class="hint">The controller has a different schedule per day; saving here sets the same schedule every day.</span>` : ""}
        <div class="sched"><input id="sched" value="${esc(custom ? "" : sched.state)}" placeholder="02:00-05:00" spellcheck="false" aria-label="Hot water schedule">
        <button data-act="sched">Save</button></div></div>` : "",
      boostBtn ? `<div class="ctl"><span class="cl">Boost</span>
        <button class="wide-btn ${this._armed === "boost" ? "armed" : ""} ${boost ? "cur" : ""}" data-act="boost">
          <ha-icon icon="mdi:water-boiler"></ha-icon>${boost ? "Boost running" : this._armed === "boost" ? "Tap again to boost" : "Boost hot water now"}</button></div>` : "",
    ].join("");
    const sections = [
      heating ? `<section><h2>Heating</h2>${heating}</section>` : "",
      water ? `<section><h2>Hot water</h2>${water}</section>` : "",
    ].filter(Boolean);
    if (!sections.length && !installer) return `${banner}<section><h2>Control</h2><p class="note">No econet24 controls are available right now.</p></section>`;
    const last = this._s("last_write");
    return `${banner}
      <div class="${sections.length === 2 ? "row2" : ""}">${sections.join("")}</div>
      ${installer}
      <div class="foot">Changes go through the econet24 cloud and reach the controller in about 20 seconds; mode changes, boost and installer settings need a second tap.${last ? ` Last change: ${esc(this._formatState(last))}` : ""}</div>`;
  }

  // Resolves when econet24 has accepted the change or Home Assistant has reported why not.
  _call(domain, service, data) {
    return Promise.resolve(this._hass.callService(domain, service, data)).catch(() => {});
  }

  _sendNumber(id) {
    const value = this._pendingNum[id];
    // Home Assistant shows the error itself. Drop the number unless it was changed again.
    const done = () => { if (this._pendingNum[id] === value) { delete this._pendingNum[id]; this._render(); } };
    return this._call("number", "set_value", { entity_id: id, value }).then(done);
  }

  _dropDraft(id) {
    this._draftTimers = this._draftTimers || {};
    clearTimeout(this._draftTimers[id]);
    delete this._draft[id];
  }

  _onAction(act) {
    const [kind, id, ...rest] = act.split("|");
    const arg = rest.join("|");
    if (kind === "set") {
      const value = this._draft[id];
      if (value == null) return;
      this._dropDraft(id);
      this._pendingNum[id] = value;
      this._sendNumber(id);
      this._render(true);
      return;
    }
    if (kind === "num" || kind === "draft") {
      const s = this._st(id);
      if (!s) return;
      const step = s.attributes.step || 1;
      const cur = this._draft[id] ?? this._pendingNum[id] ?? numOf(s);
      if (cur == null) return;
      let v = Math.round((cur + step * Number(arg)) / step) * step;
      v = Math.min(s.attributes.max ?? 999, Math.max(s.attributes.min ?? -999, v));
      v = +v.toFixed(2);
      if (kind === "draft") {
        this._dropDraft(id);
        if (v !== (this._pendingNum[id] ?? numOf(s))) {
          this._draft[id] = v;
          this._draftTimers[id] = setTimeout(() => { this._dropDraft(id); this._render(true); }, 20000);
        }
        this._render(true);
        return;
      }
      this._pendingNum[id] = v;
      this._numTimers = this._numTimers || {};
      clearTimeout(this._numTimers[id]);
      this._numTimers[id] = setTimeout(() => this._sendNumber(id), 1500);
      this._render(true);
      return;
    }
    if (kind === "sched") {
      const el = this.shadowRoot.getElementById("sched");
      const val = el ? el.value.trim() : "";
      const sid = this._id("dhw_schedule", "text");
      // Afterwards show what the heat pump really has, in case the change was refused.
      if (val && sid) this._call("text", "set_value", { entity_id: sid, value: val }).then(() => setTimeout(() => {
        if (el.isConnected && el !== this.shadowRoot.activeElement) el.value = el.getAttribute("value");
      }, 1500));
      if (el) el.blur();
      this._render(true);
      return;
    }
    // Selects, switches and boost need a second tap within 4 s.
    const key = kind === "boost" ? "boost" : act;
    if ((kind === "sel" || kind === "sw") && this._st(id)?.state === arg) return;
    if (this._armed !== key) {
      this._armed = key;
      clearTimeout(this._armTimer);
      this._armTimer = setTimeout(() => { this._armed = null; this._render(true); }, 4000);
      this._render(true);
      return;
    }
    this._armed = null;
    clearTimeout(this._armTimer);
    if (kind === "boost") {
      const bid = this._id("dhw_boost", "button");
      if (bid) this._call("button", "press", { entity_id: bid });
    } else if (kind === "sw") this._call("switch", arg === "on" ? "turn_on" : "turn_off", { entity_id: id });
    else this._call("select", "select_option", { entity_id: id, option: arg });
    this._render(true);
  }

  // ---------- Detail ----------

  // rows: [label, key | entity_id-with-domain | function, dp?, unit?]. Rows with no entity are dropped.
  _kv(rows) {
    const out = rows.map(([label, ref, dp, unit]) => {
      let v;
      if (typeof ref === "function") { v = ref(); if (v == null) return ""; }
      else {
        const s = ref && ref.includes(".") ? this._st(ref) : this._s(ref);
        if (!s) return "";
        const n = numOf(s);
        v = n != null && dp != null
          ? `${n.toFixed(dp)}${unit ?? (s.attributes.unit_of_measurement ? " " + esc(s.attributes.unit_of_measurement) : "")}`
          : esc(this._formatState(s));
      }
      return `<div><span>${label}</span><b>${v}</b></div>`;
    }).join("");
    return out ? `<div class="kvs">${out}</div>` : "";
  }

  _sec(title, body, extra = "") { return body ? `<section><h2>${title}</h2>${body}${extra}</section>` : ""; }

  _detail() {
    const c = this._colours();
    const H = this._hist;
    const flowId = this._flowId(), retId = this._retId();
    const flow = numOf(this._st(flowId)), ret = numOf(this._st(retId));
    const precise = flowId != null && flowId === this._id("flow_temp_precise");
    const curve = this._s("curve_recommendation");
    const ca = curve ? curve.attributes : {};
    // Only outdoor temperatures near those already seen have a figure.
    const points = [-3, 0, 5, 10, 15].filter((t) => ca[`flow_at_${t}C`] != null);
    const curveTable = points.length ? `<div class="curve" style="--n:${points.length}">${points.map((t) =>
      `<div><span>${t}°</span><b>${esc(ca[`flow_at_${t}C`])}°</b></div>`).join("")}</div>` : "";
    const advice = (Array.isArray(ca.advice) ? ca.advice : ca.advice ? [ca.advice] : []).map((a) => `<li>${esc(a)}</li>`).join("");
    const curveFoot = [
      ca.slope_per_degC != null ? `slope ${esc(ca.slope_per_degC)} °/°C` : "",
      ca.usable_hours != null ? `usable hours ${esc(ca.usable_hours)}` : "",
      ca.mild_weather_starts_per_hour != null ? `mild-weather starts/h ${esc(ca.mild_weather_starts_per_hour)}` : "",
      ca.method ? `method ${esc(ca.method)}` : "",
      curve ? `updated ${esc(new Date(curve.last_changed).toLocaleString(this._hass?.locale?.language || undefined, { dateStyle: "medium", timeStyle: "short" }))}` : "",
    ].filter(Boolean).join(" · ");
    const powerSeries = [
      this._id("electric_power") && { name: "Electricity in", color: c[1], points: H[this._id("electric_power")] || [] },
      this._id("heat_output") && { name: "Heat out", color: c[0], points: H[this._id("heat_output")] || [] },
    ].filter(Boolean);
    const power = powerSeries.length ? this._lineChart("power", powerSeries, { unit: " kW", unitShort: "", stepY: 1, min: 0, h: 170, dp: 2 }) : "";
    const hz = this._id("compressor_freq") ? this._lineChart("hz", [{ name: "Compressor", color: c[3], points: H[this._id("compressor_freq")] || [] }],
      { unit: " Hz", unitShort: "", stepY: 10, min: 0, h: 150, dp: 0 }) : "";

    const cur = esc(this._currency());
    const bands = this._bands();
    const costRows = this._kv([
      ["Today", this._config.cost_today ? () => `${cur}${fmt(numOf(this._st(this._config.cost_today)), 2)}` : null],
      ["This month", this._config.cost_month ? () => `${cur}${fmt(numOf(this._st(this._config.cost_month)), 2)}` : null],
      ...(bands || []).map((b) => [esc(b.name), () => this._rateText(b.rate)]),
    ].filter((r) => r[1]));

    const water = this._kv([["Flow rate", "flow_rate", 1], ["System pressure", "water_pressure", 1], ["Hydraulic scheme", "hydraulic_scheme"]]);
    const cycling = this._kv([
      ["Starts last hour", "compressor_starts_last_hour", 0, ""], ["Starts today", "compressor_starts_today", 0, ""],
      ["Short runs today (under 10 min)", "short_runs_today", 0, ""]]);

    const pair = (a, b) => (a && b ? `<div class="row2">${a}${b}</div>` : a || b || "");
    const grid = [
      this._sec("Operation", this._kv([
        ["Work state", "work_state"], ["Demand", "demand"], ["3-way valve", "three_way_valve"],
        ["Thermostat signal", "thermostat_signal"], ["Main circulation pump", "main_pump"],
        ["Pump", "pump"], ["Compressor", "compressor_freq", 0], ["Fan", "fan_speed", 0],
        ["Work time", "work_time", 0]])),
      this._sec("Temperatures", this._kv([
        ["Outdoor", "outdoor_temp", 1], ["Flow", flowId, precise ? 1 : 0], ["Return", retId, precise ? 1 : 0],
        ["ΔT", () => (flow != null && ret != null ? `${(flow - ret).toFixed(1)} °C` : null)],
        ["Panel", "panel_temp", 1],
        ["Heat pump actual", "hp_actual_temp", 1], ["Heat pump target", "hp_target_temp", 1],
        ["Set temperature", "set_temp", 1], ["Preset temperature", "preset_temp", 1],
        ["Cylinder", "dhw_temp", 1], ["Cylinder setpoint", "dhw_setpoint", 1]])),
      water || cycling ? `<section>${water ? `<h2>Water</h2>${water}` : ""}${cycling ? `<h2 class="${water ? "h2b" : ""}">Cycling</h2>${cycling}` : ""}</section>` : "",
      this._sec("Energy", this._kv([
        ["Electricity in", "electric_power", 2], ["Heat out (measured)", "heat_output", 2],
        ["Heat out (onboard, overreads)", "heating_power", 2],
        ["Heat today", "heat_today", 1], ["Electricity today", "electricity_today", 1],
        ["Heat delivered total", "heat_delivered", 1],
        ["Electricity total (from power)", "electricity_from_power", 1],
        ["Onboard counter (undercounts)", "electricity_total", 1],
        ["Onboard periodic (undercounts)", "electricity_periodic", 1]])),
      this._sec("Efficiency", this._kv([
        ["COP now", "cop_live", 2, ""], ["COP today", "cop_today", 2, ""], ["SCOP (measured)", "scop_measured", 2, ""],
        ["COP (onboard)", "cop", 1, ""], ["SCOP (onboard)", "scop", 1, ""]]),
        `<p class="note">The controller's onboard COP figures overread. The measured ones use flow rate × ΔT${precise ? "" : ", and whole-degree flow/return readings make them jumpy"}, so trust daily COP and SCOP over COP now.</p>`),
      this._sec("Cost", costRows),
    ].filter(Boolean);

    const system = this._kv([
      ["Controller firmware", "controller_fw"], ["ecoTOUCH firmware", "ecotouch_fw"],
      ["Last settings change", "last_write"], ["Data", () => "econet24 cloud"]]);

    return `
      ${grid.length ? `<div class="grid3">${grid.join("")}</div>` : ""}
      ${curve ? `<section class="wide"><h2>Weather curve <span class="h-sub">recommendation</span></h2>
        <div class="curve-state">${esc(this._formatState(curve))}</div>${curveTable}
        ${advice ? `<ul class="advice">${advice}</ul>` : ""}
        ${curveFoot ? `<div class="foot">${curveFoot}</div>` : ""}</section>` : ""}
      ${pair(power ? `<section><h2>Power <span class="h-sub">last 24 h</span></h2>${power}</section>` : "",
        hz ? `<section><h2>Compressor <span class="h-sub">last 24 h</span></h2>${hz}</section>` : "")}
      <section class="wide"><h2>System</h2>${system}</section>`;
  }

  // ---------- render ----------

  _tabs() {
    const t = [["overview", "Overview"]];
    if (this._config?.show_control !== false) t.push(["control", "Control"]);
    t.push(["detail", "Detail"]);
    return t;
  }

  _empty() {
    return `<section><h2>No econet24 heat pump found</h2><p class="note">${this._config.device
      ? `No econet24_cloud entities belong to device <code>${esc(this._config.device)}</code>.`
      : "Add the econet24 Cloud integration first; this card finds its entities automatically."}</p></section>`;
  }

  _render(force) {
    if (!this._hass || !this._config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" }).innerHTML = `<style>${STYLE}</style><div class="hp"></div>`;
      this._bind(this.shadowRoot);
    }
    // Don't redraw under the user's finger: hovering a chart or typing a schedule.
    const active = this.shadowRoot.activeElement;
    if (!force && (this._hovering || (active && active.tagName === "INPUT"))) return;
    const now = new Date();
    const st = this._status();
    const found = this._map && Object.keys(this._map).length;
    const out = this._n("outdoor_temp");
    const tabs = this._tabs();
    if (!tabs.some((t) => t[0] === this._tab)) this._tab = "overview";
    const body = !found ? this._empty()
      : this._tab === "control" ? this._control() : this._tab === "detail" ? this._detail() : this._overview(now);

    const next = document.createElement("template");
    next.innerHTML = `<div class="hp ${this._dark() ? "dark" : ""}"><div class="wrap">
        <header>
          <h1>${esc(this._config.title ?? "Heat pump")}</h1>
          ${found ? `<span class="pill ${st.on ? "on" : ""}"><span class="dot"></span>${st.label}</span>` : ""}
          ${this._id("outdoor_temp") ? `<span class="outdoor"><ha-icon icon="mdi:thermometer"></ha-icon>${fmt(out)}° outside</span>` : ""}
          ${found ? `<nav>${tabs.map(([k, l]) => `<button data-tab="${k}" class="${this._tab === k ? "cur" : ""}">${l}</button>`).join("")}</nav>` : ""}
        </header>
        ${body}
      </div></div>`;
    patchNode(this.shadowRoot.querySelector(".hp"), next.content.firstElementChild, this.shadowRoot);
    this._hovering = false;
  }
}

const STYLE = `
:host { display:block; }
.hp {
  --bg:#F0EEE6; --panel:#FAF9F5; --ink:#1F1E1D; --ink2:#5E5D59; --muted:#8A8578; --line:#E3DFD3;
  --accent:#D97757; --accent-soft:#F5E3DA; --good:#5E8B63; --good-soft:#E3ECDF; --bar:#E8E4D8; --btn:#F0EEE6;
  --cold:#3F6FAF; --peak:#C2603F; --super:#5E8B63; --off:#D8D2C2;
  --serif:"Source Serif 4", Georgia, serif; --sans:Inter, system-ui, sans-serif;
  background:var(--bg); color:var(--ink); font-family:var(--sans); box-sizing:border-box;
  border-radius:var(--ha-card-border-radius, 12px); overflow:hidden; container-type:inline-size;
}
.hp.dark {
  --bg:#1A1917; --panel:#252420; --ink:#E9E6DC; --ink2:#B5B0A3; --muted:#857F72; --line:#34322D;
  --accent:#E08B6D; --accent-soft:#3A2A22; --good:#86B08A; --good-soft:#26322A; --bar:#34322D; --btn:#2E2C28;
  --cold:#6E9BE0; --peak:#E07A55; --super:#86B08A; --off:#4A4740;
}
.wrap { max-width:1240px; margin:0 auto; padding:20px 20px 28px; display:flex; flex-direction:column; gap:14px; }
ha-icon { --mdc-icon-size:20px; display:inline-flex; }
header { display:flex; align-items:center; gap:16px; flex-wrap:wrap; padding:2px 4px 4px; }
h1 { margin:0; font-family:var(--serif); font-weight:500; font-size:34px; letter-spacing:-0.5px; }
.pill { display:inline-flex; align-items:center; gap:8px; padding:7px 14px; border-radius:999px; background:var(--panel); border:1px solid var(--line); font-size:15px; color:var(--ink2); }
.pill .dot { width:8px; height:8px; border-radius:50%; background:var(--muted); }
.pill.on { background:var(--accent-soft); border-color:transparent; color:var(--accent); font-weight:600; }
.pill.on .dot { background:var(--accent); animation:pulse 2s infinite; }
@keyframes pulse { 50% { opacity:0.35; } }
.outdoor { display:inline-flex; align-items:center; gap:4px; color:var(--ink2); font-size:15px; }
.outdoor ha-icon { --mdc-icon-size:18px; color:var(--muted); }
nav { margin-left:auto; display:flex; background:var(--panel); border:1px solid var(--line); border-radius:999px; padding:4px; gap:2px; }
nav button { height:36px; padding:0 18px; border-radius:999px; border:0; background:transparent; font:500 15px var(--sans); color:var(--ink2); cursor:pointer; }
nav button.cur { background:var(--ink); color:var(--panel); }
section { background:var(--panel); border:1px solid var(--line); border-radius:18px; padding:16px 18px; display:flex; flex-direction:column; gap:12px; min-width:0; }
h2 { margin:0; font-family:var(--serif); font-weight:500; font-size:21px; display:flex; align-items:baseline; gap:10px; }
.h2b { margin-top:6px; }
.h-sub { font-family:var(--sans); font-size:13px; color:var(--muted); font-weight:400; }
.hero { display:grid; grid-template-columns:1.5fr 1fr 1.1fr; gap:14px; }
.row2 { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
.grid3 { display:grid; grid-template-columns:repeat(3,1fr); gap:14px; }
@container (max-width:900px) { .hero, .row2, .grid3 { grid-template-columns:1fr; } nav { margin-left:0; width:100%; } nav button { flex:1; } }
.lbl { font-size:13px; color:var(--muted); text-transform:uppercase; letter-spacing:0.06em; font-weight:500; }
.big { font-family:var(--serif); font-size:52px; font-weight:500; line-height:1; letter-spacing:-1px; display:block; font-variant-numeric:tabular-nums; }
.big small { font-size:0.62em; color:var(--ink2); margin-left:2px; vertical-align:0.42em; }
.sub { font-size:14px; color:var(--ink2); }
.state .st-head { display:flex; align-items:center; gap:10px; font-weight:600; font-size:17px; color:var(--ink2); }
.state .st-head ha-icon { --mdc-icon-size:24px; color:var(--muted); }
.state.on .st-head, .state.on .st-head ha-icon { color:var(--accent); }
.fr { display:flex; align-items:flex-end; gap:22px; }
.fr > div { display:flex; flex-direction:column; gap:6px; }
.fr .arr { color:var(--muted); margin-bottom:12px; --mdc-icon-size:26px; }
.chips { display:flex; flex-wrap:wrap; gap:8px; margin-top:auto; }
.chips span { background:var(--btn); border-radius:10px; padding:7px 11px; font-size:14px; color:var(--ink2); }
.chips b { color:var(--ink); font-weight:600; margin-left:3px; }
.cyl-body { display:flex; align-items:center; gap:20px; flex:1; }
.cyl-body > div:last-child { display:flex; flex-direction:column; gap:8px; }
.tank { position:relative; width:46px; height:120px; border-radius:23px; background:var(--bar); overflow:hidden; flex:none; }
.tank i { position:absolute; left:0; right:0; bottom:0; background:linear-gradient(to top, var(--accent), #E8A285); border-radius:0 0 23px 23px; }
.tank b { position:absolute; left:6px; right:6px; height:2px; background:var(--ink); opacity:0.55; border-radius:2px; }
.eff-row { display:flex; gap:26px; }
.eff-row > div { display:flex; flex-direction:column; gap:6px; }
.rooms-p .rooms { flex:1; }
.rooms { display:grid; grid-template-columns:repeat(var(--rcols, 3),minmax(0,1fr)); gap:10px; }
.room { background:var(--btn); border-radius:14px; padding:14px 16px; display:flex; flex-direction:column; gap:6px; border-left:4px solid var(--good); min-width:0; }
.room.cold { border-left-color:var(--cold); }
.room.warm { border-left-color:var(--accent); }
.rn { font-size:14px; color:var(--ink2); font-weight:500; }
.rn em { font-style:normal; font-size:11px; color:var(--muted); border:1px solid var(--line); border-radius:6px; padding:0 5px; margin-left:4px; }
.rv { font-family:var(--serif); font-size:44px; font-weight:500; line-height:1.05; font-variant-numeric:tabular-nums; }
.rv small { font-size:0.6em; color:var(--ink2); margin-left:1px; vertical-align:0.4em; }
.rs { font-size:13px; color:var(--muted); margin-top:auto; }
.now-band { display:flex; align-items:center; gap:8px; font-weight:600; font-size:16px; }
.now-band .dot { width:10px; height:10px; border-radius:50%; flex:none; }
.timeline { position:relative; padding-bottom:18px; }
.segs { display:grid; grid-template-columns:repeat(48,1fr); gap:1px; height:22px; }
.segs i { border-radius:3px; }
.needle { position:absolute; top:-4px; width:3px; height:30px; margin-left:-1.5px; background:var(--ink); border-radius:2px; box-shadow:0 0 0 2px var(--panel); }
.tl-ax { position:absolute; left:0; right:0; bottom:0; display:flex; justify-content:space-between; font-size:12px; color:var(--muted); font-variant-numeric:tabular-nums; }
.bands { display:flex; flex-direction:column; gap:6px; }
.band { display:grid; grid-template-columns:14px minmax(90px,140px) 1fr auto; align-items:center; gap:8px; font-size:14px; color:var(--ink2); padding:5px 8px; border-radius:10px; }
.band.cur { background:var(--btn); color:var(--ink); }
.band .sw { width:12px; height:12px; border-radius:4px; }
.band .bn { font-weight:500; }
.band .bw { color:var(--muted); font-size:13px; }
.band b { font-variant-numeric:tabular-nums; color:var(--ink); font-weight:600; }
.kv-row { display:flex; gap:8px; align-items:baseline; font-size:14px; color:var(--ink2); border-top:1px solid var(--line); padding-top:10px; margin-top:auto; }
.kv-row b { font-family:var(--serif); font-size:22px; font-weight:500; color:var(--ink); margin-right:auto; }
.legend { display:flex; flex-wrap:wrap; gap:14px; font-size:13px; color:var(--ink2); }
.legend span { display:inline-flex; align-items:center; gap:6px; }
.legend i { width:14px; height:3px; border-radius:2px; }
.chart { display:grid; grid-template-columns:34px 1fr; height:calc(var(--h) + 20px); }
.empty-chart { display:flex; align-items:center; justify-content:center; height:150px; color:var(--muted); font-size:14px; }
.yax { position:relative; height:var(--h); }
.yax span { position:absolute; right:8px; transform:translateY(-50%); font-size:11px; color:var(--muted); font-variant-numeric:tabular-nums; }
.plot { position:relative; height:var(--h); touch-action:pan-y; cursor:crosshair; }
.plot svg { width:100%; height:100%; display:block; overflow:visible; }
.grid { stroke:var(--line); stroke-width:1; }
.xax { position:absolute; left:0; right:0; top:100%; height:20px; }
.xax span { position:absolute; top:5px; transform:translateX(-50%); font-size:11px; color:var(--muted); font-variant-numeric:tabular-nums; }
.cross { position:absolute; top:0; bottom:0; width:1px; background:var(--ink2); opacity:0; pointer-events:none; }
.tip { position:absolute; top:6px; margin-left:12px; background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:8px 10px; font-size:13px; box-shadow:0 6px 20px rgba(0,0,0,0.12); opacity:0; pointer-events:none; white-space:nowrap; z-index:2; display:flex; flex-direction:column; gap:3px; }
.tip.flip { transform:translateX(calc(-100% - 24px)); }
.tip .tt { color:var(--muted); font-size:12px; }
.tip div { display:flex; align-items:center; gap:6px; color:var(--ink2); }
.tip i { width:10px; height:3px; border-radius:2px; }
.tip b { margin-left:auto; padding-left:14px; color:var(--ink); font-variant-numeric:tabular-nums; }
.chart.hover .cross, .chart.hover .tip { opacity:1; }
.bars { display:flex; align-items:flex-end; gap:clamp(4px, 2%, 10px); height:190px; padding-top:8px; }
.bar { flex:1; min-width:0; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; height:100%; gap:6px; }
.bar i { width:100%; max-width:44px; border-radius:4px 4px 0 0; min-height:2px; }
.pair { display:flex; align-items:flex-end; justify-content:center; gap:3px; width:100%; max-width:44px; flex:1; }
.pair i { flex:1; border-radius:4px 4px 0 0; min-height:2px; }
.cmp { display:flex; flex-direction:column; border-top:1px solid var(--line); padding-top:8px; margin-top:auto; }
.cmp-r { display:grid; grid-template-columns:minmax(80px,1fr) 1fr 1fr; align-items:baseline; gap:4px 8px; font-size:14px; color:var(--ink2); padding:5px 0; }
.cmp-r b { font-family:var(--serif); font-size:22px; font-weight:500; color:var(--ink); font-variant-numeric:tabular-nums; }
.cmp-h { font-size:13px; color:var(--muted); padding-bottom:0; }
.cmp-h span { display:inline-flex; align-items:center; gap:6px; }
.cmp-h i { width:14px; height:3px; border-radius:2px; }
.cmp-d { grid-column:2 / -1; font-size:12px; color:var(--muted); margin-top:-4px; }
.cmp-rate { font-size:13px; color:var(--muted); padding-top:4px; }
.cmp-rate b { color:var(--ink); font-weight:600; font-variant-numeric:tabular-nums; }
.bv { font-size:clamp(11px, 3.2vw, 13px); font-weight:600; white-space:nowrap; font-variant-numeric:tabular-nums; }
.bl { font-size:12px; color:var(--muted); }
.banner { display:flex; align-items:center; gap:10px; background:var(--accent-soft); color:var(--ink); border-radius:14px; padding:12px 16px; font-size:14px; }
.banner ha-icon { color:var(--accent); flex:none; }
.ctl { display:flex; flex-direction:column; gap:8px; padding:10px 0; border-top:1px solid var(--line); }
.ctl.num { flex-direction:row; align-items:center; justify-content:space-between; gap:12px; }
.ctl.num > div:first-child { display:flex; flex-direction:column; gap:2px; }
.cl { font-size:15px; font-weight:500; }
.hint { font-size:12px; color:var(--muted); }
button { font:500 15px var(--sans); color:var(--ink); background:var(--btn); border:1px solid var(--line); border-radius:12px; cursor:pointer; -webkit-tap-highlight-color:transparent; }
button:active { transform:scale(0.97); }
button.armed { background:var(--accent); border-color:var(--accent); color:#fff; }
button.armed ha-icon { color:#fff; }
.seg { display:flex; flex-wrap:wrap; gap:6px; }
.seg button { height:40px; padding:0 16px; }
.seg button.cur { background:var(--ink); color:var(--panel); border-color:var(--ink); }
.stepper { display:flex; align-items:center; gap:6px; }
.stepper button { width:44px; height:44px; border-radius:50%; display:flex; align-items:center; justify-content:center; padding:0; }
.stepper button ha-icon { color:var(--ink2); }
.stepper button.set { width:auto; border-radius:22px; padding:0 16px; }
.inst { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:0 28px; }
.ctl.num { flex-wrap:wrap; }
.ctl.num > div:first-child { flex:1 1 110px; }
.ctl.num .stepper { margin-left:auto; }
@container (max-width:900px) { .inst { grid-template-columns:minmax(0,1fr); } }
.nv { min-width:78px; text-align:center; font-family:var(--serif); font-size:28px; font-weight:500; font-variant-numeric:tabular-nums; }
.nv small { font-family:var(--sans); font-size:13px; color:var(--muted); margin-left:2px; }
.nv.pending { color:var(--accent); }
.sched { display:flex; gap:8px; }
.sched input { flex:1; min-width:0; height:42px; border-radius:12px; border:1px solid var(--line); background:var(--bg); color:var(--ink); font:500 15px var(--sans); padding:0 12px; }
.sched button { padding:0 18px; height:44px; }
.wide-btn { height:52px; display:flex; align-items:center; justify-content:center; gap:8px; }
.wide-btn.cur { background:var(--accent-soft); border-color:var(--accent); color:var(--accent); }
.wide-btn ha-icon { color:inherit; }
.foot { font-size:13px; color:var(--muted); padding:0 4px; }
.kvs { display:flex; flex-direction:column; }
.kvs div { display:flex; justify-content:space-between; gap:12px; padding:7px 0; border-bottom:1px solid var(--line); font-size:14px; color:var(--ink2); }
.kvs div:last-child { border-bottom:0; }
.kvs b { color:var(--ink); font-weight:500; text-align:right; font-variant-numeric:tabular-nums; }
.note { margin:0; font-size:13px; color:var(--muted); line-height:1.45; }
.curve-state { font-size:16px; font-weight:500; }
.curve { display:grid; grid-template-columns:repeat(var(--n, 5),1fr); gap:8px; }
.curve div { background:var(--btn); border-radius:12px; padding:10px; display:flex; flex-direction:column; align-items:center; gap:2px; }
.curve span { font-size:12px; color:var(--muted); }
.curve b { font-family:var(--serif); font-size:24px; font-weight:500; }
.advice { margin:0; padding-left:18px; font-size:14px; color:var(--ink2); line-height:1.5; }
@container (max-width:520px) { .rooms { grid-template-columns:1fr; } .room { display:grid; grid-template-columns:1fr auto; gap:0 10px; align-items:center; } .rn { grid-column:1; } .rs { grid-column:1; } .rv { grid-column:2; grid-row:1 / span 2; font-size:38px; } .big { font-size:44px; } }
`;

if (!customElements.get("econet24-heat-pump-card")) {
  customElements.define("econet24-heat-pump-card", Econet24HeatPumpCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "econet24-heat-pump-card",
    name: "econet24 Heat Pump",
    description: "Heat pump dashboard for econet24 (Grant Aerona / Plum ecoMAX360i): overview, control and detail tabs.",
    preview: false,
  });
  console.info(`%c econet24-heat-pump-card %c ${CARD_VERSION} `, "background:#D97757;color:#fff;border-radius:3px 0 0 3px", "background:#1F1E1D;color:#fff;border-radius:0 3px 3px 0");
}
