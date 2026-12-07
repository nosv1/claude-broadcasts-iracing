// Mo v0 overlay page: connects to the Python websocket and draws what it sends. Python decides everything (order,
// gaps, which popup and for how long); this page only draws, and only when something changed. If the socket drops
// or a message is malformed, the page hides itself rather than show stale or broken data (CLAUDE.md, rule 5).
"use strict";

/**
 * @typedef {{text: string, kind: string}} LapTime
 * @typedef {{kind: "car", pos: string, name: string, make: string | null, gap: string, delta: number, me: boolean,
 *   fight: boolean, pit: boolean, ir: boolean, mark: string | null, wet: boolean, swap: boolean,
 *   lap: LapTime | null}} CarRow
 * @typedef {{kind: "gap", text: string}} SkipRow
 * @typedef {{name: string, color: string, leader: string, gap: string}} ClassRow
 * @typedef {{header: string, label: string, rows: (CarRow | SkipRow)[], classes: ClassRow[], foot: string,
 *   ir: string | null, flag: string | null}} Tower
 * @typedef {{who: string, text: string}} Cell
 * @typedef {{me: string, rival: string, columns: string[], rows: {lap: string, cells: Cell[]}[]}} Sectors
 * @typedef {{id: number, kind: string, style: string, tag: string, title: string, detail: string, line: string,
 *   sectors: Sectors | null}} Popup
 * @typedef {{x: number, y: number, kind: string, color: string, flash: string | null}} Dot
 * @typedef {{path: [number, number][], cars: Dot[], me: string}} TrackMap
 * @typedef {{status: string, tower: Tower | null, popup: Popup | null, map: TrackMap | null}} State
 */

