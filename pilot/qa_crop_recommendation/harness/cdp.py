"""A very small Chrome DevTools client: open a page, run JavaScript, take screenshots. Outside hosts are blocked."""
import base64, itertools, json, subprocess, tempfile, time, urllib.request
from pathlib import Path
from websockets.sync.client import connect

class Page:
    def __init__(self, browser, width=1280, height=900):
        self.tmp = tempfile.TemporaryDirectory(prefix="qa_chrome_", ignore_cleanup_errors=True); prof = Path(self.tmp.name); self.ids = itertools.count(1); self.errors = []
        self.proc = subprocess.Popen([browser, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", "--remote-debugging-port=0", "--remote-allow-origins=*", f"--user-data-dir={prof}", f"--window-size={width},{height}",
                                      "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        f = prof / "DevToolsActivePort"; end = time.time() + 20
        while not (f.is_file() and f.read_text().strip()) and time.time() < end: time.sleep(.05)
        port = f.read_text().split()[0]; tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=10).read())
        self.ws = connect(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"], max_size=None)
        for d in ("Page", "Runtime", "Log"): self.cmd(f"{d}.enable")
    def cmd(self, method, **params):
        i = next(self.ids); self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        while True:
            r = json.loads(self.ws.recv(timeout=60))
            if r.get("method") == "Runtime.exceptionThrown": self.errors.append(r["params"]["exceptionDetails"].get("exception", {}).get("description", "?")[:200])
            if r.get("id") == i:
                if "error" in r: raise RuntimeError(r["error"])
                return r["result"]
    def js(self, code):
        r = self.cmd("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r: raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", "script failed")[:300])
        return r["result"].get("value")
    def wait(self, code, seconds=15):
        end = time.time() + seconds
        while time.time() < end:
            if v := self.js(code): return v
            time.sleep(.1)
        raise TimeoutError(f"page never reached: {code[:120]}")
    def size(self, w, h, mobile=False): self.cmd("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=mobile)
    def shot(self, path): Path(path).write_bytes(base64.b64decode(self.cmd("Page.captureScreenshot", format="png")["data"]))
    def close(self):
        try: self.cmd("Browser.close")
        except Exception: pass
        try: self.ws.close(); self.proc.wait(10)
        except Exception: self.proc.kill()
        self.tmp.cleanup()
