// Settings > 정보: QR for opening the saved GAS mobile web app on a phone (PC server only).
(function () {
  "use strict";

  function draw(canvas, text) {
    var qr = window.qrcode(0, "M");
    qr.addData(text);
    qr.make();
    var cnt = qr.getModuleCount();
    var scale = Math.max(4, Math.floor(200 / cnt));
    var margin = 12;
    var size = cnt * scale + margin * 2;
    canvas.width = size;
    canvas.height = size;
    var ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, size, size);
    ctx.fillStyle = "#111111";
    for (var r = 0; r < cnt; r++) {
      for (var c = 0; c < cnt; c++) {
        if (qr.isDark(r, c)) ctx.fillRect(margin + c * scale, margin + r * scale, scale, scale);
      }
    }
  }

  async function render() {
    var wrap = document.getElementById("setMobileQrWrap");
    var empty = document.getElementById("setMobileQrEmpty");
    if (!wrap || !empty) return;
    var url = "";
    try {
      var resp = await fetch("/api/settings", { cache: "no-store" });
      if (resp.ok) url = String((await resp.json()).mobile_web_app_url || "").trim();
    } catch (_) { /* offline: show the empty hint */ }
    var valid = /^https:\/\/script\.google\.com\//i.test(url); // only the GAS web app, never an arbitrary link
    if (valid && window.qrcode) {
      try {
        draw(document.getElementById("setMobileQrCanvas"), url);
        document.getElementById("setMobileQrUrl").textContent = url;
      } catch (_) { valid = false; }
    }
    wrap.hidden = !valid;
    empty.hidden = valid;
  }

  document.addEventListener("click", function (ev) {
    var tab = ev.target.closest && ev.target.closest('[data-tab="about"]');
    if (tab) render();
  });
  document.addEventListener("DOMContentLoaded", render);
})();
