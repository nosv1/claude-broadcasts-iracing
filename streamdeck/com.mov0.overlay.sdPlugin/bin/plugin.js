// Stream Deck plugin for the Mo v0 overlay. One key: a press runs `broadcast toggle` (start the overlay live, or stop
// it), and the key lights while the overlay is actually running. "Running" is checked once a second by opening a TCP
// connection to the overlay's websocket port, so the light follows the truth even when the overlay was started or
// stopped some other way. Stream Deck runs this file with its bundled Node 20 and restarts it if it exits.
"use strict";

const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
const { spawn } = require("node:child_process");
const WebSocketClient = require("ws");

const OVERLAY_HOST = "127.0.0.1";
const OVERLAY_PORT = 8765;
const PROBE_EVERY_MS = 1000;
const PROBE_TIMEOUT_MS = 500;
const RECHECK_AFTER_PRESS_MS = 2500;
const MAX_KEYS = 32;
const OFF = 0;
const ON = 1;
// The plugin folder is linked into Stream Deck's Plugins folder from the repo: bin -> plugin -> streamdeck -> repo.
const REPO = path.resolve(fs.realpathSync(__dirname), "..", "..", "..");
const PYTHON = path.join(REPO, ".venv", "Scripts", "python.exe");
const TOGGLE_SCRIPT = path.join(REPO, "scripts", "overlay-toggle.cmd");

/**
 * @typedef {{port: number, uuid: string, registerEvent: string}} LaunchArgs
 * @typedef {{event?: unknown, context?: unknown}} DeckMessage
 * @typedef {{deck: import("ws").WebSocket, keys: Set<string>, state: number}} Plugin
 */

/** Stream Deck starts the plugin with `-port <n> -pluginUUID <id> -registerEvent <name> -info <json>`.
 * @param {string[]} argv @returns {LaunchArgs | null} */
function readArgs(argv) {
  /** @type {Map<string, string>} */
  const pairs = new Map();
  for (let i = 0; i + 1 < argv.length && i < 20; i += 2) {
    const key = argv[i];
    const value = argv[i + 1];
    if (key !== undefined && value !== undefined) { pairs.set(key, value); }
  }
  const port = Number(pairs.get("-port"));
  const uuid = pairs.get("-pluginUUID");
  const registerEvent = pairs.get("-registerEvent");
  if (!Number.isInteger(port) || port <= 0 || uuid === undefined || registerEvent === undefined) { return null; }
  return { port, uuid, registerEvent };
}

/** @param {Plugin} plugin @param {object} message */
function send(plugin, message) {
  if (plugin.deck.readyState === WebSocketClient.OPEN) { plugin.deck.send(JSON.stringify(message)); }
}

/** Light or dim every key. @param {Plugin} plugin */
function paint(plugin) {
  for (const context of plugin.keys) {
    send(plugin, { event: "setState", context, payload: { state: plugin.state } });
  }
}

/** Is the overlay's websocket port accepting connections? @returns {Promise<boolean>} */
function overlayRunning() {
  return new Promise((resolve) => {
    const socket = net.createConnection({ host: OVERLAY_HOST, port: OVERLAY_PORT, timeout: PROBE_TIMEOUT_MS });
    socket.once("connect", () => { socket.destroy(); resolve(true); });
    socket.once("timeout", () => { socket.destroy(); resolve(false); });
    socket.once("error", () => { socket.destroy(); resolve(false); });
  });
}

/** @param {Plugin} plugin */
async function probe(plugin) {
  const state = (await overlayRunning()) ? ON : OFF;
  if (state !== plugin.state) {
    plugin.state = state;
    paint(plugin);
  }
}

/** Run scripts/overlay-toggle.cmd, which opens the small window that says what the press did.
 * @param {Plugin} plugin @param {string} context */
function toggle(plugin, context) {
  if (!fs.existsSync(PYTHON) || !fs.existsSync(TOGGLE_SCRIPT)) {
    console.error("missing", PYTHON, "or", TOGGLE_SCRIPT, "(run uv sync in the repo)");
    send(plugin, { event: "showAlert", context });
    return;
  }
  const child = spawn("cmd.exe", ["/d", "/c", TOGGLE_SCRIPT],
    { cwd: REPO, detached: true, stdio: "ignore", windowsHide: true });
  child.once("error", (err) => {
    console.error("could not start the overlay:", err);
    send(plugin, { event: "showAlert", context });
  });
  child.unref();
  setTimeout(() => { void probe(plugin); }, RECHECK_AFTER_PRESS_MS); // probe never rejects
}

/** @param {Plugin} plugin @param {string} text */
function onDeckMessage(plugin, text) {
  /** @type {DeckMessage} */
  let message;
  try {
    message = JSON.parse(text);
  } catch (err) {
    console.error("ignored a message from Stream Deck that is not JSON", err);
    return;
  }
  const context = typeof message.context === "string" ? message.context : null;
  if (context === null) { return; }
  if (message.event === "willAppear" && plugin.keys.size < MAX_KEYS) {
    plugin.keys.add(context);
    send(plugin, { event: "setState", context, payload: { state: plugin.state } });
  } else if (message.event === "willDisappear") {
    plugin.keys.delete(context);
  } else if (message.event === "keyDown") {
    toggle(plugin, context);
  }
}

function main() {
  const args = readArgs(process.argv.slice(2));
  if (args === null) {
    console.error("missing Stream Deck launch arguments");
    process.exitCode = 1;
    return;
  }
  /** @type {Plugin} */
  const plugin = { deck: new WebSocketClient(`ws://127.0.0.1:${String(args.port)}`), keys: new Set(), state: OFF };
  plugin.deck.on("open", () => { send(plugin, { event: args.registerEvent, uuid: args.uuid }); });
  plugin.deck.on("message", (data) => { onDeckMessage(plugin, String(data)); });
  plugin.deck.on("error", (err) => { console.error("Stream Deck connection error:", err); });
  // Stream Deck owns this process: when its socket closes, exit and let it restart the plugin.
  plugin.deck.on("close", () => { process.exit(0); });
  // Runs for the life of the process (Stream Deck's); each tick is one bounded TCP probe.
  setInterval(() => { void probe(plugin); }, PROBE_EVERY_MS); // probe never rejects
}

main();
