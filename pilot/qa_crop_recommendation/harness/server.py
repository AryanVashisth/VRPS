"""The dashboard as a separate process, reached over HTTP."""
import http.client, socket, subprocess
from common import *

class Server:
    def __init__(self):
        with socket.socket() as k: k.bind(("127.0.0.1", 0)); self.port = k.getsockname()[1]
        self.log = open(LOGS / "server.console.log", "ab"); t = time.perf_counter()
        self.p = subprocess.Popen([sys.executable, "-B", str(QA / "harness/serve.py"), str(self.port)], stdout=self.log, stderr=subprocess.STDOUT, cwd=PILOT)
        while time.perf_counter() - t < 60:
            try:
                if self.call("GET", "/")[0] == 200: break
            except OSError: time.sleep(.05)
        else: self.stop(); raise RuntimeError("the server did not start in 60 s")
        self.start_s = round(time.perf_counter() - t, 2)
    def call(self, method, path, body=None, head=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try: c.request(method, path, body, head or {}); r = c.getresponse(); return r.status, r.read()
        finally: c.close()
    def post(self, path, obj):
        st, b = self.call("POST", path, json.dumps(obj).encode(), {"content-type": "application/json"}); return st, json.loads(b)
    def stop(self): self.p.terminate(); self.p.wait(15); self.log.close()
