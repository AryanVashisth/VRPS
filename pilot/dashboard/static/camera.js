// Disease page: guided leaf camera and photo preview (moved out of the old crop-health panel).
// The live photo check uses the same quality limits as the server (/api/health/quality*).
(function () {
  const $ = (id) => document.getElementById(id);
  async function api(path) {
    const res = await fetch(path);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `${res.status} ${res.statusText}`);
    return data;
  }

  const camBtn = $("camBtn"), dlg = $("camDialog");
  const CAM = { stream: null, timer: null, okRuns: 0, q: null, limits: null };
  const GUIDE = {
    blurred: "Hold still and tap the leaf to focus.", dark: "Too dark: move into daylight or out of the shadow.",
    bright: "Too bright: keep the sun behind you.", glare: "Glare on the leaf: tilt slightly so sunlight is not reflected.",
    far: "Move closer: one leaf should fill most of the frame.",
  };
  window.hxPhotoChosen = (file) => {
    let p = $("hxPreview");
    if (!p) {
      p = document.createElement("img");
      p.id = "hxPreview";
      p.className = "leaf-preview";
      p.alt = "Chosen leaf photo";
      $("imageRow").appendChild(p);
    }
    p.src = URL.createObjectURL(file);
  };

  camBtn?.addEventListener("click", async () => {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      alert("The live camera guide needs a secure page (http://127.0.0.1 on this computer). On a phone over Wi-Fi use the 'Phone camera' button instead; the photo is still checked after you take it.");
      return;
    }
    try {
      CAM.q = CAM.q || (await import("/api/health/quality.js"));
      CAM.limits = CAM.limits || (await api("/api/health/quality-limits")).limits;
      CAM.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1920 } }, audio: false });
    } catch (err) { alert(`Camera not available: ${err.message}`); return; }
    const v = $("camVideo");
    v.srcObject = CAM.stream;
    await v.play();
    dlg.showModal();
    CAM.okRuns = 0;
    CAM.timer = setInterval(checkFrame, 400);
  });

  function checkFrame() {
    const v = $("camVideo");
    if (!v.videoWidth) return;
    const ctx = $("camCanvas").getContext("2d", { willReadFrequently: true });
    ctx.drawImage(v, 0, 0, 224, 224);
    const px = ctx.getImageData(0, 0, 224, 224).data;
    const res = CAM.q.check(CAM.q.measure(px, 224, 224, 4), CAM.limits);
    CAM.okRuns = res.ok ? CAM.okRuns + 1 : 0;
    const g = $("camGuide");
    g.className = `cam-guide ${res.ok ? "ok" : "bad"}`;
    g.textContent = res.ok ? (CAM.okRuns >= 2 ? "Good photo – take it now" : "Hold still…") : res.problems.map((p) => GUIDE[p]).join(" ");
    $("camShoot").disabled = CAM.okRuns < 2;
  }

  function closeCam() {
    clearInterval(CAM.timer);
    CAM.stream?.getTracks().forEach((t) => t.stop());
    CAM.stream = null;
    if (dlg.open) dlg.close();
  }
  $("camClose")?.addEventListener("click", closeCam);
  dlg?.addEventListener("close", closeCam);
  $("camShoot")?.addEventListener("click", () => {
    const v = $("camVideo");
    const full = document.createElement("canvas");
    full.width = v.videoWidth;
    full.height = v.videoHeight;
    full.getContext("2d").drawImage(v, 0, 0);
    full.toBlob((blob) => {
      if (!blob) return;
      window.setLeafPhoto(new File([blob], `leaf-${Date.now()}.jpg`, { type: "image/jpeg" }));
      closeCam();
    }, "image/jpeg", 0.92);
  });
})();
