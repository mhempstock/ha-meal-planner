/* Meal Planner card: week planner, meal library and aisle-sorted shopping list.
 * type: custom:meal-planner-card
 * view: week | library | shop   (default week)
 * days: number of days in the week view (default 7)
 */
const VERSION = "0.7.3";
const DOMAIN = "meal_planner";
const TODO = "todo.meal_planner_shopping_list";
const WEEK = "sensor.meal_planner_this_week";
const LIBRARY = "sensor.meal_planner_meal_library";

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const isoDate = (d) => {
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return z.toISOString().slice(0, 10);
};

const dayLabel = (iso, i) => {
  if (i === 0) return "Tonight";
  if (i === 1) return "Tomorrow";
  return new Date(iso + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "short" });
};

const STYLE = `
  :host { display:block; }
  ha-card { overflow:hidden; }
  .head { display:flex; align-items:center; gap:8px; padding:12px 16px 4px; }
  .head h2 { flex:1; margin:0; font-size:1.2em; font-weight:500; }
  .muted { color: var(--secondary-text-color); }
  .small { font-size:.85em; }
  button.btn { border:none; border-radius:18px; padding:8px 14px; font:inherit; cursor:pointer;
    background: var(--primary-color); color: var(--text-primary-color, #fff); }
  button.btn.ghost { background: var(--secondary-background-color); color: var(--primary-text-color); }
  button.btn.warn { background: var(--error-color); }
  button.btn:disabled { opacity:.5; }
  input[type=text], input[type=search], input[type=date] { font:inherit; padding:10px 12px; border-radius:10px;
    border:1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); width:100%; box-sizing:border-box; }
  .pad { padding: 8px 16px 16px; }
  .row { display:flex; align-items:center; gap:12px; padding:8px 16px; cursor:pointer; border-top:1px solid var(--divider-color); }
  .row:hover { background: var(--secondary-background-color); }
  .thumb { width:72px; height:54px; border-radius:8px; object-fit:cover; flex:none; background: var(--secondary-background-color);
    display:flex; align-items:center; justify-content:center; }
  .row .txt { flex:1; min-width:0; }
  .row .day { font-weight:500; }
  .row .meal { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .row.today { border-left:4px solid var(--primary-color); }
  .grid { display:grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap:10px; }
  .tile { border-radius:12px; overflow:hidden; background: var(--secondary-background-color); cursor:pointer; }
  .tile img, .tile .noimg { width:100%; aspect-ratio: 4/3; object-fit:cover; display:block; }
  .tile .noimg { display:flex; align-items:center; justify-content:center; }
  .tile .name { padding:6px 8px 2px; font-weight:500; font-size:.92em; line-height:1.2; }
  .tile .meta { padding:0 8px 8px; font-size:.75em; color: var(--secondary-text-color); }
  .chips { display:flex; gap:6px; flex-wrap:wrap; margin:8px 0; }
  .chip { padding:4px 10px; border-radius:14px; background: var(--secondary-background-color); cursor:pointer; font-size:.85em; }
  .chip.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .aisle { padding:10px 16px 4px; font-size:.8em; font-weight:600; letter-spacing:.06em; text-transform:uppercase; color: var(--primary-color); }
  .item { display:flex; align-items:center; gap:14px; padding:10px 16px; min-height:44px; cursor:pointer; border-top:1px solid var(--divider-color); }
  .item .box { width:28px; height:28px; border-radius:8px; border:2px solid var(--primary-color); flex:none;
    display:flex; align-items:center; justify-content:center; }
  .item.done .box { background: var(--primary-color); }
  .item.done .box::after { content:"✓"; color: var(--text-primary-color,#fff); font-weight:700; }
  .item .what { flex:1; font-size:1.05em; }
  .item .for { font-size:.75em; color: var(--secondary-text-color); }
  .item.done .what { text-decoration: line-through; color: var(--secondary-text-color); }
  .add { display:flex; gap:8px; padding:8px 16px; }
  .overlay { position:fixed; inset:0; background: rgba(0,0,0,.5); z-index:999; display:flex; align-items:flex-end; justify-content:center; }
  @media (min-width: 700px) { .overlay { align-items:center; } }
  .sheet { background: var(--card-background-color); color: var(--primary-text-color); width:100%; max-width:720px; max-height:88vh;
    overflow:auto; border-radius:16px 16px 0 0; }
  @media (min-width: 700px) { .sheet { border-radius:16px; } }
  .sheet .top { position:sticky; top:0; background: var(--card-background-color); padding:12px 16px; display:flex; gap:8px; align-items:center; z-index:1; border-bottom:1px solid var(--divider-color); }
  .sheet .top h3 { flex:1; margin:0; font-weight:500; }
  .hero { width:100%; max-height:280px; object-fit:cover; display:block; }
  .ing { display:flex; justify-content:space-between; padding:4px 0; border-bottom:1px dashed var(--divider-color); }
  .actions { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin-top:12px; }
  .empty { padding:24px 16px; text-align:center; color: var(--secondary-text-color); }
  a { color: var(--primary-color); }
`;

