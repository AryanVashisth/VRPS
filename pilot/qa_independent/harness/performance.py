"""Speed, throughput, memory and load of both modules. Run alone: other work on the machine changes the numbers."""
import json, os, platform, subprocess, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np, psutil
from common import *
sys.path.insert(0, str(PILOT / "dashboard"))
import app
os.environ.pop("GEMINI_API_KEY", None)
from fastapi.testclient import TestClient
from module_03_crop_recommendation.src.infer import CropRecommendationModel
from module_04_fertilizer_recommendation.src.infer import FertilizerModel

s = Suite("performance", "Performance")
P = "Performance"
X3 = app._sample_for("module_03_crop_recommendation", {"x": 1}); X4 = {**app._sample_for("module_04_fertilizer_recommendation", {"x": 1}), "Nitrogen": 300, "Phosphorous": 8, "Potassium": 200, "npk_unit": "kg/ha"}
s.metrics["background_cpu_percent_before"] = psutil.cpu_percent(interval=3)
s.metrics["machine"] = {"cpu": platform.processor(), "logical_cores": os.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 1e9, 1), "os": platform.platform(), "python": platform.python_version()}
q = lambda a: {"p50": round(float(np.percentile(a, 50)), 3), "p95": round(float(np.percentile(a, 95)), 3), "p99": round(float(np.percentile(a, 99)), 3), "max": round(float(max(a)), 3), "n": len(a)}
def timed(f, n):
    out = []
    for _ in range(n): t = time.perf_counter(); f(); out.append((time.perf_counter() - t) * 1000)
    return out
for tag, name, Model, x, art, mb in (("M3", "Crop", CropRecommendationModel, X3, M3 / "artifacts/crop_recommendation_v1.onnx", 10), ("M4", "Fertilizer", FertilizerModel, X4, M4 / "artifacts/model.onnx", 10)):
    mod = "M3 Crop" if tag == "M3" else "M4 Fertilizer"; M = s.metrics.setdefault(tag, {})
    M["size_mb"] = round(art.stat().st_size / 1e6, 3); s.check(f"{tag}-PER-01", P, "Model file is small enough for a phone", art.name, f"<= {mb} MB", "QA criterion", lambda M=M, mb=mb: (M["size_mb"] <= mb, f"{M['size_mb']} MB"), "QA", module=mod)
    M["load_ms"] = q(timed(Model, 15)); s.check(f"{tag}-PER-02", P, "Loading the model", "15 loads", "p95 <= 1,000 ms", "QA criterion", lambda M=M: (M["load_ms"]["p95"] <= 1000, M["load_ms"]), "QA", module=mod)
    mdl = Model(); timed(lambda: mdl.predict_one(x), 50); M["predict_ms"] = q(timed(lambda: mdl.predict_one(x), 2000)); s.check(f"{tag}-PER-03", P, "One recommendation", "2,000 calls, one model", "p95 <= 50 ms", "QA criterion", lambda M=M: (M["predict_ms"]["p95"] <= 50, M["predict_ms"]), "QA", module=mod)
    def conc(mdl=mdl, x=x, M=M):
        t = time.perf_counter()
        with ThreadPoolExecutor(8) as ex: list(ex.map(lambda _: mdl.predict_one(x), range(2000)))
        M["calls_per_s_8_threads"] = round(2000 / (time.perf_counter() - t)); return M["calls_per_s_8_threads"] >= 100, f"{M['calls_per_s_8_threads']:,} per second"
    s.check(f"{tag}-PER-04", P, "Load: 8 threads", "2,000 calls", ">= 100 per second", "QA criterion", conc, "QA", module=mod)
    def mem(mdl=mdl, x=x, M=M):
        pr = psutil.Process(); [mdl.predict_one(x) for _ in range(500)]; a = pr.memory_info().rss; [mdl.predict_one(x) for _ in range(5000)]; M["memory_growth_mb"] = round((pr.memory_info().rss - a) / 1e6, 2); return M["memory_growth_mb"] <= 20, f"{M['memory_growth_mb']} MB"
    s.check(f"{tag}-PER-05", P, "Memory stays flat in long use", "5,000 calls", "growth <= 20 MB", "QA criterion", mem, "QA", module=mod)
    c = TestClient(app.app); url = f"/api/infer/module_0{tag[1]}_{'crop' if tag == 'M3' else 'fertilizer'}_recommendation"; call = lambda url=url, x=x: c.post(url, json={"features": x}); call()
    M["api_ms"] = q(timed(call, 40)); s.check(f"{tag}-PER-06", P, "One recommendation through the API", "40 requests, in-process client", "p95 <= 500 ms", "QA criterion", lambda M=M: (M["api_ms"]["p95"] <= 500, M["api_ms"]), "QA", module=mod)
    s.check(f"{tag}-PER-07", P, "API keeps the model in memory between requests", "median API time vs median prediction time", "API adds <= 10 ms", "QA criterion", lambda M=M: (M["api_ms"]["p50"] - M["predict_ms"]["p50"] <= 10, f"API {M['api_ms']['p50']} ms, prediction {M['predict_ms']['p50']} ms, model load {M['load_ms']['p50']} ms"), "QA", "Low", module=mod)
s.save()
