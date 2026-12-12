(function () {
  "use strict";

  var bundleCache = null;

  function readToken() {
    var m = document.querySelector('meta[name="2g-token"]');
    return m ? (m.getAttribute("content") || "") : "";
  }

  function showStatus(msg, isErr) {
    var el = document.getElementById("msStatusBanner");
    if (!el) return;
    if (!msg) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.className = "inline-banner " + (isErr ? "is-error" : "is-success");
    el.textContent = msg;
    el.hidden = false;
  }

  function postHeaders() {
    return {
      "Content-Type": "application/json",
      "X-2G-Token": readToken()
    };
  }

  async function copyText(txt, label) {
    try {
      await navigator.clipboard.writeText(String(txt || ""));
      showStatus(label + " 내용을 클립보드에 복사했습니다.", false);
    } catch (_) {
      showStatus("클립보드 복사 권한을 허용해 주세요.", true);
    }
  }

  async function loadBundle(rebuild) {
    var resp = await fetch("/api/mobile/setup-info" + (rebuild ? "?rebuild=1" : ""), { cache: "no-store" });
    var data = await resp.json().catch(function () { return {}; });
    if (!resp.ok || !data.ok) {
      showStatus(data.error || "모바일 설정 정보를 불러오지 못했습니다.", true);
      return;
    }
    bundleCache = data;
    var urlInput = document.getElementById("gasWebAppUrl");
    if (!urlInput.value && data.mobile_web_app_url) {
      urlInput.value = data.mobile_web_app_url;
      renderQr(urlInput.value);
    }
    document.getElementById("szCodeGs").textContent = Math.round((data.sizes["Code.gs"] || 0) / 1024) + "KB";
    document.getElementById("szIndexHtml").textContent = Math.round((data.sizes["Index.html"] || 0) / 1024) + "KB";
    document.getElementById("szManifest").textContent = (data.sizes["appsscript.json"] || 0) + "B";
    document.getElementById("msBundlePath").textContent = "보관함: " + (data.mailbox || "") + " · 묶음 폴더: " + (data.bundle_dir || "");
  }

  async function copySecretKind(kind, label) {
    var resp = await fetch("/api/mobile/copy-secret", {
      method: "POST",
      headers: postHeaders(),
      body: JSON.stringify({ kind: kind })
    });
    var data = await resp.json().catch(function () { return {}; });
    if (!resp.ok || !data.ok || !data.value) {
      showStatus(data.error || (label + " 복사에 실패했습니다."), true);
      return;
    }
    await copyText(data.value, label);
    data.value = "";
  }

  function drawQr(canvas, val) {
    var qr = window.qrcode(0, "M");
    qr.addData(val);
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
        if (qr.isDark(r, c)) {
          ctx.fillRect(margin + c * scale, margin + r * scale, scale, scale);
        }
      }
    }
  }

  function renderQr(urlText) {
    var val = String(urlText || "").trim();
    var wrap = document.getElementById("msQrWrap");
    var canvas = document.getElementById("msQrCanvas");
    var lbl = document.getElementById("msQrLabel");
    var openBtn = document.getElementById("openGasWebAppBtn");
    var validUrl = Boolean(val && /^https:\/\/script\.google\.com\//i.test(val));
    if (openBtn) {
      openBtn.disabled = !validUrl;
      openBtn.dataset.targetUrl = validUrl ? val : "";
    }
    if (!validUrl) {
      wrap.hidden = true;
      return;
    }
    try {
      drawQr(canvas, val);
      lbl.textContent = val;
      wrap.hidden = false;
    } catch (_) {
      wrap.hidden = true;
    }
  }

  var pairTimer = null;

  async function makePairQr(btn) {
    var wrap = document.getElementById("pairQrWrap");
    var timerEl = document.getElementById("pairQrTimer");
    btn.disabled = true;
    btn.textContent = "준비 중… (처음엔 1분쯤 걸려요)";
    showStatus("", false);
    try {
      var resp = await fetch("/api/mobile/pair-qr", { method: "POST", headers: postHeaders(), body: "{}" });
      var data = await resp.json().catch(function () { return {}; });
      if (!resp.ok || !data.ok || !/^https:\/\/script\.google\.com\//i.test(String(data.qr_url || ""))) {
        wrap.hidden = true;
        showStatus(data.error || "폰 연결 QR을 만들지 못했습니다.", true);
        return;
      }
      // The pairing URL lives only in this canvas: never printed as text, logged or copied.
      drawQr(document.getElementById("pairQrCanvas"), data.qr_url);
      data.qr_url = "";
      wrap.hidden = false;
      var left = Number(data.expires_sec) || 600;
      clearInterval(pairTimer);
      var tick = function () {
        if (left <= 0) {
          clearInterval(pairTimer);
          wrap.hidden = true;
          showStatus("QR이 만료됐어요. [폰 연결 QR 만들기]를 다시 눌러 주세요.", true);
          return;
        }
        timerEl.textContent = "핸드폰 카메라로 찍어 주세요 · " + Math.floor(left / 60) + "분 " + (left % 60) + "초 남음";
        left -= 1;
      };
      tick();
      pairTimer = setInterval(tick, 1000);
      showStatus("QR을 찍고 이 PC와 같은 구글 계정으로 로그인하면 연결됩니다.", false);
    } catch (_) {
      showStatus("CANA 서버와 통신하지 못했습니다.", true);
    } finally {
      btn.disabled = false;
      btn.textContent = "폰 연결 QR 만들기";
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".js-theme-toggle").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var cur = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
        document.documentElement.dataset.theme = cur;
        try { localStorage.setItem("2gtalk_theme", cur); } catch (_) {}
      });
    });

    var pairBtn = document.getElementById("pairQrBtn");
    pairBtn.addEventListener("click", function () { makePairQr(pairBtn); });

    document.getElementById("copyCodeGsBtn").addEventListener("click", async function () {
      await loadBundle(true); // always copy a freshly built bundle, never a stale page copy
      if (bundleCache) copyText(bundleCache.files["Code.gs"], "Code.gs");
    });
    document.getElementById("copyIndexHtmlBtn").addEventListener("click", async function () {
      await loadBundle(true); // always copy a freshly built bundle, never a stale page copy
      if (bundleCache) copyText(bundleCache.files["Index.html"], "Index.html");
    });
    document.getElementById("copyManifestBtn").addEventListener("click", async function () {
      await loadBundle(true); // always copy a freshly built bundle, never a stale page copy
      if (bundleCache) copyText(bundleCache.files["appsscript.json"], "appsscript.json");
    });
    document.getElementById("rebuildBundleBtn").addEventListener("click", function () {
      loadBundle(true).then(function () { showStatus("GAS 번들 파일을 최신 상태로 다시 빌드했습니다.", false); });
    });

    document.getElementById("copySecretBtn").addEventListener("click", function () {
      copySecretKind("secret", "SECRET");
    });
    document.getElementById("copyMobileKeyBtn").addEventListener("click", function () {
      copySecretKind("mobile_user_key", "MOBILE_USER_KEY");
    });
    document.getElementById("rotateMobileKeyBtn").addEventListener("click", async function () {
      var resp = await fetch("/api/mobile/rotate", {
        method: "POST",
        headers: postHeaders(),
        body: JSON.stringify({})
      });
      var data = await resp.json().catch(function () { return {}; });
      if (!resp.ok || !data.ok) {
        showStatus(data.error || "키 재발급에 실패했습니다.", true);
        return;
      }
      showStatus("새 MOBILE_USER_KEY를 발급했습니다. [MOBILE_USER_KEY 복사]를 눌러 폰 첫 화면에 다시 넣어 주세요.", false);
    });

    var urlInput = document.getElementById("gasWebAppUrl");
    urlInput.addEventListener("input", function () { renderQr(urlInput.value); });
    var openWebAppBtn = document.getElementById("openGasWebAppBtn");
    if (openWebAppBtn) {
      openWebAppBtn.addEventListener("click", function () {
        var target = openWebAppBtn.dataset.targetUrl || "";
        if (target) window.open(target, "_blank", "noopener,noreferrer");
      });
    }
    loadBundle(false);
  });
})();
