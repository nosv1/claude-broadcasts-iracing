"""Build a one-file preview of the overlay with sample data, to look at without iRacing (as a Claude artifact or in any
browser). The real page, CSS, JS and logo are inlined into an iframe, scaled to fit, over a stand-in cockpit.

    uv run python tools/preview.py <output.html>
"""

import base64
import json
import sys
from pathlib import Path

OVERLAY = Path(__file__).resolve().parent.parent / "overlay"
STYLES = ("short", "radio")

PAGE = """<title>Mo v0 Overlay Preview</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
/* Layout: one 16:9 stage holding the real overlay page (iframe, scaled to fit) over a stand-in VR cockpit. */
:root { --bg: #121210; --panel: #1b1b17; --fg: #ecebe5; --muted: #a3a298; --line: #2e2e27; --accent: #d9d7cc;
  --f-ui: "Manrope", "Segoe UI", system-ui, sans-serif; color-scheme: dark; }
body { background: var(--bg); color: var(--fg); font: 15px/1.5 var(--f-ui); }
.wrap { max-width: 1280px; margin: 0 auto; padding-block: 24px 48px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
h1 { font: 700 26px/1.2 "Playfair Display", Georgia, serif; margin: 0 0 4px; font-variant-numeric: lining-nums; }
p { margin: 0 0 14px; color: var(--muted); max-width: 70ch; }
.seg { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; margin-bottom: 14px; }
.seg span { font-size: 12px; letter-spacing: .1em; text-transform: uppercase; color: var(--muted); margin-right: 4px; }
.seg button { font: 600 14px var(--f-ui); color: var(--fg); background: var(--panel); border: 1px solid var(--line);
  border-radius: 6px; padding: 6px 12px; cursor: pointer; }
.seg button[aria-pressed="true"] { border-color: var(--accent); background: #2a2a23; }
.seg button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.stage { position: relative; width: 100%; max-width: 100%; aspect-ratio: 16 / 9; overflow: hidden; border-radius: 6px;
  background: #20262c; }
.scene, .scene > div { position: absolute; inset: 0; }
.scene { background: linear-gradient(#86a9c6 0%, #cfdbe3 41%, #6f8d52 41%, #3f5a2e 100%); filter: blur(2px); }
.scene .road { background: linear-gradient(#6a6d72, #2c2e32); clip-path: polygon(47% 41%, 53% 41%, 98% 100%, 2% 100%); }
.scene .dash { top: auto; left: -6%; right: -6%; bottom: -8%; height: 34%; background: #131417;
  border-radius: 50% 50% 0 0 / 60% 60% 0 0; }
/* color-scheme matches the overlay page's, or the browser paints the iframe opaque and hides the cockpit. */
iframe { position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; border: 0; transform-origin: 0 0;
  background: transparent; color-scheme: normal; }
</style>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@700&family=Manrope:wght@500;600&display=swap">
<div class="wrap">
  <h1>Mo v0 Overlay Preview</h1>
  <p>The real overlay page with sample data, drawn at 1920&times;1080 and scaled to fit. The cockpit behind it is a
    stand-in. Short popups are what shows now; radio is for when Soma posts its calls.</p>
  <div class="seg" role="group" aria-label="Popup style"><span>Popup</span>
    <button type="button" id="style-short" aria-pressed="true">Short</button>
    <button type="button" id="style-radio" aria-pressed="false">Radio</button>
  </div>
  <div class="seg" role="group" aria-label="Track flag"><span>Flag</span>
    <button type="button" data-flag="" aria-pressed="true">None</button>
    <button type="button" data-flag="green" aria-pressed="false">Green</button>
    <button type="button" data-flag="yellow" aria-pressed="false">Yellow</button>
    <button type="button" data-flag="caution" aria-pressed="false">Caution</button>
    <button type="button" data-flag="white" aria-pressed="false">White</button>
    <button type="button" data-flag="checkered" aria-pressed="false">Checkered</button>
  </div>
  <div class="stage" id="stage">
    <div class="scene"><div class="road"></div><div class="dash"></div></div>
    <iframe id="overlay" title="Overlay with sample data"></iframe>
  </div>
</div>
<script>
(function () {
  "use strict";
  const PAGES = __PAGES__;
  const stage = document.getElementById("stage");
  const frame = document.getElementById("overlay");
  if (!stage || !frame) { throw new Error("preview: stage or frame missing"); }
  function fit() { frame.style.transform = "scale(" + (stage.clientWidth / 1920) + ")"; }
  const current = { style: "short", flag: "" };
  function show() {
    const page = PAGES[current.style];
    const marker = 'data-demo="' + current.style + '"';
    frame.srcdoc = current.flag ? page.replace(marker, marker + ' data-flag="' + current.flag + '"') : page;
    ["short", "radio"].forEach((s) => {
      document.getElementById("style-" + s).setAttribute("aria-pressed", String(s === current.style));
    });
    document.querySelectorAll("button[data-flag]").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.dataset.flag === current.flag));
    });
  }
  document.getElementById("style-short").addEventListener("click", () => { current.style = "short"; show(); });
  document.getElementById("style-radio").addEventListener("click", () => { current.style = "radio"; show(); });
  document.querySelectorAll("button[data-flag]").forEach((b) => {
    b.addEventListener("click", () => { current.flag = b.dataset.flag || ""; show(); });
  });
  new ResizeObserver(fit).observe(stage);
  fit();
  show();
})();
</script>
"""


def overlay_page(style: str) -> str:
    """The overlay's index.html with its CSS, JS and logo inlined, in demo mode `style`."""
    if style not in STYLES:
        raise ValueError(f"style must be one of {STYLES}")
    html = (OVERLAY / "index.html").read_text(encoding="utf-8")
    css = (OVERLAY / "overlay.css").read_text(encoding="utf-8")
    js = (OVERLAY / "overlay.js").read_text(encoding="utf-8")
    logo = base64.b64encode((OVERLAY / "assets" / "monogram.png").read_bytes()).decode("ascii")
    css = css.replace('url("assets/monogram.png")', f'url("data:image/png;base64,{logo}")')
    swaps = (('<link rel="stylesheet" href="overlay.css">', f"<style>{css}</style>"),
             ('<script src="overlay.js"></script>', f"<script>{js}</script>"),
             ('<body data-state="off">', f'<body data-state="off" data-demo="{style}">'))
    for old, new in swaps:
        if html.count(old) != 1:
            raise ValueError(f"overlay/index.html no longer contains {old!r}")
        html = html.replace(old, new)
    return html


def main() -> int:
    """Write the preview page to the path given."""
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    pages = json.dumps({style: overlay_page(style) for style in STYLES}).replace("</", "<\\/")
    Path(sys.argv[1]).write_text(PAGE.replace("__PAGES__", pages), encoding="utf-8")
    print("wrote", sys.argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
