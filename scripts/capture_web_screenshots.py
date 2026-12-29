"""Visual QA for the Next.js frontend: full-page screenshots at four widths.

Waits until every loading skeleton is gone and the page text is stable, so screenshots
show real loaded data. Also reports pages that show an error or overflow horizontally.

    python scripts/capture_web_screenshots.py [--base URL] [--sizes desktop,mobile] [--pages 02_overview]
"""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_screenshots import BROWSERS, Cdp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SIZES = {  # name: (width, height, mobile)
    "desktop": (1440, 900, False),
    "laptop": (1024, 768, False),
    "tablet": (834, 1112, False),
    "mobile": (390, 844, True),
}
PAGES = {
    "01_landing": "/",
    "02_overview": "/workspace?state=GA",
    "03_public_health": "/workspace/public-health?state=GA",
    "04_hospitals": "/workspace/hospitals?state=GA",
    "05_medicare_spending": "/workspace/hospitals?state=GA&view=spending",
    "06_clinical_trials": "/workspace/trials?state=GA",
    "07_lab_correlations": "/workspace/lab?state=GA&view=correlations",
    "08_sources": "/workspace/sources?state=GA",
    "09_lab_prediction": "/workspace/lab?state=US&view=model",
}
PRESS = {"09_lab_prediction": "Run it"}  # buttons to click before the screenshot
MAX_HEIGHT = 7000  # px; keeps full-page captures to a reviewable size
READY_JS = """
(() => {
  const busy = document.querySelectorAll('[aria-busy="true"], .animate-pulse').length;
  const main = document.querySelector('main');
  return JSON.stringify({
    busy,
    size: main ? main.innerText.length : 0,
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    height: document.documentElement.scrollHeight,
    errors: main ? main.querySelectorAll('[role="alert"]').length : 1,
  });
})()
"""


def wait_ready(cdp: Cdp, timeout: float = 90.0) -> dict:
    """Ready = no skeletons and main text unchanged for ~3 s."""
    deadline = time.monotonic() + timeout
    stable, last, state = 0, None, {}
    while time.monotonic() < deadline:
        state = json.loads(cdp.call("Runtime.evaluate", expression=READY_JS, returnByValue=True)["result"]["value"])
        snapshot = state["size"]
        stable = stable + 1 if state["busy"] == 0 and state["size"] > 0 and snapshot == last else 0
        last = snapshot
        if stable >= 6:
            time.sleep(0.8)  # chart transitions settle
            return state
        time.sleep(0.5)
    print("  warning: page did not report ready before timeout", file=sys.stderr)
    return state


def set_viewport(cdp: Cdp, width: int, height: int, mobile: bool) -> None:
    cdp.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=mobile)


def start_browser(port: int) -> tuple[subprocess.Popen, dict]:
    browser = next((b for b in BROWSERS if Path(b).exists()), None)
    if browser is None:
        raise SystemExit("No Edge/Chrome found")
    profile = tempfile.mkdtemp(prefix="hci-web-cdp-")
    proc = subprocess.Popen(
        [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--disable-renderer-backgrounding",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--no-first-run",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(40):
        try:
            targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read())
            return proc, next(t for t in targets if t.get("type") == "page")
        except Exception:  # noqa: BLE001 — browser still starting
            time.sleep(0.5)
    proc.terminate()
    raise SystemExit("Browser did not start")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:3000")
    parser.add_argument("--sizes", default=",".join(SIZES))
    parser.add_argument("--pages", default=",".join(PAGES), help="comma-separated page names")
    args = parser.parse_args()

    proc, page = start_browser(9334)
    problems: list[str] = []
    try:
        cdp = Cdp(page["webSocketDebuggerUrl"])
        cdp.call("Page.enable")
        cdp.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        for size in args.sizes.split(","):
            width, height, mobile = SIZES[size]
            out_dir = ROOT / "docs" / "screenshots" / "web" / size
            out_dir.mkdir(parents=True, exist_ok=True)
            set_viewport(cdp, width, height, mobile)
            for name in args.pages.split(","):
                cdp.call("Page.navigate", url=args.base + PAGES[name])
                time.sleep(1.5)
                state = wait_ready(cdp)
                if name in PRESS:
                    button = (
                        f"[...document.querySelectorAll('button')].find(b => b.innerText.trim() === '{PRESS[name]}')"
                    )
                    cdp.call("Runtime.evaluate", expression=f"{button}.click()")
                    time.sleep(8)  # the model fits on the server
                    state = wait_ready(cdp)
                if state.get("overflow", 0) > 0:
                    problems.append(f"{size}/{name}: horizontal overflow of {state['overflow']} px")
                if state.get("errors", 1):
                    problems.append(f"{size}/{name}: the page shows an error")
                full = min(int(state.get("height", height)), MAX_HEIGHT)
                # Grow the viewport to the page so sticky full-height elements (the rail) render as users see them.
                set_viewport(cdp, width, full, mobile)
                time.sleep(0.6)
                shot = cdp.call(
                    "Page.captureScreenshot",
                    format="png",
                    clip={"x": 0, "y": 0, "width": width, "height": full, "scale": 1},
                )
                set_viewport(cdp, width, height, mobile)
                target = out_dir / f"{name}.png"
                target.write_bytes(base64.b64decode(shot["data"]))
                print(f"{size:8} {target.name:28} {width}x{full}  {target.stat().st_size / 1024:,.0f} KB")
    finally:
        proc.terminate()
    if problems:
        print("\nProblems:", *problems, sep="\n  ")
        return 2
    print("\nNo errors or horizontal overflow at any size.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
