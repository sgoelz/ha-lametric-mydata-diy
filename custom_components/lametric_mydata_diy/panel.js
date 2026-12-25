// Home Assistant custom panel. Keep the draft in this element until Save.
// In-memory only. Full reloads and sign-outs clear the draft.
const drafts = new Map();
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const option = (k, label, v) =>
  `<option value="${esc(k)}" ${k === v ? "selected" : ""}>${esc(label)}</option>`;
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const styles = /* CSS */ `
:host {
  display: block;
  height: 100dvh;
  overflow: auto;
  background: var(--primary-background-color, #f6f7f8);
  color: var(--primary-text-color, #20272a);
  font: 15px/1.45 var(--paper-font-body1_-_font-family, Roboto, sans-serif);
  --line: var(--divider-color, #ddd);
  --paper: var(--card-background-color, white);
  --ink: var(--primary-text-color, #20272a);
  --accent: var(--primary-color, var(--ha-color-fill-primary-loud-resting, var(--ink)));
  --on-accent: var(--text-primary-color, var(--ha-color-on-primary-loud, var(--paper)));
  --pale: color-mix(in srgb, var(--accent) 10%, var(--paper));
}
* {
  box-sizing: border-box;
}
main {
  max-width: 1120px;
  margin: auto;
  padding: 26px 4% 64px;
}
header,
.bar,
.actions,
.row,
.pair {
  display: flex;
  align-items: center;
  gap: 10px;
}
header {
  padding: 10px 4%;
  background: var(--paper);
  border-bottom: 1px solid var(--line);
  position: sticky;
  top: 0;
  z-index: 2;
  min-height: 64px;
}
h1,
h2,
p {
  margin: 0;
}
h1 {
  font-size: 21px;
  font-weight: 550;
  flex: 1;
}
h2 {
  font-size: 17px;
  font-weight: 550;
}
p,
small,
.muted {
  color: var(--secondary-text-color, #60686e);
  font-size: 14px;
}
small {
  display: block;
  font-weight: 400;
}
.bar {
  justify-content: space-between;
  margin-bottom: 22px;
  flex-wrap: wrap;
}
.pair > * {
  flex: 1;
  min-width: 0;
}
.actions {
  flex-wrap: wrap;
}
.address-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}
.gear {
  padding: 8px;
  flex: none;
}
button,
input,
select {
  font: inherit;
  color: inherit;
  min-height: 42px;
  border-radius: 9px;
  border: 1px solid var(--line);
  background: var(--paper);
  padding: 8px 11px;
  max-width: 100%;
}
button {
  cursor: pointer;
  color: var(--accent);
  font-weight: 550;
  border-color: transparent;
  background: transparent;
}
button:where(:enabled:hover, :focus-visible) {
  background: var(--pale);
}
button.primary {
  background: var(--accent);
  color: var(--on-accent);
  padding-inline: 20px;
}
button.primary:enabled:hover {
  background: color-mix(in srgb, var(--accent) 86%, var(--ink));
}
button:disabled {
  opacity: 0.48;
  cursor: default;
}
button.move:disabled {
  color: var(--disabled-text-color, var(--secondary-text-color, var(--ink)));
  opacity: 1;
}
button.outline {
  border-color: var(--line);
}
button.danger {
  color: var(--error-color, #b92d32);
}
.feed {
  font-size: 19px;
  font-weight: 550;
  max-width: 100%;
}
.layout {
  display: grid;
  grid-template-columns: minmax(275px, 2fr) minmax(0, 3fr);
  border-radius: 16px;
  border: 1px solid var(--line);
  background: var(--paper);
  overflow: hidden;
}
aside,
article {
  padding: 24px;
  min-width: 0;
}
aside {
  border-right: 1px solid var(--line);
}
.row {
  margin: 5px 0;
  padding: 4px 6px;
  border-radius: 10px;
  gap: 0;
}
.row.selected {
  background: var(--pale);
  box-shadow: inset 3px 0 var(--accent);
}
.name {
  flex: 1;
  color: inherit;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}
.move {
  padding: 5px;
  min-width: 34px;
  font-size: 19px;
}
.grip {
  cursor: grab;
  color: var(--secondary-text-color);
  font-size: 21px;
}
.add {
  margin: 14px 0;
  width: 100%;
}
.screen {
  background:
    radial-gradient(#253033 1px, transparent 1.4px) 0 0/6px 6px,
    #101619;
  box-shadow:
    inset 0 0 0 6px #202729,
    0 6px 14px #0001;
  border-radius: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 16px;
  min-height: 106px;
  color: #fff;
  padding: 19px;
  margin: 12px 0 20px;
  font:
    bold clamp(23px, 3.8vw, 42px)/1.2 ui-monospace,
    monospace;
  letter-spacing: 1px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.screen img, .tiles img {
  image-rendering: pixelated;
}
.screen img {
  width: 60px;
}
.screen span {
  font-size: 36px;
  color: #ffce5b;
}
.screen b {
  max-height: 120px;
  overflow: auto;
}
.screen em {
  font:
    16px Roboto,
    sans-serif;
}
label {
  display: block;
  font-size: 14px;
  font-weight: 500;
  margin: 12px 0;
}
label input:not([type="checkbox"]),
label select {
  display: block;
  width: 100%;
  margin-top: 5px;
  font-weight: 400;
  font-size: 16px;
}
input[type="checkbox"] {
  vertical-align: middle;
  min-height: 18px;
  width: 18px;
  accent-color: var(--accent);
}
summary {
  cursor: pointer;
  color: var(--accent);
  font-weight: 500;
  padding-block: 12px;
}
.split {
  border-top: 1px solid var(--line);
  padding-top: 14px;
  margin-top: 12px;
  justify-content: space-between;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(78px, 1fr));
  gap: 5px;
}
.tiles button {
  padding: 5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  border: 1px solid var(--line);
}
.tiles img,
.tile {
  display: block;
  margin: auto;
  width: 50px;
  height: 50px;
  border-radius: 7px;
}
.tiles [aria-pressed="true"] {
  border: 2px solid var(--accent);
  background: var(--pale);
}
.error {
  color: var(--error-color, #b92d32);
}
#status {
  position: sticky;
  top: 65px;
  background: var(--paper);
  z-index: 1;
  text-align: center;
  overflow-wrap: anywhere;
}
#status:not(:empty) {
  padding: 10px;
}
dialog {
  border: none;
  background: var(--paper);
  color: inherit;
  border-radius: 16px;
  width: min(510px, 94%);
  padding: 22px;
  overflow-wrap: anywhere;
}
dialog h2, dialog p {
  margin-bottom: 10px;
}
dialog::backdrop {
  background: #08191f77;
}
code {
  display: block;
  white-space: normal;
  overflow-wrap: anywhere;
  margin: 12px 0;
  background: var(--pale);
  padding: 10px;
}
a {
  color: var(--accent);
}
article {
  scroll-margin-top: 78px;
}
.jump {
  display: none;
}
.tiles button {
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.2;
}
.tile {
  margin-bottom: 4px;
}
@media (max-width: 780px) {
  .jump {
    display: block;
    order: 3;
  }
  main {
    padding: 12px;
  }
  .layout {
    grid-template-columns: 1fr;
  }
  aside,
  article {
    padding: 15px;
  }
  aside {
    border-right: 0;
    border-bottom: 1px solid var(--line);
  }
  .row {
    margin: 1px 0;
  }
  .name {
    padding: 5px 9px;
  }
  .move {
    min-width: 40px;
  }
  .bar {
    gap: 4px;
    margin-bottom: 12px;
  }
  header {
    padding: 8px;
    gap: 4px;
  }
  h1 {
    font-size: 18px;
  }
  button.primary {
    padding-inline: 12px;
  }
  .screen {
    min-height: 85px;
    font-size: 28px;
  }
  .add {
    margin: 8px 0;
  }
  .bar .sequence-actions {
    width: 100%;
    gap: 6px;
  }
  .address-actions, .sequence-actions > button {
    width: 100%;
  }
  .address-actions button:first-child {
    flex: 1;
    padding-inline: 4px;
  }
  .grip {
    display: none;
  }
  .feed {
    width: 100%;
  }
}
`;
class LaMetricDisplays extends HTMLElement {
  root = this.attachShadow({ mode: "open" });
  images = new Map();
  pending = new Map();
  index = 0;
  epoch = 0;
  t = (de, en) => (this.h.language?.startsWith("de") ? de : en);
  $ = (s) => this.root.querySelector(s);
  api = (name, args = {}) =>
    this.h.callWS({ type: "lametric_mydata_diy/" + name, ...args });
  get rows() {
    return this.draft.rows;
  }
  get row() {
    return this.rows[this.index];
  }
  get dirty() {
    return !!this.draft && !same(this.draft, this.original);
  }
  get previewKey() {
    return "lametric-preview:" + this.h.user.id;
  }
  motion = matchMedia("(prefers-reduced-motion: reduce)");
  get iconKey() {
    return this.previewKey + (this.motion.matches ? ":icons" : ":icons-motion");
  }
  onMotionChange = () => {
    this.images = new Map();
    this.pending = new Map();
    this.lastIcon = null;
    this.restoreIcons();
    if (this.draft) this.draw();
  };
  restoreIcons() {
    try {
      this.opted = localStorage.getItem(this.previewKey) === "on";
      const entries = JSON.parse(localStorage.getItem(this.iconKey) || "[]");
      for (const [id, src] of entries.slice(-64)) {
        if (Number.isInteger(id) && typeof src === "string" && /^data:image\/(?:png|gif);base64,[a-zA-Z0-9+/]+=*$/.test(src))
          this.images.set(id, src);
      }
    } catch {
      // Private browsing may disable storage.
    }
  }
  rememberIcon(id, src) {
    if (!src || this.lastIcon === id) return;
    this.lastIcon = id;
    try {
      const key = this.iconKey;
      const cache = new Map(JSON.parse(localStorage.getItem(key) || "[]"));
      cache.delete(id);
      cache.set(id, src);
      localStorage.setItem(key, JSON.stringify([...cache].slice(-64)));
    } catch {
      // The in-memory preview still works.
    }
  }
  set hass(h) {
    const old = this.h;
    this.h = h;
    if (!old || old.themes?.darkMode !== h.themes?.darkMode)
      this.style.colorScheme = h.themes?.darkMode ? "dark" : "light";
    if (!old) {
      this.restoreIcons();
      this.load();
      return;
    }
    if (
      this.draft &&
      this.rows.some((r) => old.states[r.entity_id] !== h.states[r.entity_id])
    )
      this.refresh();
  }
  connectedCallback() {
    this.motion.addEventListener("change", this.onMotionChange);
    this.timer = setInterval(() => {
      if (
        this.draft &&
        this.rows.some((r) => r.current_time || r.format === "time")
      )
        this.refresh();
    }, 15000);
    if (!this.bound) {
      this.bound = true;
      for (const type of [
        "click",
        "input",
        "dragstart",
        "dragover",
        "drop",
        "dragend",
      ]) {
        this.root.addEventListener(type, (e) => this["on" + type](e));
      }
    }
    this.onclick = (e) => this.action(e);
    this.oninput = (e) => this.input(e.target);
    this.ondragstart = (e) => {
      const el = e.target.closest("[data-row]");
      if (el) {
        this.drag = +el.dataset.row;
        e.dataTransfer.setData("text/plain", String(this.drag));
      }
    };
    this.ondragover = (e) => {
      if (e.target.closest("[data-row]")) e.preventDefault();
    };
    this.ondrop = (e) => {
      e.preventDefault();
      const el = e.target.closest("[data-row]");
      if (el && this.drag != null) this.move(this.drag, +el.dataset.row);
    };
    this.ondragend = () => (this.drag = null);
    window.addEventListener("beforeunload", this.warn);
  }
  warn = (e) => {
    if (this.dirty) {
      e.preventDefault();
      e.returnValue = "";
    }
  };
  disconnectedCallback() {
    this.motion.removeEventListener("change", this.onMotionChange);
    if (this.dirty && !this.busy)
      drafts.set(this.h.user.id, {
        original: this.original,
        draft: this.draft,
        index: this.index,
        undo: this.undo,
      });
    clearTimeout(this.debounce);
    clearInterval(this.timer);
    clearTimeout(this.delay);
    window.removeEventListener("beforeunload", this.warn);
  }
  async load(id) {
    try {
      this.data = await this.api("load");
      const saved = drafts.get(this.h.user.id);
      drafts.delete(this.h.user.id);
      if (saved && !id) {
        Object.assign(this, saved);
        this.draw();
        this.status(this.t("Entwurf wiederhergestellt", "Draft restored"));
        return true;
      }
      this.open(
        this.data.feeds.find((f) => f.entry_id === id) ||
          this.data.feeds[0] ||
          this.data.blank,
      );
      return true;
    } catch {
      if (id) return false;
      this.root.textContent = this.t(
        "Laden fehlgeschlagen. Bitte Seite neu laden.",
        "Unable to load. Reload this page.",
      );
    }
  }
  open(feed) {
    this.original = feed;
    this.draft = structuredClone(feed);
    this.index = 0;
    this.undo = new Map(this.rows.map((row) => [row, structuredClone(row)]));
    this.gallery = false;
    this.draw();
  }
  name(r) {
    return r.current_time || r.format === "time"
      ? this.t("Uhrzeit", "Clock")
      : this.h.states[r.entity_id]?.attributes.friendly_name ||
          r.entity_id ||
          this.t("Quelle wählen", "Select source");
  }
  status(msg = "", error = false) {
    const el = this.$("#status");
    el.textContent = msg;
    el.classList.toggle("error", error);
  }
  button(action, label, cls = "", attrs = "") {
    return `<button data-action="${action}" class="${cls}" ${attrs}>${label}</button>`;
  }
  sequenceActions() {
    const { t, button: b, draft: d } = this;
    const settings = t("Einstellungen der Anzeigefolge", "Sequence settings");
    const file = d.connection.delivery_mode === "file";
    const copy = file
      ? t("Adresse für LaMetric kopieren", "Copy address for LaMetric")
      : t("HTTP-Adresse kopieren", "Copy HTTP URL");
    const ready = d.url && same(d.connection, this.original.connection);
    const action = ready
      ? b("copy", copy)
      : b("connection", t("LaMetric einrichten", "Set up LaMetric"));
    const gear = ready
      ? b("connection", '<ha-icon icon="mdi:cog-outline" aria-hidden="true"></ha-icon>', "outline gear", `aria-label="${settings}" title="${settings}"`)
      : "";
    return `<div class="actions sequence-actions"><div class="address-actions">${action}${gear}</div>${b("new", t("＋ Weitere Anzeigefolge erstellen", "＋ Create another sequence"), "outline")}</div>`;
  }
  async copyAddress(el) {
    const { t, original: feed } = this;
    const dialog = this.$("dialog");
    const inDialog = dialog.open;
    let copied = false;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(feed.url);
        copied = true;
      } else {
        // HTTP on a LAN may only offer synchronous copying on a user click.
        const field = document.createElement("textarea");
        field.readOnly = true;
        field.value = feed.url;
        field.style.cssText = "position:fixed;opacity:0;pointer-events:none";
        el.after(field);
        try {
          field.focus({ preventScroll: true });
          field.select();
          copied = document.execCommand("copy");
        } finally {
          field.remove();
          el.focus({ preventScroll: true });
        }
      }
    } catch {
      // The browser can still allow a manual copy of selected text.
    }
    if (!el.isConnected || this.original !== feed || dialog.open !== inDialog) return;
    if (!copied) {
      if (!inDialog) this.dialog(`<h2>${t("Adresse manuell kopieren", "Copy address manually")}</h2>${this.savedAddress()}`);
      const code = this.$("dialog code");
      window.getSelection()?.selectAllChildren(code);
      this.$('dialog [data-action="copy"]').textContent = t("Bitte manuell kopieren", "Copy manually");
      return;
    }
    if (inDialog) el.textContent = t("Kopiert", "Copied");
    else this.status(feed.connection.delivery_mode === "file"
      ? t("Adresse kopiert. In der LaMetric-App unter My Data DIY in das Feld „Poll URL“ einfügen.", "Address copied. Paste it into the Poll URL field in My Data DIY in the LaMetric app.")
      : t("HTTP-Adresse kopiert. Für den Abruf ist eine Anmeldung erforderlich.", "HTTP URL copied. Authentication is required."));
  }
  draw() {
    const { t, draft: d } = this,
      b = this.button;
    this.root.innerHTML = `<style>${styles}</style><header>${b("menu", "☰", "", 'aria-label="Menu"')}<h1>${t("Meine Anzeigen", "My displays")}</h1>${b("save", t("Speichern", "Save"), "primary")}</header><div id="status" role="status"></div><main><div class="bar"><select class="feed" aria-label="${t("Anzeigefolge", "Sequence")}">${[...this.data.feeds, ...(!d.entry_id ? [d] : [])].map((f) => option(f.entry_id, f.connection.title, d.entry_id)).join("")}</select>${this.sequenceActions()}</div>
 <div class="layout"><aside><div class="bar">${this.row ? b("jump", t("Zur Vorschau", "Preview"), "jump") : ""}<h2>${t("Reihenfolge", "Order")}</h2><small>${this.rows.length} / 8</small></div>
 ${this.rows.map((r, i) => `<div class="row ${i === this.index ? "selected" : ""}" draggable="true" data-row="${i}"><span class="grip">⠿</span>${b("select", esc(this.name(r)) + `<small id="r${i}"></small>`, "name", `aria-pressed="${i === this.index}"`)}${["up", "down"].map((a, j) => b(a, j ? "↓" : "↑", "move", `aria-label="${esc(this.name(r))} ${j ? t("nach unten", "down") : t("nach oben", "up")}" ${i === (j ? this.rows.length - 1 : 0) ? "disabled" : ""}`)).join("")}</div>`).join("")}
 ${b("add", t("＋ Anzeige hinzufügen", "＋ Add display"), "outline add", this.rows.length >= 8 ? "disabled" : "")}
 <p>${t("Jede Anzeige zeigt einen Wert oder die Uhrzeit. Alle laufen nacheinander unter derselben Adresse.", "Each display shows a value or the time. They share one URL and play in order.")}</p>
 <div class="actions split"><small id="dirty"></small>${b("discard", t("Verwerfen", "Discard"))}</div></aside>
 <article tabindex="-1">${this.row ? this.editor() : `<h2>${t("Was soll deine LaMetric zeigen?", "What should your LaMetric show?")}</h2><p>${t("Füge die erste Anzeige hinzu. Beim Speichern erhältst du eine eigene Adresse für diese Folge.", "Add the first display. Saving gives this sequence its own URL.")}</p>`}</article></div></main><dialog></dialog>`;
    this.refresh();
    if (this.gallery && this.row) this.search();
  }
  field(key, label, val, attrs = "") {
    return `<label>${label}<input data-field="${key}" value="${esc(val)}" ${attrs}></label>`;
  }
  select(key, label, values, v) {
    return `<label>${label}<select data-field="${key}">${Object.entries(values)
      .map(([k, l]) => option(k, l, v))
      .join("")}</select></label>`;
  }
  editor() {
    const { row: r, t, button: b } = this,
      clock = r.current_time || r.format === "time";
    const formats = {
      raw: t("Originalwert", "Raw value"),
      power: t("Leistung", "Power"),
      energy: t("Energie", "Energy"),
      percent: "%",
      temperature: t("Temperatur", "Temperature"),
      voltage: t("Spannung", "Voltage"),
      current: t("Stromstärke", "Current"),
    };
    for (let n = 0; n < 4; n++)
      formats["number_" + n] = t(
        n === 1 ? "1 Nachkommastelle" : n + " Nachkommastellen",
        n + " decimals",
      );
    return `<div class="actions" style="justify-content:space-between"><h2>${t("Vorschau", "Preview")}</h2><small>${this.index + 1} / ${this.rows.length}</small></div><div class="screen" aria-live="polite"></div><small id="visibility-status" role="status"></small><small id="image-status" role="status"></small>
 <div class="actions">${b("source", esc(this.name(r)) + " ▾", "outline")}<small>${!clock ? esc(r.entity_id) : ""}</small></div>
 <div class="pair">${this.field("duration", t("Dauer in Sekunden", "Duration in seconds"), r.duration / 1000, 'type="number" step=".5" min="1" max="10" required')}${clock ? "" : this.select("format", t("Zahlenformat", "Format"), formats, r.format)}</div>
 <div class="actions split"><h2>${t("Symbol", "Icon")}</h2>${b("gallery", this.gallery ? t("Schließen", "Close") : t("Symbole durchsuchen", "Browse icons"), "outline")}</div>
 ${this.gallery ? `<label>${t("Symbol suchen", "Search icons")}<input id="query" placeholder="${t("Sonne, Batterie, Haus …", "Sun, battery, home …")}" value="${esc(this.query)}"></label><div class="tiles"></div><div id="more"></div>` : ""}
 <label><input id="auto-icons" type="checkbox" ${this.opted ? "checked" : ""}> ${t("Originalsymbole automatisch von LaMetric laden", "Automatically load original icons from LaMetric")}</label>
 <small>${t("Dieser Browser merkt sich die Auswahl und die Vorschaubilder. Suchbegriffe und Messwerte bleiben lokal.", "This browser remembers your choice and preview images. Searches and readings stay local.")}</small>
 <div class="pair">${this.field("icon", t("Symbol-ID", "Icon ID"), r.icon, 'type="number" min="0" max="999999" required')}${b("none", clock ? t("Standarduhr", "Default clock") : t("Ohne Symbol", "No icon"))}</div>
 <details><summary>${t("Text und Sichtbarkeit", "Text and visibility")}</summary><div class="pair">${this.field("prefix", t("Text davor", "Prefix"), r.prefix)}${this.field("suffix", t("Text danach", "Suffix"), r.suffix)}</div>
 ${clock ? "" : this.select("hide_when", t("Ausblenden", "Hide"), { never: t("Nie", "Never"), zero: t("Bei Null", "When zero"), empty: t("Ohne Wert", "When empty"), zero_or_empty: t("Bei Null oder ohne Wert", "When zero or empty") }, r.hide_when)}
 <label><input data-field="enabled" type="checkbox" ${r.enabled ? "checked" : ""}>${t("Anzeige aktiv", "Enabled")}</label></details>
 <div class="actions split">${b("reset", t("Anzeige zurücksetzen", "Reset display"))}${b("remove", t("Entfernen", "Remove"), "danger")}</div>`;
  }
  hiddenReason(row) {
    const { t } = this;
    if (!row.enabled)
      return t("Auf der Uhr ausgeblendet · Anzeige deaktiviert", "Hidden on the clock · Display disabled");
    if (!row.entity_id)
      return t("Auf der Uhr ausgeblendet · Keine Quelle", "Hidden on the clock · No source");
    const state = this.h.states[row.entity_id]?.state?.trim().toLowerCase();
    const empty = !state || ["unknown", "unavailable", "none", "null"].includes(state);
    if (row.hide_when === "zero" || (row.hide_when === "zero_or_empty" && !empty))
      return t("Auf der Uhr ausgeblendet · Wert ist 0", "Hidden on the clock · Value is zero");
    return t("Auf der Uhr ausgeblendet · Kein Messwert", "Hidden on the clock · No reading");
  }
  refresh() {
    const { t } = this;
    this.$("#dirty").textContent = this.dirty
      ? t("Ungespeichert", "Unsaved")
      : "";
    this.$("[data-action=discard]").disabled = !this.dirty;
    this.$("[data-action=save]").disabled =
      !this.dirty || !this.rows.length || this.busy;
    const version = ++this.epoch;
    clearTimeout(this.delay);
    this.delay = setTimeout(async () => {
      try {
        const { frames } = await this.api("preview", { rows: this.rows });
        if (version !== this.epoch) return;
        if (
          this.$("#status").textContent ===
          t("Vorschau nicht verfügbar", "Preview unavailable")
        )
          this.status();
        // Render a temporary copy only for the editor. Keep the actual feed and list filtered.
        let sample;
        if (this.row && !frames[this.index]) {
          const row = { ...this.row, enabled: true, hide_when: "never" };
          const result = await this.api("preview", { rows: [row] });
          if (version !== this.epoch) return;
          sample = result.frames[0] ?? { text: "--", icon: row.icon };
        }
        frames.forEach((visible, i) => {
          this.$("#r" + i).textContent = visible
            ? visible.text + " · " + visible.duration / 1000 + " s"
            : t("Ausgeblendet", "Hidden");
          if (i !== this.index) return;
          const f = visible ?? sample;
          this.$("#visibility-status").textContent = visible ? "" : this.hiddenReason(this.row);
          const id = f.icon,
            src = this.images.get(id);
          const load = this.opted || this.gallery;
          const missing = id && !src;
          const failed = missing && this.images.has(id);
          const hint = this.$("#image-status");
          hint.innerHTML = failed
            ? t("Symbol nicht verfügbar.", "Icon unavailable.") + this.button("retry", t("Erneut laden", "Retry"))
            : missing && !load
              ? this.button("retry", t("Originalsymbol von LaMetric laden", "Load original icon from LaMetric"))
              : "";
          const icon = src
            ? `<img alt="LaMetric ${id}" src="${esc(src)}">`
            : missing && load && !failed ? "<em>…</em>" : "";
          const screen = this.$(".screen");
          // Preserve playback position while the sensor value updates.
          if (src && screen.querySelector("img")?.getAttribute("src") === src) {
            screen.querySelector("b").textContent = f.text;
          } else {
            screen.innerHTML = icon + "<b>" + esc(f.text) + "</b>";
          }
          if (src) this.rememberIcon(id, src);
          if (load && missing && !failed)
            this.image(id).then(() => {
              if (version === this.epoch) this.refresh();
            });
        });
      } catch {
        if (version === this.epoch)
          this.status(
            t("Vorschau nicht verfügbar", "Preview unavailable"),
            true,
          );
      }
    }, 100);
  }
  async image(id) {
    const { images, pending } = this;
    if (images.has(id)) return images.get(id);
    if (!pending.has(id))
      pending.set(id, this.api("gallery", { icon: id, animated: !this.motion.matches }).catch(() => ""));
    const src = await pending.get(id);
    images.set(id, src);
    pending.delete(id);
    return src;
  }
  search() {
    const { t } = this,
      area = this.$(".tiles");
    if (!area) return;
    const q = (this.query || "").trim().toLowerCase();
    const aliases = {
      sonne: "sun",
      batterie: "battery",
      akku: "battery",
      haus: "home",
      uhr: "clock",
      strom: "power",
      wetter: "weather",
      regen: "rain",
      auto: "car",
      herz: "heart",
      licht: "light",
      wasser: "water",
      heizung: "heat",
      temperatur: "temp",
      wolke: "cloud",
      blitz: "lightning",
      fahrrad: "bike",
    };
    if (!this.catalog) {
      area.textContent = t("Lädt …", "Loading …");
      return;
    }
    const list = this.catalog.filter(
      ([id, title]) =>
        String(id) === q || title.toLowerCase().includes(aliases[q] || q),
    );
    if (/^\d{1,6}$/.test(q) && +q && !list.some(([id]) => id === +q))
      list.unshift([+q, "#" + q]);
    if (!q && this.row.icon)
      list.unshift([this.row.icon, t("Aktuell", "Current")]);
    area.innerHTML = list
      .slice(this.page, this.page + 10)
      .map(([id, title]) =>
        this.button(
          "pick",
          `<span class="tile">#${id}</span>${esc(title)}`,
          "",
          `data-id="${id}" aria-label="${esc(title)} #${id}" title="${esc(title)} #${id}" aria-pressed="${id === this.row.icon}"`,
        ),
      )
      .join("");
    this.$("#more").innerHTML = !list.length
      ? this.catalog.length
        ? t(
            "Keine Treffer. Versuche ein englisches Wort oder eine ID.",
            "No matches. Try an English term or ID.",
          )
        : t(
            "Galerie offline. ID manuell eingeben.",
            "Gallery offline. Enter ID manually.",
          )
      : (this.page ? this.button("prev", t("← Zurück", "← Previous")) : "") +
        (this.page + 10 < list.length
          ? this.button("next", t("Weitere →", "More →"))
          : "");
    for (const el of area.children)
      this.image(+el.dataset.id).then((src) => {
        if (src && el.isConnected)
          el.firstChild.innerHTML = '<img alt="" src="' + esc(src) + '">';
      });
  }
  input(el) {
    const k = el.dataset.field;
    if (el.id === "auto-icons") {
      this.opted = el.checked;
      try {
        localStorage.setItem(this.previewKey, this.opted ? "on" : "off");
      } catch {
        // Keep this choice for the current page.
      }
      if (this.opted) for (const [id, src] of this.images) if (!src) this.images.delete(id);
      this.refresh();
    } else if (el.matches(".feed")) {
      const chosen = this.data.feeds.find((f) => f.entry_id === el.value);
      if (chosen && this.leave()) this.open(chosen);
      else el.value = this.draft.entry_id;
    } else if (el.id === "query") {
      this.query = el.value;
      this.$(".tiles").replaceChildren();
      this.$("#more").replaceChildren();
      this.page = 0;
      clearTimeout(this.debounce);
      this.debounce = setTimeout(() => this.search(), 180);
    } else if (el.id === "entity") this.sources();
    else if (k && !el.closest("dialog")) {
      if (!el.checkValidity()) return;
      this.row[k] =
        el.type === "checkbox"
          ? el.checked
          : el.type === "number"
            ? Number(el.value) * (k === "duration" ? 1000 : 1)
            : el.value;
      this.refresh();
    } else if (k === "delivery_mode") this.target(el.value);
  }
  leave() {
    return (
      !this.dirty ||
      confirm(
        this.t(
          "Ungespeicherte Änderungen verwerfen?",
          "Discard unsaved changes?",
        ),
      )
    );
  }
  move(from, to) {
    if (to < 0 || to >= this.rows.length || from === to) return;
    this.rows.splice(to, 0, this.rows.splice(from, 1)[0]);
    this.index = to;
    this.draw();
    this.$(".selected .name").focus();
    this.status(
      this.name(this.row) + " · " + (to + 1) + " / " + this.rows.length,
    );
  }
  dialog(body) {
    const dialog = this.$("dialog");
    dialog.innerHTML =
      body + this.button("close", this.t("Schließen", "Close"));
    dialog.querySelector("h2").id = "dialog-title";
    dialog.setAttribute("aria-labelledby", "dialog-title");
    if (!dialog.open) dialog.showModal();
  }
  sources() {
    const query = this.$("#entity").value.toLowerCase();
    this.$("#sources").innerHTML = Object.entries(this.h.states)
      .filter(([id, s]) =>
        (id + " " + (s.attributes.friendly_name || ""))
          .toLowerCase()
          .includes(query),
      )
      .slice(0, 40)
      .map(([id, s]) =>
        this.button(
          "choose",
          esc(s.attributes.friendly_name || id) +
            "<small>" +
            esc(id) +
            "</small>",
          "",
          `data-id="${esc(id)}" style="display:block;text-align:left"`,
        ),
      )
      .join("");
  }
  savedAddress() {
    const { t, original: feed } = this;
    if (!feed.url) return "";
    const file = feed.connection.delivery_mode === "file";
    const instructions = file
      ? t(
          "Öffne in der LaMetric-App <strong>My Data DIY</strong>. Kopiere die vollständige Adresse unten und füge sie in das Feld <strong>Poll URL</strong> ein.",
          "Open <strong>My Data DIY</strong> in the LaMetric app. Copy the full address below and paste it into the <strong>Poll URL</strong> field.",
        )
      : t(
          "Diese gespeicherte HTTP-Adresse erfordert eine Anmeldung bei Home Assistant. Für die <strong>Poll URL</strong> in My Data DIY wähle unter „Einstellungen der Anzeigefolge“ → „Abruf einrichten“ die Datei und speichere die Änderung.",
          "This saved HTTP address requires Home Assistant authentication. For the My Data DIY <strong>Poll URL</strong>, choose File under Sequence settings → Configure delivery and save the change.",
        );
    const copy = file
      ? t("Poll URL kopieren", "Copy Poll URL")
      : t("HTTP-Adresse kopieren", "Copy HTTP URL");
    return `<p>${instructions}</p><code>${esc(feed.url)}</code>${this.button("copy", copy)}`;
  }
  target(mode) {
    this.$("#access-note").textContent = mode === "file"
      ? this.t("Wer diese Adresse erreicht, kann die Werte ohne Anmeldung lesen.", "Anyone who can reach this URL can read the values without signing in.")
      : this.t("Für HTTP ist eine Anmeldung bei Home Assistant erforderlich.", "HTTP requires Home Assistant authentication.");
    for (const k of ["output_path", "http_slug"])
      this.$("[data-field=" + k + "]").parentNode.hidden =
        (mode === "file") !== (k === "output_path");
  }
  connection(save = false, fresh = false) {
    const { t, button: b } = this,
      d = this.draft,
      c = d.connection;
    this
      .dialog(`<h2>${fresh ? t("Neue Anzeigefolge", "New sequence") : t("Einstellungen der Anzeigefolge", "Sequence settings")}</h2>
${
  fresh
    ? `<p>${t("Eine Folge hat eine eigene Adresse. Für einen weiteren Wert auf derselben Uhr wähle „Anzeige hinzufügen“.", "A sequence has a separate URL. Use Add display for another value on the same clock.")}</p>`
    : d.url && same(c, this.original.connection)
      ? this.savedAddress()
      : `<p>${t("Nach dem Speichern siehst du die Adresse für diese Folge.", "The URL for this sequence appears after saving.")}</p>`
}
${this.field("title", t("Name der Folge", "Sequence name"), fresh ? "" : c.title, "required")}
${
  fresh
    ? ""
    : `<details ${save ? "open" : ""}><summary>${t("Abruf einrichten", "Configure delivery")}</summary>
${this.field("address", t("Lokale Home-Assistant-Adresse", "Local Home Assistant address"), c.address, "required")}
${this.select("delivery_mode", t("Abrufart", "Delivery"), { file: t("Datei (empfohlen)", "File (recommended)"), http: "HTTP (Beta)" }, c.delivery_mode)}
${this.field("output_path", t("Dateipfad", "File path"), c.output_path)}${this.field("http_slug", t("Name im Link", "URL slug"), c.http_slug)}</details>
<p id="access-note"></p><p>${t("Alte Dateien bleiben bei einem Wechsel bestehen.", "Old files remain after switching.")}</p>`
}
${b(fresh ? "start" : save ? "publish" : "apply", fresh ? t("Folge beginnen", "Start sequence") : save ? t("Speichern und bereitstellen", "Save and publish") : t("In Entwurf übernehmen", "Apply to draft"), "primary")}`);
    if (!fresh) this.target(c.delivery_mode);
  }
  async save() {
    const { t, draft: d } = this;
    this.busy = true;
    this.root.querySelector("main").inert = true;
    this.refresh();
    try {
      const args = {
        entry_id: d.entry_id,
        rows: this.rows,
        revision: d.revision,
      };
      if (!d.entry_id || !same(d.connection, this.original.connection))
        args.connection = d.connection;
      const res = await this.api("save", args);
      if (res.error) {
        if (res.suggestion) {
          d.connection.output_path = res.suggestion;
          this.draw();
          this.root.querySelector("main").inert = true;
        }
        const errors = {
          choose_source: t("Bitte eine Quelle auswählen.", "Choose a source."),
          output_path_not_unique: t(
            "Dateipfad bereits vergeben.",
            "Path is already in use.",
          ),
          http_slug_not_unique: t(
            "Name im Link bereits vergeben.",
            "URL slug is already in use.",
          ),
          stale_edit: t(
            "Anderswo geändert. Dein Entwurf bleibt hier. Lade die Seite für den neuen Stand neu.",
            "Changed elsewhere. Your draft is intact. Reload for the latest version.",
          ),
          file_exists: t(
            "Datei existiert bereits. Anderen Pfad wählen.",
            "File already exists. Choose another path.",
          ),
          address_invalid: t(
            "Lokale Adresse in den Einstellungen prüfen.",
            "Check local address in Sequence settings.",
          ),
        };
        this.status(
          res.suggestion
            ? t(
                "Dateipfad belegt. Freier Pfad in den Einstellungen verfügbar. ",
                "Path in use. Available path in Sequence settings. ",
              ) + res.suggestion
            : errors[res.error] ||
                t(
                  "Speichern fehlgeschlagen. Prüfe Adresse und Pfad.",
                  "Unable to save. Check the address and path.",
                ),
          true,
        );
        return;
      }
      if (!(await this.load(res.entry_id))) {
        this.original = structuredClone(this.draft);
        this.status(
          t(
            "Gespeichert. Bitte Seite neu laden.",
            "Saved. Please reload this page.",
          ),
        );
        return;
      }
      this.status(t("Gespeichert", "Saved"));
      if (args.connection)
        this.dialog(
          `<h2>${t("Gespeicherte Adresse", "Saved URL")}</h2>${this.savedAddress()}`,
        );
    } catch {
      this.status(
        t(
          "Speichern fehlgeschlagen. Verbindung prüfen.",
          "Save failed. Check connection.",
        ),
        true,
      );
    } finally {
      this.busy = false;
      this.root.querySelector("main").inert = false;
      this.refresh();
    }
  }
  async action(event) {
    const el = event.target.closest("button");
    if (!el || this.busy) return;
    const { action: a, id } = el.dataset,
      { t, button: b, draft: d, row: r } = this,
      i = +el.closest("[data-row]")?.dataset.row,
      dlg = this.$("dialog");
    switch (a) {
      case "menu":
        this.dispatchEvent(
          new CustomEvent("hass-toggle-menu", {
            bubbles: true,
            composed: true,
          }),
        );
        return;
      case "close":
        dlg.close();
        return;
      case "copy":
        return this.copyAddress(el);
      case "discard":
        if (this.leave())
          this.open(
            this.original.entry_id
              ? this.original
              : this.data.feeds[0] || this.data.blank,
          );
        return;
      case "new":
        if (this.leave()) this.connection(false, true);
        return;
      case "connection":
        this.connection();
        return;
      case "save":
        for (const field of this.root.querySelectorAll("article input"))
          if (!field.reportValidity()) return;
        if (!d.entry_id || !same(d.connection, this.original.connection))
          this.connection(true);
        else await this.save();
        return;
      case "start":
      case "apply":
      case "publish": {
        const c = structuredClone(
          a === "start" ? this.data.blank.connection : d.connection,
        );
        for (const field of dlg.querySelectorAll("[data-field]")) {
          if (!field.checkValidity() && field.closest("details"))
            field.closest("details").open = true;
          if (!field.reportValidity()) return;
          c[field.dataset.field] = field.value.trim();
        }
        if (!c.title) return;
        dlg.close();
        if (a === "start") this.open(this.data.blank);
        this.draft.connection = c;
        if (a === "publish") {
          await this.save();
          return;
        }
        break;
      }
      case "add":
      case "source":
        this.adding = a === "add";
        this.dialog(
          `<h2>${t("Was möchtest du anzeigen?", "What should be displayed?")}</h2><label>${t("Wert suchen", "Find a value")}<input id="entity" autofocus></label>${b("choose", t("Uhrzeit", "Clock"), "outline", 'data-id=""')}<div id="sources" style="max-height:42vh;overflow:auto"></div>`,
        );
        this.sources();
        return;
      case "choose": {
        el.disabled = true;
        let suggestion = {};
        try {
          if (id)
            suggestion = (await this.api("preview", { rows: [], source: id }))
              .suggestion;
        } catch {
          el.disabled = false;
          el.textContent = t("Erneut versuchen", "Retry");
          return;
        }
        if (!el.isConnected || !dlg.open) return;
        const next = {
          enabled: true,
          hide_when: "never",
          duration: 3000,
          prefix: "",
          suffix: "",
          ...(this.adding ? {} : r),
          entity_id: id,
          format: id ? "raw" : "time",
          current_time: !id,
          icon: id ? 0 : 7645,
          ...suggestion,
        };
        if (this.adding) {
          this.index = this.rows.length;
          this.rows.push(next);
          this.undo.set(next, structuredClone(next));
        } else if (id && !r.current_time && r.format !== "time")
          r.entity_id = id;
        else Object.assign(r, next);
        dlg.close();
        break;
      }
      case "up":
      case "down":
        this.move(i, i + (a === "up" ? -1 : 1));
        return;
      case "select":
        this.index = i;
        break;
      case "reset":
        if (this.undo.get(r)) {
          Object.assign(r, this.undo.get(r));
          break;
        }
        return;
      case "remove":
        if (
          !confirm(
            t(
              "Diese Anzeige aus dem Entwurf entfernen?",
              "Remove this display from the draft?",
            ),
          )
        )
          return;
        this.rows.splice(this.index, 1);
        this.index = Math.max(0, this.index - 1);
        break;
      case "none":
      case "pick":
        r.icon = Number(id || 0);
        this.$("[data-field=icon]").value = r.icon;
        this.refresh();
        this.search();
        return;
      case "prev":
      case "next":
        this.page += a === "prev" ? -10 : 10;
        this.search();
        return;
      case "retry": {
        const icon = r.icon || 7645;
        this.images.delete(icon);
        el.disabled = true;
        await this.image(icon);
        if (this.row === r) this.refresh();
        return;
      }
      case "gallery":
        this.gallery = !this.gallery;
        this.query = "";
        this.page = 0;
        this.draw();
        if (this.gallery) {
          for (const [id, src] of this.images) if (!src) this.images.delete(id);

          this.$("#query").focus();
          if (!this.catalog?.length)
            this.catalog = await this.api("gallery").catch(() => []);
          this.search();
          this.refresh();
        }
        return;
    }
    this.draw();
    if (["select", "choose", "jump"].includes(a)) {
      this.$("article").focus({ preventScroll: true });
      this.$("article").scrollIntoView({ block: "start" });
    } else this.$('[data-action="' + a + '"]')?.focus({ preventScroll: true });
  }
}
customElements.define("lametric-displays", LaMetricDisplays);