class MealPlannerCard extends HTMLElement {
  setConfig(config) {
    this._config = { view: "week", days: 7, ...config };
    if (!["week", "library", "shop"].includes(this._config.view)) throw new Error("view must be week, library or shop");
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._state = { plan: [], items: [], filter: "", tag: null, modal: null, busy: false };
    this._stamp = "";
  }

  set hass(hass) {
    this._hass = hass;
    const watch = this._config.view === "shop" ? [TODO] : this._config.view === "week" ? [WEEK, LIBRARY] : [LIBRARY, WEEK];
    const stamp = watch.map((e) => hass.states[e]?.last_updated).join("|");
    if (stamp !== this._stamp) {
      this._stamp = stamp;
      this._load();
    }
  }

  getCardSize() { return this._config?.view === "library" ? 10 : 6; }
  getGridOptions() { return { columns: "full" }; }
  static getStubConfig() { return { view: "week" }; }

  // ---------- data ----------
  async _call(service, data = {}, response = false) {
    if (response) {
      const res = await this._hass.connection.sendMessagePromise({
        type: "call_service", domain: DOMAIN, service, service_data: data, return_response: true,
      });
      return res.response;
    }
    return this._hass.callService(DOMAIN, service, data);
  }

  get _library() { return this._hass.states[LIBRARY]?.attributes?.meals || []; }

  async _load() {
    try {
      if (this._config.view !== "shop") {
        const days = this._config.view === "week" ? this._config.days : 30;
        const r = await this._call("get_plan", { start: isoDate(new Date()), days }, true);
        this._state.plan = r.plan || [];
      } else if (this._config.view === "shop") {
        const r = await this._hass.callWS({ type: "todo/item/list", entity_id: TODO });
        this._state.items = r.items || [];
      }
    } catch (e) {
      this._error = e.message || String(e);
    }
    this._render();
  }

