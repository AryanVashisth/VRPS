"""Speed, load and memory. All limits are QA limits: the project states none. Run alone."""
import platform
from concurrent.futures import ThreadPoolExecutor
import numpy as np, psutil
from common import *
from server import Server
from module_03_crop_recommendation.src.infer import CropRecommendationModel

s = Suite("performance"); P = "Performance"; M = s.metrics
V = {"N": 40, "P": 20, "K": 20, "pH": 7.3, "Temperature": 31.8, "Humidity": 56.1, "Rainfall": 308}; G = {**V, "value_source": "guide"}
M["machine"] = {"logical_cores": os.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 1e9, 1), "os": platform.platform(), "python": platform.python_version(), "cpu_busy_before_percent": psutil.cpu_percent(interval=2)}
q = lambda a: {"p50": round(float(np.percentile(a, 50)), 2), "p95": round(float(np.percentile(a, 95)), 2), "p99": round(float(np.percentile(a, 99)), 2), "max": round(float(max(a)), 2), "n": len(a)}
def timed(f, n):
    o = []
    for _ in range(n): t = time.perf_counter(); f(); o.append((time.perf_counter() - t) * 1000)
    return o
L = "QA limit"; f = M3 / "artifacts/crop_recommendation_v1.onnx"; M["model_mb"] = round(f.stat().st_size / 1e6, 2)
s.check("PER-01", P, "Model file size", f.name, "at most 10 MB", L, lambda: (M["model_mb"] <= 10, f"{M['model_mb']} MB"), severity="Low")
M["load_ms"] = q(timed(CropRecommendationModel, 15)); s.check("PER-02", P, "Loading the model", "15 loads", "p95 at most 1,000 ms", L, lambda: (M["load_ms"]["p95"] <= 1000, M["load_ms"]))
m = CropRecommendationModel(); timed(lambda: m.predict_one(V), 50)
for i, (k, t, x) in enumerate((("predict_ms", "One recommendation, field values", V), ("guide_ms", "One recommendation, looked-up values", G)), 3):
    M[k] = q(timed(lambda: m.predict_one(x), 2000)); s.check(f"PER-{i:02d}", P, t, "2,000 calls after warm-up", "p95 at most 50 ms", L, lambda k=k: (M[k]["p95"] <= 50, M[k]))
t = time.perf_counter(); m.predict_many([V] * 5000); M["batch_per_s"] = round(5000 / (time.perf_counter() - t)); s.check("PER-05", P, "Long list of fields", "5,000 rows, predict_many", "at least 100 per second", L, lambda: (M["batch_per_s"] >= 100, f"{M['batch_per_s']:,} per second"))
t = time.perf_counter()
with ThreadPoolExecutor(8) as ex: same = len({json.dumps(r) for r in ex.map(lambda _: m.predict_one(V), range(3000))})
M["threads8_per_s"] = round(3000 / (time.perf_counter() - t)); s.check("PER-06", P, "8 threads share one model", "3,000 calls", "at least 100 per second, one identical answer", L, lambda: (M["threads8_per_s"] >= 100 and same == 1, f"{M['threads8_per_s']:,} per second, {same} distinct answer"))
pr = psutil.Process(); a = pr.memory_info().rss; [m.predict_one(V) for _ in range(10000)]; M["memory_growth_mb"] = round((pr.memory_info().rss - a) / 1e6, 2); s.check("PER-07", P, "Memory stays flat", "10,000 calls", "growth at most 20 MB", L, lambda: (M["memory_growth_mb"] <= 20, f"{M['memory_growth_mb']} MB"), severity="High")
v = Server()
try:
    M["server_start_s"] = v.start_s; s.check("PER-08", P, "Dashboard start", "new process until the page answers", "at most 20 s", L, lambda: (v.start_s <= 20, f"{v.start_s} s"), severity="Low")
    call = lambda x=V: v.post("/api/infer/module_03_crop_recommendation", {"features": x}); t = time.perf_counter(); st, _ = call(); M["first_request_ms"] = round((time.perf_counter() - t) * 1000)
    s.check("PER-09", P, "First request on a fresh server (loads the model)", "1 request", "at most 5,000 ms", L, lambda: (st == 200 and M["first_request_ms"] <= 5000, f"{M['first_request_ms']} ms"), severity="Low")
    M["api_ms"] = q(timed(call, 300)); s.check("PER-10", P, "One recommendation over HTTP", "300 requests, one after the other", "p95 at most 500 ms", L, lambda: (M["api_ms"]["p95"] <= 500, M["api_ms"]))
    def many():
        lat = []
        def one(i):
            t = time.perf_counter(); st, r = call(V if i % 2 else {**V, "pH": 5.0, "Temperature": 24, "Rainfall": 1300, "Humidity": 84}); lat.append((time.perf_counter() - t) * 1000); return st, i % 2, r["result"]["crop"] if st == 200 else None
        t = time.perf_counter()
        with ThreadPoolExecutor(20) as ex: r = list(ex.map(one, range(1000)))
        sec = time.perf_counter() - t; ok = all(x[0] == 200 for x in r); mixed = len({x[1:] for x in r}) == 2; M["load_20_users"] = {**q(lat), "per_s": round(1000 / sec), "errors": sum(x[0] != 200 for x in r)}
        return ok and mixed and M["load_20_users"]["p95"] <= 1000, {**M["load_20_users"], "answers mixed up": not mixed}
    s.check("PER-11", P, "20 users at once", "1,000 requests, 2 different fields", "no error, no mixed-up answers, p95 at most 1,000 ms", L, many, severity="High")
finally: v.stop()
s.save()
