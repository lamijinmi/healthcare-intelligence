"""Capture documentation screenshots of the running app via headless Edge/Chrome (DevTools protocol).

Waits until Streamlit has finished rendering (no skeletons, no running status)
before capturing, so screenshots show real loaded data.

    python scripts/capture_screenshots.py [--base http://localhost:8502] [--dark]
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

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]
PAGES = {
    "01_home": "/?state=GA",
    "02_public_health": "/public-health?state=GA",
    "03_hospitals_medicare": "/hospitals?state=GA",
    "04_clinical_trials": "/clinical-trials?state=GA",
    "05_data_science_lab": "/lab?state=US",
    "06_data_quality": "/sources?state=GA",
    "07_assistant": "/assistant?state=GA",
}
READY_JS = """
(() => {
  const running = document.querySelector('[data-testid="stStatusWidget"]');
  const skeleton = document.querySelector('[data-testid="stSkeleton"], .stSkeleton');
  const app = document.querySelector('[data-testid="stMain"]');
  const plots = document.querySelectorAll('.js-plotly-plot .main-svg').length;
  const size = app ? app.innerText.length : 0;
  return JSON.stringify({ready: !!app && !running && !skeleton, plots, size});
})()
"""


class Cdp:
    def __init__(self, ws_url: str) -> None:
        self.ws = connect(ws_url, max_size=64 * 1024 * 1024).__enter__()
        self.next_id = 0

    def call(self, method: str, **params: object) -> dict:
        self.next_id += 1
        self.ws.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.next_id:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})


def wait_ready(cdp: Cdp, timeout: float = 90.0) -> None:
    """Ready = no running/skeleton indicators and content unchanged for ~4 s."""
    deadline = time.monotonic() + timeout
    stable, last = 0, None
    while time.monotonic() < deadline:
        res = cdp.call("Runtime.evaluate", expression=READY_JS, returnByValue=True)
        state = json.loads(res["result"]["value"])
        snapshot = (state["plots"], state["size"])
        stable = stable + 1 if state["ready"] and snapshot == last else 0
        last = snapshot
        if stable >= 8:  # unchanged for ~4 s
            time.sleep(1.5)  # let Plotly finish drawing
            return
        time.sleep(0.5)
    print("  warning: page did not report ready before timeout", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:8502")
    parser.add_argument("--dark", action="store_true", help="emulate prefers-color-scheme: dark")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=2400)
    args = parser.parse_args()

    browser = next((b for b in BROWSERS if Path(b).exists()), None)
    if browser is None:
        print("No Edge/Chrome found", file=sys.stderr)
        return 1
    out_dir = ROOT / "docs" / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    port = 9333
    profile = tempfile.mkdtemp(prefix="hci-cdp-")
    proc = subprocess.Popen(
        [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(40):
            try:
                targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read())
                page = next(t for t in targets if t.get("type") == "page")
                break
            except Exception:  # noqa: BLE001 — browser still starting
                time.sleep(0.5)
        else:
            print("Browser did not start", file=sys.stderr)
            return 1
        cdp = Cdp(page["webSocketDebuggerUrl"])
        cdp.call("Page.enable")
        cdp.call(
            "Emulation.setDeviceMetricsOverride",
            width=args.width,
            height=args.height,
            deviceScaleFactor=1,
            mobile=False,
        )
        scheme = "dark" if args.dark else "light"
        cdp.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])
        suffix = "_dark" if args.dark else ""
        for name, path in PAGES.items():
            cdp.call("Page.navigate", url=args.base + path)
            time.sleep(2)
            wait_ready(cdp)
            shot = cdp.call("Page.captureScreenshot", format="png")
            target = out_dir / f"{name}{suffix}.png"
            target.write_bytes(base64.b64decode(shot["data"]))
            print(f"{target.name}  {target.stat().st_size / 1024:,.0f} KB")
        return 0
    finally:
        proc.terminate()


if __name__ == "__main__":
    sys.exit(main())