  // ---------- render ----------
  _render() {
    if (!this.shadowRoot || !this._hass) return;
    const v = this._config.view;
    const body = v === "week" ? this._weekHtml() : v === "library" ? this._libraryHtml() : this._shopHtml();
    const focus = this.shadowRoot.activeElement;
    const focusId = focus?.id;
    const caret = focus?.selectionStart;
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${body}</ha-card>${this._modalHtml()}`;
    if (focusId) {
      const el = this.shadowRoot.getElementById(focusId);
      if (el) { el.focus(); if (caret != null && el.setSelectionRange) el.setSelectionRange(caret, caret); }
    }
    this._bind();
  }

  _img(url, cls = "thumb") {
    return url ? `<img class="${cls}" src="${esc(url)}" loading="lazy" alt="">`
      : `<div class="${cls}"><ha-icon icon="mdi:silverware-fork-knife"></ha-icon></div>`;
  }

  _weekHtml() {
    const today = new Date();
    const planned = Object.fromEntries(this._state.plan.map((p) => [p.date, p]));
    const rows = [];
    for (let i = 0; i < this._config.days; i++) {
      const d = new Date(today); d.setDate(today.getDate() + i);
      const iso = isoDate(d);
      const p = planned[iso];
      rows.push(`<div class="row ${i === 0 ? "today" : ""}" data-act="pick" data-date="${iso}">
        ${this._img(p?.image)}
        <div class="txt"><div class="day">${esc(dayLabel(iso, i))}</div>
        <div class="meal ${p ? "" : "muted"}">${p ? esc(p.title) : "Tap to plan"}</div></div>
        <ha-icon icon="mdi:chevron-right" class="muted"></ha-icon></div>`);
    }
    const count = this._state.plan.filter((p) => p.date in planned).length;
    return `<div class="head"><h2>Meal plan</h2><span class="muted small">${count}/${this._config.days} planned</span></div>
      ${rows.join("")}
      <div class="pad actions"><button class="btn" data-act="build" ${count ? "" : "disabled"}>
        <ha-icon icon="mdi:cart-arrow-down"></ha-icon> Build Tesco list for these days</button></div>`;
  }

  _filtered() {
    const q = this._state.filter.toLowerCase();
    return this._library.filter((m) =>
      (!q || m.name.toLowerCase().includes(q) || (m.tags || []).some((t) => t.toLowerCase().includes(q))) &&
      (!this._state.tag || (m.tags || []).includes(this._state.tag)));
  }

  _tilesHtml(meals, act) {
    if (!meals.length) return `<div class="empty">No meals match</div>`;
    return `<div class="grid">${meals.map((m) => `
      <div class="tile" data-act="${act}" data-meal="${esc(m.name)}">
        ${m.image ? `<img src="${esc(m.image)}" loading="lazy" alt="">` : `<div class="noimg"><ha-icon icon="mdi:image-off-outline"></ha-icon></div>`}
        <div class="name">${esc(m.name)}</div>
        <div class="meta">${m.last_planned ? "Last " + esc(new Date(m.last_planned + "T12:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" })) : "Not had yet"}</div>
      </div>`).join("")}</div>`;
  }

  _searchHtml(id) {
    const tags = [...new Set(this._library.flatMap((m) => m.tags || []))].sort((a, b) => a.localeCompare(b));
    return `<input id="${id}" type="search" placeholder="Search meals, tags…" value="${esc(this._state.filter)}">
      <div class="chips">${tags.map((t) => `<span class="chip ${this._state.tag === t ? "on" : ""}" data-act="tag" data-tag="${esc(t)}">${esc(t)}</span>`).join("")}</div>`;
  }

  _libraryHtml() {
    return `<div class="head"><h2>Meal library</h2><span class="muted small">${this._library.length} meals</span></div>
      <div class="pad">${this._searchHtml("q")}${this._tilesHtml(this._filtered(), "open")}</div>`;
  }

  _shopHtml() {
    const open = this._state.items.filter((i) => i.status !== "completed");
    const done = this._state.items.filter((i) => i.status === "completed");
    const groups = [];
    for (const it of open) {
      const [aisle, ...rest] = (it.description || "Other").split(" · ");
      if (!groups.length || groups[groups.length - 1].aisle !== aisle) groups.push({ aisle, items: [] });
      groups[groups.length - 1].items.push({ ...it, for: rest.join(" · ") });
    }
    const itemHtml = (it, isDone) => `<div class="item ${isDone ? "done" : ""}" data-act="tick" data-uid="${esc(it.uid)}" data-done="${isDone ? 1 : 0}">
      <div class="box"></div><div class="what">${esc(it.summary)}${it.for ? `<div class="for">${esc(it.for)}</div>` : ""}</div></div>`;
    const covers = this._hass.states[TODO]?.attributes?.covers;
    return `<div class="head"><h2>Tesco${covers ? ` <span class="muted small">${esc(covers)}</span>` : ""}</h2><span class="muted small">${open.length} to get</span></div>
      <div class="add"><input id="newitem" type="text" placeholder="Add something…"><button class="btn" data-act="additem">Add</button></div>
      ${groups.length ? groups.map((g) => `<div class="aisle">${esc(g.aisle)}</div>${g.items.map((i) => itemHtml(i, false)).join("")}`).join("")
        : `<div class="empty">Nothing on the list</div>`}
      ${done.length ? `<div class="aisle muted">In the trolley (${done.length})</div>${done.map((i) => itemHtml(i, true)).join("")}
        <div class="pad actions"><button class="btn ghost" data-act="cleardone">Clear ticked</button></div>` : ""}`;
  }

  _modalHtml() {
    const m = this._state.modal;
    if (!m) return "";
    if (m.type === "pick") {
      return `<div class="overlay" data-act="close"><div class="sheet" data-stop="1">
        <div class="top"><h3>${esc(dayLabel(m.date, m.index))}</h3><button class="btn ghost" data-act="close">Close</button></div>
        <div class="pad">
          ${m.current ? `<div class="actions" style="margin:0 0 10px"><span class="muted">Planned: <b>${esc(m.current)}</b></span>
            <button class="btn warn" data-act="clearday">Clear day</button></div>` : ""}
          <div class="add" style="padding:0 0 10px"><input id="freetext" type="text" placeholder="Or type anything, e.g. Takeaway">
            <button class="btn" data-act="planfree">Set</button></div>
          ${this._searchHtml("pq")}
          ${this._tilesHtml(this._filtered(), "planthis")}
        </div></div></div>`;
    }
    if (m.type === "meal") {
      const meal = m.meal;
      if (!meal) return `<div class="overlay" data-act="close"><div class="sheet" data-stop="1"><div class="empty">Loading…</div></div></div>`;
      const byAisle = {};
      for (const i of meal.ingredients || []) (byAisle[i.aisle] ||= []).push(i);
      return `<div class="overlay" data-act="close"><div class="sheet" data-stop="1">
        <div class="top"><h3>${esc(meal.name)}</h3><button class="btn ghost" data-act="close">Close</button></div>
        ${meal.image ? `<img class="hero" src="${esc(meal.image)}" alt="">` : ""}
        <div class="pad">
          ${meal.tags?.length ? `<div class="chips">${meal.tags.map((t) => `<span class="chip">${esc(t)}</span>`).join("")}</div>` : ""}
          ${meal.notes ? `<p>${esc(meal.notes)}</p>` : ""}
          ${meal.url ? `<p><a href="${esc(meal.url)}" target="_blank" rel="noreferrer">Open recipe</a></p>` : ""}
          <div class="actions"><input id="plandate" type="date" value="${esc(m.date)}" style="max-width:190px">
            <button class="btn" data-act="planmeal">Plan it</button>
            <button class="btn ghost" data-act="addmeal"><ha-icon icon="mdi:cart-plus"></ha-icon> Add to Tesco list</button></div>
          ${m.msg ? `<p class="muted">${esc(m.msg)}</p>` : ""}
          <h4>Ingredients</h4>
          ${Object.entries(byAisle).map(([a, list]) => `<div class="aisle" style="padding-left:0">${esc(a)}</div>
            ${list.map((i) => `<div class="ing"><span>${esc(i.name)}</span><span class="muted">${esc(i.quantity || "")}</span></div>`).join("")}`).join("")}
          ${meal.last_planned ? `<p class="muted small">Last planned ${esc(meal.last_planned)}</p>` : ""}
        </div></div></div>`;
    }
    return "";
  }

  // ---------- events ----------
  _bind() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-act]").forEach((el) => el.addEventListener("click", (ev) => this._click(ev, el)));
    root.querySelectorAll("[data-stop]").forEach((el) => el.addEventListener("click", (ev) => ev.stopPropagation()));
    for (const id of ["q", "pq"]) {
      const inp = root.getElementById(id);
      if (inp) inp.addEventListener("input", () => { this._state.filter = inp.value; this._render(); });
    }
    const enter = (id, act) => {
      const inp = root.getElementById(id);
      if (inp) inp.addEventListener("keydown", (e) => { if (e.key === "Enter") this._click(e, { dataset: { act } }); });
    };
    enter("newitem", "additem");
    enter("freetext", "planfree");
  }

  _firstFreeDay() {
    const taken = new Set(this._state.plan.map((p) => p.date));
    const d = new Date();
    for (let i = 0; i < 30; i++) { const iso = isoDate(d); if (!taken.has(iso)) return iso; d.setDate(d.getDate() + 1); }
    return isoDate(new Date());
  }

  async _click(ev, el) {
    const act = el.dataset.act;
    if (act !== "close") ev.stopPropagation();
    const s = this._state;
    try {
      switch (act) {
        case "close":
          s.modal = null; s.filter = ""; s.tag = null; break;
        case "tag":
          s.tag = s.tag === el.dataset.tag ? null : el.dataset.tag; break;
        case "pick": {
          const date = el.dataset.date;
          const index = [...this.shadowRoot.querySelectorAll('[data-act="pick"]')].indexOf(el);
          const cur = s.plan.find((p) => p.date === date);
          s.modal = { type: "pick", date, index, current: cur?.title };
          s.filter = ""; s.tag = null; break;
        }
        case "planthis":
          await this._call("plan_meal", { date: s.modal.date, meal: el.dataset.meal });
          s.modal = null; s.filter = ""; break;
        case "planfree": {
          const v = this.shadowRoot.getElementById("freetext")?.value.trim();
          if (!v) return;
          await this._call("plan_meal", { date: s.modal.date, meal: v });
          s.modal = null; break;
        }
        case "clearday":
          await this._call("clear_plan", { start: s.modal.date });
          s.modal = null; break;
        case "build": {
          const r = await this._call("build_shopping_list", { start: isoDate(new Date()), days: this._config.days, replace: true }, true);
          this._toast(`Tesco list built: ${r.items} items` + (r.not_in_library?.length ? ` (no recipe for ${r.not_in_library.join(", ")})` : ""));
          break;
        }
        case "open": {
          const name = el.dataset.meal;
          s.modal = { type: "meal", name, date: this._firstFreeDay(), meal: null };
          this._render();
          const r = await this._call("get_meals", { query: name }, true);
          if (s.modal?.name === name) s.modal.meal = (r.meals || []).find((m) => m.name === name) || r.meals?.[0];
          break;
        }
        case "planmeal": {
          const date = this.shadowRoot.getElementById("plandate")?.value;
          if (!date) return;
          await this._call("plan_meal", { date, meal: s.modal.name });
          s.modal.msg = `Planned for ${new Date(date + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "short" })}`;
          break;
        }
        case "addmeal":
          await this._call("add_meal_to_list", { meal: s.modal.name });
          s.modal.msg = "Ingredients added to the Tesco list";
          break;
        case "tick":
          await this._hass.callService("todo", "update_item",
            { item: el.dataset.uid, status: el.dataset.done === "1" ? "needs_action" : "completed" }, { entity_id: TODO });
          return;
        case "additem": {
          const inp = this.shadowRoot.getElementById("newitem");
          const v = inp?.value.trim();
          if (!v) return;
          await this._hass.callService("todo", "add_item", { item: v }, { entity_id: TODO });
          inp.value = "";
          return;
        }
        case "cleardone":
          await this._call("clear_shopping_list", { completed_only: true });
          return;
      }
    } catch (e) {
      this._toast(e.message || String(e));
    }
    this._render();
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }
}

customElements.define("meal-planner-card", MealPlannerCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "meal-planner-card",
  name: "Meal Planner",
  description: "Plan the week, browse meals and tick off the shopping list by aisle.",
  preview: false,
});
console.info(`%c MEAL-PLANNER-CARD %c ${VERSION} `, "background:#ff7043;color:#fff", "");