// One block instead of an IIFE: its declarations stay out of the global scope, and each function is held to the
// 60-line limit on its own.
{
  const PROTOCOL = 1;
  const DEFAULT_WS = "ws://127.0.0.1:8765";
  const RETRY_MS = 2000;
  const MAX_RETRIES = 100000; // about 55 hours of retrying every 2 s: longer than any stream
  const OFFLINE_AFTER_MS = 3000;
  const MAX_ROWS = 40;
  const MAX_CLASSES = 8;
  const MAX_TEXT = 200;
  const MAX_COLUMNS = 9;
  const MAX_LAPS = 4;
  const MAX_POINTS = 400;
  const MAX_DOTS = 64;
  const MAP_SIZE = 1000;
  const SVG = "http://www.w3.org/2000/svg";
  const DOTS = new Map([["pit", 18], ["car", 24], ["lead", 30], ["me", 40]]); // radius by kind
  // Logo files in assets/makes/ (Simple Icons, CC0); the same names as makes.py.
  const MAKES = new Set(["acura", "amg", "astonmartin", "audi", "bmw", "cadillac", "chevrolet", "ferrari", "ford",
    "honda", "hyundai", "kia", "lamborghini", "mazda", "mclaren", "nissan", "porsche", "renault", "subaru", "toyota",
    "volkswagen"]);
  const COLOR = /^#[0-9a-f]{6}$/;
  const MARKS = new Set(["black", "slow", "repair", "tow", "dq", "blue"]);
  const LAPS = new Set(["purple", "green", "yellow", "plain"]);
  const WHO = new Set(["me", "rival", "even"]);
  const FLASHES = new Set(["dq", "tow", "black", "slow", "repair", "yellow"]);
  const FLASH_MS = 1000; // one blink; matches the CSS
  const FLASH_RADIUS = 36;
  const FLAGS = new Set(["green", "yellow", "caution", "white", "checkered"]);

  const towerEl = document.getElementById("tower");
  const popEl = document.getElementById("pop");
  const mapEl = document.getElementById("map");
  if (!towerEl || !popEl || !mapEl) {
    throw new Error("overlay: #tower, #pop or #map is missing from the page");
  }
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /** Page state shared by the socket handlers and the renderers: what is on screen now. */
  const shown = {
    towerText: "null",
    mapText: "null",
    /** @type {number} */ popupId: -1,
    /** @type {Animation | null} */ popAnim: null,
    /** @type {number} */ offlineTimer: 0,
  };

  // ---------- Reading messages: every field is checked before it reaches the page. ----------

  /** @param {unknown} v @returns {v is Record<string, unknown>} */
  function isObject(v) {
    return typeof v === "object" && v !== null && !Array.isArray(v);
  }

  /** @param {Record<string, unknown>} o @param {string} key @returns {string | null} */
  function text(o, key) {
    const v = o[key];
    return typeof v === "string" && v.length <= MAX_TEXT ? v : null;
  }

  /** @param {unknown} raw @returns {CarRow | SkipRow | null} */
  function readRow(raw) {
    if (!isObject(raw)) { return null; }
    if (raw.kind === "gap") {
      const t = text(raw, "text");
      return t === null ? null : { kind: "gap", text: t };
    }
    const pos = text(raw, "pos");
    const name = text(raw, "name");
    const gap = text(raw, "gap");
    if (raw.kind !== "car" || pos === null || name === null || gap === null || typeof raw.delta !== "number") {
      return null;
    }
    return { kind: "car", pos, name, make: readMake(raw), gap, delta: raw.delta, me: raw.me === true,
      fight: raw.fight === true,
      pit: raw.pit === true, ir: raw.ir === true, mark: readMark(raw), wet: raw.wet === true,
      swap: raw.swap === true, lap: readLapTime(raw.lap) };
  }

  /** The track flag on the tower, or null; an unknown one is ignored.
   * @param {Record<string, unknown>} raw @returns {string | null} */
  function readFlag(raw) {
    const flag = text(raw, "flag");
    return flag !== null && FLAGS.has(flag) ? flag : null;
  }

  /** The maker's logo name, or null; only names with a file in assets/makes/ (makes.py), so nothing else is fetched.
   * @param {Record<string, unknown>} raw @returns {string | null} */
  function readMake(raw) {
    const make = text(raw, "make");
    return make !== null && MAKES.has(make) ? make : null;
  }

  /** A driver's mark (black, slow, repair, tow, dq), or null; anything else is ignored rather than drawn.
   * @param {Record<string, unknown>} raw @returns {string | null} */
  function readMark(raw) {
    const mark = text(raw, "mark");
    return mark !== null && MARKS.has(mark) ? mark : null;
  }

  /** A lap time just set, or null; a malformed one is ignored and the row still shows.
   * @param {unknown} raw @returns {LapTime | null} */
  function readLapTime(raw) {
    if (!isObject(raw)) { return null; }
    const t = text(raw, "text");
    const kind = text(raw, "kind");
    return t === null || kind === null || !LAPS.has(kind) ? null : { text: t, kind };
  }

  /** @param {unknown} raw @returns {ClassRow | null} */
  function readClass(raw) {
    if (!isObject(raw)) { return null; }
    const name = text(raw, "name");
    const color = text(raw, "color");
    const leader = text(raw, "leader");
    const gap = text(raw, "gap");
    if (name === null || color === null || !COLOR.test(color) || leader === null || gap === null) { return null; }
    return { name, color, leader, gap };
  }

  /** @param {unknown[]} raw @returns {(CarRow | SkipRow)[] | null} */
  function readRows(raw) {
    /** @type {(CarRow | SkipRow)[]} */
    const rows = [];
    for (const r of raw.slice(0, MAX_ROWS)) {
      const row = readRow(r);
      if (row === null) { return null; }
      rows.push(row);
    }
    return rows;
  }

  /** The footer's iRating estimate: a string, null for none, undefined when malformed.
   * @param {Record<string, unknown>} raw @returns {string | null | undefined} */
  function readIr(raw) {
    if (raw.ir === null) { return null; }
    return text(raw, "ir") ?? undefined;
  }

  /** @param {unknown} raw @returns {Tower | null} */
  function readTower(raw) {
    if (!isObject(raw) || !Array.isArray(raw.rows) || !Array.isArray(raw.classes)) { return null; }
    const header = text(raw, "header");
    const label = text(raw, "label");
    const foot = text(raw, "foot");
    const ir = readIr(raw);
    const rows = readRows(raw.rows);
    if (header === null || label === null || foot === null || ir === undefined || rows === null) { return null; }
    return { header, label, rows, classes: readClasses(raw.classes), foot, ir, flag: readFlag(raw) };
  }

  /** Other classes' leaders; a malformed one is left out rather than hiding the tower.
   * @param {unknown[]} raw @returns {ClassRow[]} */
  function readClasses(raw) {
    /** @type {ClassRow[]} */
    const classes = [];
    for (const c of raw.slice(0, MAX_CLASSES)) {
      const cls = readClass(c);
      if (cls !== null) { classes.push(cls); }
    }
    return classes;
  }

  /** @param {unknown} raw @returns {Cell | null} */
  function readCell(raw) {
    if (!isObject(raw)) { return null; }
    const who = text(raw, "who");
    const t = text(raw, "text");
    return who === null || t === null || !WHO.has(who) ? null : { who, text: t };
  }

  /** One lap of the sector table, or null when malformed.
   * @param {unknown} raw @param {number} count @returns {{lap: string, cells: Cell[]} | null} */
  function readLap(raw, count) {
    if (!isObject(raw) || !Array.isArray(raw.cells) || raw.cells.length !== count) { return null; }
    const lap = text(raw, "lap");
    const cells = raw.cells.map((c) => readCell(c)).filter((c) => c !== null);
    return lap === null || cells.length !== count ? null : { lap, cells };
  }

  /** The battle popup's sector table; a malformed one is left out and the popup still shows.
   * @param {unknown} raw @returns {Sectors | null} */
  function readSectors(raw) {
    if (!isObject(raw) || !Array.isArray(raw.columns) || !Array.isArray(raw.rows)) { return null; }
    const me = text(raw, "me");
    const rival = text(raw, "rival");
    const columns = raw.columns.filter((c) => typeof c === "string" && c.length <= MAX_TEXT);
    if (me === null || rival === null || columns.length !== raw.columns.length || columns.length > MAX_COLUMNS) {
      return null;
    }
    const rows = raw.rows.slice(0, MAX_LAPS).map((r) => readLap(r, columns.length)).filter((r) => r !== null);
    return rows.length === 0 ? null : { me, rival, columns, rows };
  }

  /** @param {unknown} raw @returns {Popup | null} */
  function readPopup(raw) {
    if (!isObject(raw) || typeof raw.id !== "number") { return null; }
    const fields = ["kind", "style", "tag", "title", "detail", "line"].map((k) => text(raw, k));
    const [kind, style, tag, title, detail, line] = fields;
    if (kind == null || style == null || tag == null || title == null || detail == null || line == null) {
      return null;
    }
    return { id: raw.id, kind, style, tag, title, detail, line, sectors: readSectors(raw.sectors) };
  }

  /** A number on the map (0 to 1000). @param {unknown} v @returns {v is number} */
  function onMap(v) {
    return typeof v === "number" && v >= 0 && v <= MAP_SIZE;
  }

  /** @param {unknown} raw @returns {Dot | null} */
  function readDot(raw) {
    if (!isObject(raw) || !onMap(raw.x) || !onMap(raw.y)) { return null; }
    const kind = text(raw, "kind");
    const color = text(raw, "color");
    if (kind === null || !DOTS.has(kind) || color === null || !COLOR.test(color)) { return null; }
    const flash = text(raw, "flash");
    return { x: raw.x, y: raw.y, kind, color, flash: flash !== null && FLASHES.has(flash) ? flash : null };
  }

  /** The track map; a malformed one is left out and the rest still shows.
   * @param {unknown} raw @returns {TrackMap | null} */
  function readMap(raw) {
    if (!isObject(raw) || !Array.isArray(raw.path) || !Array.isArray(raw.cars)) { return null; }
    const me = text(raw, "me");
    /** @type {[number, number][]} */
    const path = [];
    for (const p of raw.path.slice(0, MAX_POINTS)) {
      if (!Array.isArray(p) || !onMap(p[0]) || !onMap(p[1])) { return null; }
      path.push([p[0], p[1]]);
    }
    const cars = raw.cars.slice(0, MAX_DOTS).map((c) => readDot(c)).filter((c) => c !== null);
    return me === null || path.length < 3 ? null : { path, cars, me };
  }

  /** @param {string} message @returns {State | null} */
  function readState(message) {
    let raw;
    try {
      raw = JSON.parse(message);
    } catch (err) {
      console.warn("overlay: message is not JSON", err);
      return null;
    }
    if (!isObject(raw) || raw.v !== PROTOCOL || (raw.status !== "live" && raw.status !== "offline")) { return null; }
    return readParts(raw.status, raw);
  }

  /** @param {string} status @param {Record<string, unknown>} raw @returns {State | null} */
  function readParts(status, raw) {
    const tower = raw.tower === null ? null : readTower(raw.tower);
    const popup = raw.popup === null ? null : readPopup(raw.popup);
    if ((raw.tower !== null && tower === null) || (raw.popup !== null && popup === null)) { return null; }
    return { status, tower, popup, map: readMap(raw.map) };
  }

  // ---------- Drawing. ----------

  /** @param {string} tag @param {string | null} cls @param {string} [content] @returns {HTMLElement} */
  function el(tag, cls, content) {
    const e = document.createElement(tag);
    if (cls) { e.className = cls; }
    if (content !== undefined) { e.textContent = content; }
    return e;
  }

  /** ▲2 / ▼1 / nothing, and its class. @param {number} delta @returns {[string, string]} */
  function deltaParts(delta) {
    if (delta > 0) { return ["▲" + String(delta), "d up"]; }
    if (delta < 0) { return ["▼" + String(-delta), "d dn"]; }
    return ["", "d"];
  }

  /** The interval column's classes: a mark's chip, PIT, LEADER or a plain interval.
   * @param {CarRow} row @returns {string} */
  function gapClass(row) {
    if (row.mark !== null) { return "g mk mk-" + row.mark; }
    if (row.pit) { return "g pit"; }
    return row.gap === "Leader" ? "g lead" : "g";
  }

  /** The maker's logo, or an empty cell when there's none, so names line up.
   * @param {string | null} make @returns {HTMLElement} */
  function makeLogo(make) {
    if (make === null) { return el("i", "mk-logo"); }
    const img = document.createElement("img");
    img.className = "mk-logo";
    img.alt = "";
    img.src = `assets/makes/${make}.svg`;
    return img;
  }

  /** @param {CarRow} row @returns {HTMLElement} */
  function carRow(row) {
    const flags = [row.me ? "me" : "", row.fight ? "fight" : "", row.ir ? "ir" : "", row.swap ? "swap" : ""]
      .filter(Boolean).join(" ");
    const e = el("div", "row" + (flags ? " " + flags : ""));
    const [delta, deltaCls] = deltaParts(row.delta);
    const name = el("span", "n");
    name.append(el("span", "nm", row.name));
    if (row.wet) { name.append(el("b", "wet", "W")); }
    e.append(el("span", "p", row.pos), makeLogo(row.make), name, el("span", gapClass(row), row.gap), el("span", deltaCls, delta));
    if (row.lap !== null) { e.append(el("b", "lap lap-" + row.lap.kind, row.lap.text)); }
    return e;
  }

  /** @param {ClassRow} cls @returns {HTMLElement} */
  function classRow(cls) {
    const e = el("div", "cls");
    const chip = el("i", null);
    chip.style.background = cls.color;
    e.append(chip, el("b", null, cls.name), el("span", "n", cls.leader), el("span", "g", cls.gap));
    return e;
  }

  /** @param {HTMLElement} target @param {Tower} tower */
  function drawTower(target, tower) {
    const head = el("div", "thead");
    head.append(el("span", null, tower.header), el("small", null, tower.label));
    /** @type {HTMLElement[]} */
    const nodes = [head];
    for (const row of tower.rows) {
      nodes.push(row.kind === "car" ? carRow(row) : el("div", "skip", row.text));
    }
    for (const cls of tower.classes) { nodes.push(classRow(cls)); }
    const foot = el("div", "tfoot");
    foot.append(el("span", null, tower.foot));
    if (tower.ir !== null) { foot.append(el("b", null, tower.ir)); }
    nodes.push(foot);
    target.replaceChildren(...nodes);
    if (tower.flag === null) { target.removeAttribute("data-flag"); } else { target.dataset["flag"] = tower.flag; }
  }

  /** The sector table: a row per lap, each cell in the faster car's colour. @param {Sectors} data @returns {HTMLElement} */
  function sectorTable(data) {
    const box = el("div", "sec");
    const grid = el("div", "sec-grid");
    grid.style.gridTemplateColumns = "auto repeat(" + String(data.columns.length) + ", minmax(3.1rem, 1fr))";
    const last = data.columns.length - 1; // the lap total, set apart from the sectors
    grid.append(el("span", "sec-h"), ...data.columns.map((c, i) => el("span", i === last ? "sec-h total" : "sec-h", c)));
    for (const row of data.rows) {
      grid.append(el("span", "sec-lap", row.lap),
        ...row.cells.map((c, i) => el("span", "sec-c " + c.who + (i === last ? " total" : ""), c.text)));
    }
    const key = el("div", "sec-key");
    key.append(el("b", null, "Seconds faster:"), el("i", "sec-c me"), el("span", null, data.me), el("i", "sec-c rival"),
      el("span", null, data.rival));
    box.append(key, grid);
    return box;
  }

  /** @param {HTMLElement} target @param {Popup} popup */
  function fillPopup(target, popup) {
    target.className = popup.style === "radio" ? "pop radio" : "pop";
    target.dataset.kind = popup.kind;
    if (popup.style === "radio") {
      const tag = el("div", "pop-tag");
      const wave = el("span", "wave");
      for (let i = 0; i < 5; i += 1) { wave.append(el("b", null)); }
      tag.append(wave, "SOMA");
      target.replaceChildren(tag, el("div", "pop-line", "“" + popup.line + "”"), el("div", "pop-detail", popup.tag));
      return;
    }
    target.replaceChildren(el("div", "pop-tag", popup.tag), el("div", "pop-title", popup.title),
      el("div", "pop-detail", popup.detail));
    if (popup.sectors !== null) { target.append(sectorTable(popup.sectors)); }
  }

  /** @param {string} tag @param {Record<string, string>} attrs @returns {SVGElement} */
  function svg(tag, attrs) {
    const e = document.createElementNS(SVG, tag);
    for (const [key, value] of Object.entries(attrs)) { e.setAttribute(key, value); }
    return /** @type {SVGElement} */ (e);
  }

  /** One car. The map is redrawn several times a second, so a flash starts part-way through its blink to stay in step.
   * @param {Dot} car @returns {SVGElement} */
  function dot(car) {
    const size = DOTS.get(car.kind) ?? 0;
    const e = svg("circle", { cx: String(car.x), cy: String(car.y), fill: car.color,
      r: String(car.flash === null ? size : Math.max(size, FLASH_RADIUS)),
      class: "dot " + car.kind + (car.flash === null ? "" : " flash fl-" + car.flash) });
    if (car.flash !== null) { e.style.animationDelay = `-${String(Date.now() % FLASH_MS)}ms`; }
    return e;
  }

  /** The track, its start line, a dot per car (the player last, on top), and a key.
   * @param {HTMLElement} target @param {TrackMap} map */
  function drawMap(target, map) {
    const pad = 60;
    const width = Math.max(...map.path.map((p) => p[0]));
    const height = Math.max(...map.path.map((p) => p[1]));
    const root = svg("svg", { viewBox: [-pad, -pad, width + 2 * pad, height + 2 * pad].join(" ") });
    const line = "M" + map.path.map((p) => p.join(",")).join("L") + "Z";
    root.append(svg("path", { d: line, class: "road" }), svg("path", { d: line, class: "line" }));
    const [first, second] = map.path;
    if (first !== undefined && second !== undefined) {
      const turn = Math.atan2(second[1] - first[1], second[0] - first[0]) * 180 / Math.PI;
      root.append(svg("rect", { x: "-7", y: "-38", width: "14", height: "76", class: "start",
        transform: `translate(${String(first[0])} ${String(first[1])}) rotate(${String(turn)})` }));
    }
    root.append(...map.cars.map((car) => dot(car)));
    const key = el("div", "map-key");
    key.append(el("i", "me"), el("span", null, map.me), el("i", "lead"), el("span", null, "Leader"));
    target.replaceChildren(root, key);
  }

  /** @param {HTMLElement} target @param {TrackMap | null} map */
  function showMap(target, map) {
    const mapText = JSON.stringify(map);
    if (mapText === shown.mapText) { return; }
    shown.mapText = mapText;
    target.hidden = map === null;
    if (map === null) { target.replaceChildren(); } else { drawMap(target, map); }
  }

  /** @param {HTMLElement} target @param {boolean} entering */
  function animatePop(target, entering) {
    if (shown.popAnim) { shown.popAnim.cancel(); }
    if (reduceMotion) {
      target.hidden = !entering;
      return;
    }
    const off = { transform: "translateX(-3rem)", opacity: 0 };
    const on = { transform: "none", opacity: 1 };
    const anim = target.animate(entering ? [off, on] : [on, { opacity: 0 }],
      { duration: entering ? 450 : 300, easing: "cubic-bezier(.2,.8,.2,1)" });
    if (!entering) { anim.onfinish = () => { target.hidden = true; }; }
    shown.popAnim = anim;
  }

  /** @param {Popup | null} popup */
  function showPopup(popup) {
    if (!popEl) { return; }
    if (popup === null) {
      if (shown.popupId !== -1) {
        shown.popupId = -1;
        animatePop(popEl, false);
      }
      return;
    }
    if (popup.id === shown.popupId) { return; }
    shown.popupId = popup.id;
    fillPopup(popEl, popup);
    popEl.hidden = false;
    animatePop(popEl, true);
  }

  /** @param {State} state */
  function apply(state) {
    document.body.dataset["state"] = state.status === "live" ? "live" : "waiting";
    const towerText = JSON.stringify(state.tower);
    if (towerEl && towerText !== shown.towerText) {
      shown.towerText = towerText;
      if (state.tower === null) { towerEl.replaceChildren(); } else { drawTower(towerEl, state.tower); }
    }
    if (mapEl) { showMap(mapEl, state.map); }
    showPopup(state.popup);
  }

  /** @type {State} */
  const OFFLINE = { status: "offline", tower: null, popup: null, map: null };

  /** The overlay process is gone (socket closed for a few seconds): clear everything and show nothing. */
  function goOff() {
    apply(OFFLINE);
    document.body.dataset["state"] = "off";
  }

  // ---------- The socket. ----------

  /** Open the socket; after a drop, a timer opens a fresh one (no recursion on the stack).
   * @param {string} url @param {number} attempt */
  function connect(url, attempt) {
    if (attempt > MAX_RETRIES) {
      console.error("overlay: gave up reconnecting to", url);
      return;
    }
    const ws = new WebSocket(url);
    let opened = false;
    ws.addEventListener("open", () => { opened = true; });
    ws.addEventListener("message", (event) => {
      const state = typeof event.data === "string" ? readState(event.data) : null;
      if (state === null) {
        console.warn("overlay: ignored a malformed message");
        return;
      }
      window.clearTimeout(shown.offlineTimer);
      apply(state);
    });
    ws.addEventListener("close", () => {
      window.clearTimeout(shown.offlineTimer);
      shown.offlineTimer = window.setTimeout(() => { goOff(); }, OFFLINE_AFTER_MS);
      window.setTimeout(() => { connect(url, opened ? 1 : attempt + 1); }, RETRY_MS);
    });
  }

  // ---------- Sample data for ?demo=short|radio|battle (checking the layout without Python). ----------

  /** @param {Partial<CarRow> & {pos: string, name: string, gap: string}} fields @returns {CarRow} */
  function demoRow(fields) {
    return { kind: "car", make: null, delta: 0, me: false, fight: false, pit: false, ir: false, mark: null, wet: false,
      swap: false, lap: null, ...fields };
  }

  /** @returns {Popup} */
  function demoBattle() {
    /** @param {string} lap @param {string[]} values @returns {{lap: string, cells: Cell[]}} */
    const lapRow = (lap, values) => ({ lap, cells: values.map((v) => ({
      who: v === "=" ? "even" : v.startsWith("-") ? "rival" : "me", text: v.replace("-", "") })) });
    return { id: 1, kind: "battle", style: "short", tag: "BATTLE FOR P15", title: "Seagraves vs Brennan",
      detail: "0.4 s apart · 3 laps running", line: "", sectors: { me: "Seagraves", rival: "Brennan",
        columns: ["S1", "S2", "S3", "S4", "LAP"], rows: [lapRow("Lap 6", ["0.12", "-0.05", "=", "0.08", "0.15"]),
          lapRow("Lap 7", ["0.09", "-0.11", "0.04", "0.06", "0.08"]),
          lapRow("Lap 8", ["-0.03", "-0.14", "0.07", "0.21", "0.11"])] } };
  }

  /** @param {string} style @returns {Popup} */
  function demoPopup(style) {
    if (style === "battle") { return demoBattle(); }
    return { id: 1, kind: "catching", style, sectors: null, tag: "CATCHING", title: "P15 Brennan",
      detail: "0.4 s/lap faster · caught in ~3 laps",
      line: "Brennan, P15, 1.1 ahead. You're 0.4 a lap quicker. About 3 laps." };
  }

  /** A made-up track with a few cars. @returns {TrackMap} */
  function demoMap() {
    /** @type {[number, number][]} */
    const path = [];
    for (let i = 0; i < 120; i += 1) {
      const a = i / 120 * 2 * Math.PI;
      path.push([Math.round(500 + 470 * Math.cos(a)), Math.round(220 + (210 + 90 * Math.cos(2 * a)) * Math.sin(a))]);
    }
    /** @type {[number, string, string | null][]} */
    const spots = [[4, "car", null], [9, "car", null], [18, "car", "yellow"], [30, "lead", null], [45, "car", "black"],
      [52, "car", null], [60, "pit", null], [75, "car", "repair"], [88, "car", null], [93, "me", null]];
    const cars = spots.map(([i, kind, flash]) => ({ flash, x: path[i]?.[0] ?? 0, y: path[i]?.[1] ?? 0,
      kind, color: "#9a998f" }));
    return { path, cars, me: "Seagraves" };
  }

  /** @param {string} style @returns {State} */
  function demoState(style) {
    /** @type {(CarRow | SkipRow)[]} */
    const rows = [
      demoRow({ pos: "1", name: "M. Okafor", gap: "Leader", wet: true }),
      demoRow({ pos: "2", name: "J. Lindqvist", gap: "+1.3", swap: true, wet: true, lap: { text: "1:33.614", kind: "purple" } }),
      demoRow({ pos: "3", name: "A. Chorostecki", gap: "+10.5", delta: 1, wet: true }),
      { kind: "gap", text: "+14.2" },
      demoRow({ pos: "9", name: "T. Nakamura", gap: "+2.2", delta: -1, ir: true, lap: { text: "1:34.870", kind: "yellow" } }),
      { kind: "gap", text: "+8.6" },
      demoRow({ pos: "13", name: "R. Haddad", gap: "+0.3", fight: true, wet: true }),
      demoRow({ pos: "14", name: "D. Kowalski", gap: "+0.3", fight: true }),
      demoRow({ pos: "15", name: "S. Brennan", gap: "BLUE", delta: 2, mark: "blue", wet: true }),
      demoRow({ pos: "16", name: "C. Seagraves", gap: "+1.1", delta: 3, me: true, wet: true, lap: { text: "1:34.102", kind: "green" } }),
      demoRow({ pos: "17", name: "L. Moreau", gap: "PIT", delta: -2, pit: true, lap: { text: "1:58.340", kind: "plain" } }),
      demoRow({ pos: "18", name: "K. Adeyemi", gap: "SLOW", mark: "slow" }),
      demoRow({ pos: "19", name: "P. Ivers", gap: "REPAIR", delta: -1, mark: "repair" }),
    ];
    const makes = ["porsche", "bmw", "ferrari", "mclaren", "amg", "astonmartin", "lamborghini", "chevrolet", "ford",
      "audi", "acura"];
    let k = 0;
    for (const r of rows) {
      if (r.kind === "car") { r.make = makes[k % makes.length] ?? null; k += 1; }
    }
    const flag = document.body.dataset["flag"] ?? null;
    const labels = { green: "GREEN FLAG", yellow: "YELLOW", caution: "CAUTION", white: "FINAL LAP", checkered: "CHECKERED" };
    const label = flag !== null && flag in labels ? labels[/** @type {keyof typeof labels} */ (flag)] : "INTERVAL";
    return { status: "live", popup: demoPopup(style), map: demoMap(),
    tower: { header: "Lap 8 · 2:57:05", label, flag: flag !== null && FLAGS.has(flag) ? flag : null, rows,
      classes: [{ name: "GT3", color: "#ffb400", leader: "E. Varga", gap: "23.4 ahead" }],
      foot: "Very Wet · Rain 52% ↓", ir: "iR +34" } };
  }

  const params = new URLSearchParams(window.location.search);
  // Demo mode and the stand-in background come from the URL, or from the body's data attributes (the preview page
  // builds the overlay into an iframe, where there is no URL to read).
  if (params.get("bg") === "1" || document.body.dataset["bg"] === "1") { document.body.classList.add("bg"); }
  const demo = params.get("demo") ?? document.body.dataset["demo"] ?? null;
  if (demo === "short" || demo === "radio" || demo === "battle") {
    apply(demoState(demo));
  } else {
    connect(params.get("ws") ?? DEFAULT_WS, 1);
  }
}
