"""Layout gate: no control overflows its card, wraps its label, or clips its text.

Run after any UI edit, before shipping:  python site/check-overflow.py [hash ...]
Loads each route at phone (375x812) and desktop (1280x800) widths and exits 1 on:
  - page-wide sideways scroll (the document is wider than the viewport)
  - a button, toggle or tab whose label wraps onto a second line
  - a button, toggle or tab whose text is clipped, or that sticks out past its card
  - a toggle group or tab bar that wraps to a second row, scrolls sideways or runs past its card
Tables and draft boards may scroll sideways on a phone by design; they are not flagged.
"""
import http.server
import socketserver
import sys
import threading
from functools import partial
from pathlib import Path

from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parent
SEED = SITE.parent / ".agents" / "verify-seed.js"
ROUTES = [
    "#dashboard",
    "#watch",
    "#league/1341184676601028608",
    "#league/1341184676601028608/history",
    "#league/1312276370583220224/history",
    "#league/1312276370583220224/players",
]
VIEWPORTS = {"phone": (375, 812), "desktop": (1280, 800)}
CONTROLS = "button, .toggle, .tab, [role=tab]"
GROUPS = ".toggle-group, .tab-bar, .history-seasons"

PROBE = """(sel) => {
  const out = [];
  const name = (el) => (el.innerText || el.getAttribute('aria-label') || el.className || el.tagName).trim().replace(/\\s+/g, ' ').slice(0, 40);
  const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden'; };
  if (document.documentElement.scrollWidth > innerWidth + 1)
    out.push(`page scrolls sideways: ${document.documentElement.scrollWidth}px > ${innerWidth}px`);
  // Inside a sideways-scrolling container (a data table, the draft board, the phone tab
  // strip) the content is meant to run past the edge; the container itself is the unit.
  const inScroller = (el) => { for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
    if (/(auto|scroll)/.test(getComputedStyle(a).overflowX) && a.scrollWidth > a.clientWidth + 1) return true; } return false; };
  const card = (el) => el.parentElement && el.parentElement.closest('.card, .modal');
  for (const el of document.querySelectorAll(sel.controls)) {
    if (!visible(el) || inScroller(el)) continue;
    // Wrapped label: any one text run inside the control breaks onto a second line.
    // (Per text node, so an icon or a kbd chip beside the label is not a "line".)
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n; (n = walk.nextNode());) {
      if (!n.textContent.trim()) continue;
      const range = document.createRange(); range.selectNodeContents(n);
      const tops = new Set([...range.getClientRects()].filter(r => r.width > 1).map(r => Math.round(r.top)));
      if (tops.size > 1) { out.push(`label wraps: "${name(el)}"`); break; }
    }
    // Content wider than the control: clipped if it hides overflow, spilling over its neighbours if not.
    if (el.scrollWidth > el.clientWidth + 1) out.push(`${getComputedStyle(el).overflowX === 'visible' ? 'content spills out' : 'text clipped'}: "${name(el)}"`);
    const c = card(el);
    if (c) { const a = el.getBoundingClientRect(), b = c.getBoundingClientRect();
      if (a.right > b.right + 1 || a.left < b.left - 1) out.push(`sticks out of its card: "${name(el)}"`); }
  }
  for (const g of document.querySelectorAll(sel.groups)) {
    if (!visible(g)) continue;
    // The tab bar is the one sanctioned swipe strip on a phone (DESIGN.md); everything else fits.
    if (g.scrollWidth > g.clientWidth + 1 && !(innerWidth <= 720 && g.matches('.tab-bar')))
      out.push(`group scrolls sideways: ${g.className}`);
    // A second row means some child starts below where the first row's children end
    // (a raised active tab is offset, not wrapped).
    const rects = [...g.children].filter(visible).map(k => k.getBoundingClientRect());
    const firstBottom = Math.min(...rects.map(r => r.bottom));
    // League tabs wrap three to a row on a phone (DESIGN.md).
    if (rects.some(r => r.top >= firstBottom - 1) && !(innerWidth <= 600 && g.matches('.standings-tab-bar'))) out.push(`group wraps to a second row: ${g.className}`);
    const c = card(g);
    if (c && g.getBoundingClientRect().right > c.getBoundingClientRect().right + 1) out.push(`group runs past its card: ${g.className}`);
  }
  return [...new Set(out)];
}"""


def main() -> int:
    routes = sys.argv[1:] or ROUTES
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = partial(Quiet, directory=str(SITE))
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}/"
        bad = 0
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for label, (w, hgt) in VIEWPORTS.items():
                ctx = browser.new_context(viewport={"width": w, "height": hgt})
                if SEED.is_file():  # signs in as the fixture account, same as verify-app.py
                    ctx.add_init_script(path=str(SEED))
                page = ctx.new_page()
                for route in routes:
                    page.goto(base + route)
                    page.wait_for_timeout(6000)  # league history fetches Sleeper before it paints
                    # A signed-out page has none of the views under test; passing it would be a lie.
                    if page.locator("text=Connect your public Sleeper username").count():
                        bad += 1
                        print(f"FAIL {label:7} {route}: signed out, nothing checked (seed {SEED})")
                        continue
                    for issue in page.evaluate(PROBE, {"controls": CONTROLS, "groups": GROUPS}):
                        bad += 1
                        print(f"FAIL {label:7} {route}: {issue}")
                ctx.close()
            browser.close()
        httpd.shutdown()
    print("overflow check:", "FAIL" if bad else "OK", f"({bad} issue{'s' if bad != 1 else ''})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
