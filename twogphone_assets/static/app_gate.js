/* CANA 스플래시 · 첫 설정 마법사 · 로그인 · 설정(8탭) · 테마 전환 컨트롤러 */
(function () {
  "use strict";

  function chat() {
    return window.__2GTalkChat;
  }

  function showView(name) {
    const splash = document.getElementById("splash");
    const wizard = document.getElementById("wizardView");
    const login = document.getElementById("loginView");
    const app = document.getElementById("app");
    const settings = document.getElementById("settingsView");

    if (splash) splash.hidden = name !== "splash";
    if (wizard) wizard.hidden = name !== "wizard";
    if (login) login.hidden = name !== "login";
    if (app) app.hidden = name !== "chat";
    if (settings) settings.hidden = name !== "settings";

    if (name !== "chat" && chat()) {
      chat().stopChatPolling();
    }
  }

  function showBanner(el, msg, kind) {
    if (!el) return;
    if (!msg) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.className = "inline-banner" + (kind === "error" ? " is-error" : kind === "success" ? " is-success" : "");
    el.textContent = msg;
    el.hidden = false;
  }

  function resolveTheme(pref) {
    if (pref === "light" || pref === "dark") return pref;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function applyTheme(pref, persistServer) {
    const valid = pref === "light" || pref === "dark" || pref === "system" ? pref : "system";
    const resolved = resolveTheme(valid);
    const root = document.documentElement;
    root.dataset.themePref = valid;
    root.dataset.theme = resolved;
    chat().safeSetStorage("2gtalk_theme", valid);

    const fav = document.getElementById("app-favicon");
    if (fav) fav.setAttribute("href", resolved === "dark" ? "/static/icons/icon_dark.svg" : "/static/icons/icon_light.svg");
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", resolved === "dark" ? "#14181E" : "#1A73E8");

    document.querySelectorAll(".js-theme-icon").forEach((el) => {
      el.classList.toggle("ms-light_mode", resolved === "dark");
      el.classList.toggle("ms-dark_mode", resolved !== "dark");
    });

    if (persistServer && chat().state.token) {
      fetch("/api/prefs/theme", {
        method: "POST",
        headers: chat().buildPostHeaders(),
        body: JSON.stringify({ theme: valid }),
      }).catch(() => {});
    }
  }

  function applyFontSize(size) {
    const valid = size === "small" || size === "medium" || size === "large" ? size : "medium";
    document.documentElement.dataset.fontSize = valid;
    chat().safeSetStorage("2gtalk_font_size", valid);
  }

  const VOICE_SOUNDS = new Set(["tugitok_woman", "tugitok_baby", "tugitok_man", "tugitok_grandpa"]);
  let previewAudio = null;
  function playSynthSound(name, volPct) {
    if (!name || name === "silent") return;
    const vol = Math.max(0, Math.min(1, (Number(volPct ?? 80)) / 100));
    const url = name.startsWith("custom:")
      ? "/api/sounds/" + encodeURIComponent(name.slice(7))
      : VOICE_SOUNDS.has(name)
        ? `/static/sounds/voice/${encodeURIComponent(name)}.wav`
        : `/static/sounds/${encodeURIComponent(name)}.wav`;
    try {
      if (previewAudio) { previewAudio.pause(); previewAudio = null; }
      const audio = new Audio(url);
      audio.volume = vol;
      previewAudio = audio;
      audio.play().catch(() => {});
      return;
    } catch (_) {}
  }

  let cachedCustomSounds = [];
  const BUILTIN_SOUNDS = [
    ["tugitok", "투-지-톡 멜로디 (기본)"],
    ["tugitok_woman", "투지톡! (성인 여자)"],
    ["tugitok_baby", "투지톡! (아기톤)"],
    ["tugitok_man", "투지톡! (성인 남자)"],
    ["tugitok_grandpa", "투지톡! (할아버지)"],
    ["tugitok", "투-지-톡 멜로디"],
    ["dingdong", "2G 문자 띵동"],
    ["pager", "옛날 삐삐"],
    ["coin", "8비트 코인"],
    ["chime", "부드러운 차임"],
    ["pop", "짧은 팝"],
    ["alarm", "긴급 경보"],
    ["silent", "무음"],
  ];

  function populateSoundSelect(sel, includeDefault, selectedVal) {
    if (!sel) return;
    sel.textContent = "";
    if (includeDefault) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "기본 설정 따름";
      sel.appendChild(opt);
    }
    BUILTIN_SOUNDS.forEach(([id, label]) => {
      const opt = document.createElement("option");
      opt.value = id;
      opt.textContent = label;
      sel.appendChild(opt);
    });
    cachedCustomSounds.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.id;
      opt.textContent = "내 소리: " + c.name;
      sel.appendChild(opt);
    });
    if (selectedVal !== undefined) sel.value = selectedVal;
  }

  function renderSoundOverrides(overrides) {
    const box = document.getElementById("setSoundOverrides");
    if (!box) return;
    box.textContent = "";
    const targets = [{ id: "group", label: "2G 단톡방 (전체)" }];
    (settingsAgents || []).forEach((a) => {
      targets.push({ id: a.id, label: `${a.name} (${a.id})` });
    });
    targets.forEach((t) => {
      const row = document.createElement("div");
      row.className = "sound-override-row";
      const sp = document.createElement("span");
      sp.textContent = t.label;
      const sel = document.createElement("select");
      sel.dataset.overrideTarget = t.id;
      populateSoundSelect(sel, true, (overrides && overrides[t.id]) || "");
      row.appendChild(sp);
      row.appendChild(sel);
      box.appendChild(row);
    });
  }

  function updateBrowserNotifyBadge() {
    const el = document.getElementById("setBrowserNotifyState");
    if (!el) return;
    if (!("Notification" in window)) {
      el.textContent = "이 브라우저는 Notification API를 지원하지 않습니다.";
      return;
    }
    const map = { granted: "허용됨", denied: "차단됨 (브라우저 설정에서 해제)", default: "요청 전" };
    el.textContent = "현재 상태: " + (map[Notification.permission] || Notification.permission);
  }

  function _fallbackSynthUnused() {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    try {
      const ctx = new AudioCtx();
      const gainVal = Math.max(0.02, Math.min(0.45, ((Number(volPct) || 80) / 100) * 0.3));
      const patterns = {
        dingdong: [[784, 0, 0.14], [1046.5, 0.15, 0.24]],
        pager: [[1318, 0, 0.08], [1318, 0.12, 0.08], [1318, 0.24, 0.08]],
        coin: [[987.8, 0, 0.08], [1318.5, 0.08, 0.22]],
        chime: [[523.25, 0, 0.15], [659.25, 0.09, 0.18], [783.99, 0.18, 0.28]],
        pop: [[440, 0, 0.07]],
        alarm: [[880, 0, 0.12], [660, 0.14, 0.12], [880, 0.28, 0.14]],
      };
      const seq = patterns[name] || patterns.chime;
      seq.forEach(([freq, start, dur]) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = name === "coin" || name === "pager" ? "square" : "sine";
        osc.frequency.setValueAtTime(freq, ctx.currentTime + start);
        gain.gain.setValueAtTime(gainVal, ctx.currentTime + start);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + start + dur);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(ctx.currentTime + start);
        osc.stop(ctx.currentTime + start + dur + 0.02);
      });
    } catch (_) {}
  }

  /* ── 첫 설정 마법사 ── */
  const wizState = {
    step: 1,
    mbMode: "drive",
    mbTested: false,
    agents: [
      { id: "claude", name: "클로드", engine: "총괄" },
      { id: "codex", name: "코덱스", engine: "구현" },
      { id: "gemini", name: "제미나이", engine: "검수" },
    ],
  };

  function renderAgentEditor(containerEl, list, onChange, withIcons = false) {
    containerEl.textContent = "";
    if (!list.length) {
      const empty = document.createElement("p");
      empty.className = "step-lead";
      empty.textContent = "추가된 AI가 없습니다. 아래 입력칸에서 최소 1명의 AI를 추가해 주세요.";
      containerEl.appendChild(empty);
      return;
    }
    list.forEach((ag, idx) => {
      const row = document.createElement("div");
      row.className = "agent-editor-item";
      if (withIcons) {
        const pick = document.createElement("button");
        pick.type = "button";
        pick.className = "btn-secondary settings-avatar";
        bindAvatar(pick, avatarChanges[ag.id] || savedAvatars[ag.id], ag.name, (item) => {
          avatarChanges[ag.id] = item.value;
        });
        row.appendChild(pick);
      }
      const meta = document.createElement("div");
      meta.className = "agent-editor-meta";
      const strong = document.createElement("strong");
      strong.textContent = ag.name + (ag.engine ? ` (${ag.engine})` : "");
      const sub = document.createElement("span");
      sub.textContent = "id: " + ag.id;
      meta.appendChild(strong);
      meta.appendChild(sub);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn-danger-ghost";
      delBtn.setAttribute("aria-label", `${ag.name} 삭제`);
      const icon = document.createElement("span");
      icon.className = "ms-icon ms-delete";
      icon.setAttribute("aria-hidden", "true");
      delBtn.appendChild(icon);
      delBtn.addEventListener("click", () => {
        const actions = document.createElement("div");
        actions.className = "agent-confirm";
        const cancel = document.createElement("button");
        cancel.type = "button";
        cancel.className = "btn-secondary";
        cancel.textContent = "취소";
        cancel.onclick = () => {
          actions.replaceWith(delBtn);
          delBtn.focus();
        };
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "btn-danger-ghost";
        remove.textContent = "삭제";
        remove.onclick = () => {
          if (withIcons) delete avatarChanges[ag.id];
          list.splice(idx, 1);
          onChange();
        };
        actions.append(ag.name + " 삭제할까요?", cancel, remove);
        delBtn.replaceWith(actions);
        cancel.focus();
      });

      row.appendChild(meta);
      row.appendChild(delBtn);
      containerEl.appendChild(row);
    });
  }

  function renderWizardAgents() {
    const listEl = document.getElementById("wizAgentsList");
    renderAgentEditor(listEl, wizState.agents, renderWizardAgents);
  }

  function renderWizardStep() {
    const step = wizState.step;
    document.querySelectorAll("#wizardStepsBar li").forEach((li) => {
      const n = Number(li.dataset.step);
      li.classList.toggle("is-active", n === step);
      li.classList.toggle("is-done", n < step);
    });
    document.querySelectorAll(".wizard-step-pane").forEach((pane) => {
      pane.hidden = Number(pane.dataset.pane) !== step;
    });
    document.getElementById("wizPrevBtn").hidden = step <= 1;
    document.getElementById("wizNextBtn").hidden = step >= 6;
    document.getElementById("wizCompleteBtn").hidden = step !== 6;
    showBanner(document.getElementById("wizardStatusBanner"), "", "");

    if (step === 6) {
      const dl = document.getElementById("wizSummaryList");
      dl.textContent = "";
      const selOpt = document.getElementById("wizSoundSelect").selectedOptions[0];
      const items = [
        ["표시 이름", document.getElementById("wizUserName").value.trim() || "사용자"],
        ["보관함 경로", document.getElementById("wizMailbox").value.trim() || "미지정"],
        ["대화할 AI", wizState.agents.map((a) => `${a.name}(${a.id})`).join(", ")],
        ["기본 알림음", selOpt ? selOpt.textContent : "부드러운 차임"],
      ];
      items.forEach(([k, v]) => {
        const dt = document.createElement("dt");
        dt.textContent = k;
        const dd = document.createElement("dd");
        dd.textContent = v;
        dl.appendChild(dt);
        dl.appendChild(dd);
      });
    }
  }

  async function saveWizardProgress(stepOverride) {
    const pw = document.getElementById("wizPassword").value;
    const body = {
      wizard_step: stepOverride || wizState.step,
      user_name: document.getElementById("wizUserName").value.trim() || "사용자",
      agents: wizState.agents,
      theme: document.documentElement.dataset.themePref || "system",
      notifications: {
        sound: document.getElementById("wizSoundSelect").value,
        enabled: typeof Notification !== "undefined" && Notification.permission === "granted",
      },
    };
    if (pw) body.password = pw;
    const mb = document.getElementById("wizMailbox").value.trim();
    if (mb && wizState.mbTested) body.mailbox = mb;
    const sec = document.getElementById("wizSecret").value.trim();
    if (sec) body.secret = sec;

    const resp = await fetch("/api/setup/save", {
      method: "POST",
      headers: chat().buildPostHeaders(),
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || "저장 실패");
  }

  async function openWizard(initialStep) {
    showView("wizard");
    try {
      const resp = await fetch("/api/setup/state", { cache: "no-store" });
      if (resp.ok) {
        const s = await resp.json();
        document.getElementById("wizUserName").value = s.user_name || "사용자";
        if (s.mailbox) {
          document.getElementById("wizMailbox").value = s.mailbox;
          wizState.mbTested = true;
        }
        if (Array.isArray(s.agents) && s.agents.length) {
          wizState.agents = s.agents;
        }
        if (s.notifications && s.notifications.sound) {
          document.getElementById("wizSoundSelect").value = s.notifications.sound;
        }
        wizState.step = initialStep || Math.min(6, Math.max(1, Number(s.wizard_step) || 1));
      }
    } catch (_) {}
    if (initialStep) wizState.step = initialStep;
    renderWizardAgents();
    renderWizardStep();
  }

  /* ── 설정 화면 (8개 탭) ── */
  let settingsAgents = [];
  let savedAvatars, avatarChanges, profileAvatar, newAvatar;
  const iconChoices = new Map();

  function iconThumb(item) {
    const img = document.createElement("img");
    img.className = "icon-choice-thumb" + (item.mono ? " is-mono-brand" : "");
    img.alt = "";
    img.src = "/static/icons/" + item.file;
    return img;
  }

  function bindAvatar(button, value, owner, onPick) {
    const item = iconChoices.get(value);
    const label = item ? item.name : value?.startsWith("custom:") ? "업로드한 이미지" : "아이콘 선택";
    button.replaceChildren();
    if (item) button.append(iconThumb(item));
    else if (value?.startsWith("custom:")) {
      const img = document.createElement("img");
      img.src = "/api/avatars/" + encodeURIComponent(value.slice(7));
      img.alt = "";
      img.className = "icon-choice-thumb";
      button.append(img);
    }
    if (button.id) button.append(label + " ▾");
    else if (!button.childElementCount) button.textContent = Array.from(owner)[0] || "+";
    button.title = owner + " 아이콘 변경 · " + label;
    button.setAttribute("aria-label", button.title);
    button.setAttribute("aria-haspopup", "dialog");
    button.onclick = () => {
      const dialog = document.getElementById("settingsIcons");
      const grid = dialog.querySelector(".icon-picker-grid");
      const fill = (other) => {
        document.getElementById("settingsIconTitle").textContent = other ? "기타 아이콘" : "아이콘 선택";
        grid.replaceChildren();
        for (const choice of iconChoices.values()) {
          if (choice.value.startsWith("mascot:") !== other) continue;
          const card = document.createElement("button");
          card.type = "button";
          card.className = "icon-choice-card";
          card.classList.toggle("is-selected", value === choice.value);
          card.setAttribute("aria-pressed", String(value === choice.value));
          const name = document.createElement("span");
          name.className = "icon-choice-name";
          name.textContent = choice.name;
          card.append(iconThumb(choice), name);
          card.onclick = () => {
            dialog.close();
            bindAvatar(button, choice.value, owner, onPick);
            onPick(choice);
          };
          grid.append(card);
        }
        const more = document.createElement("button");
        more.type = "button";
        more.className = "icon-choice-card";
        more.textContent = other ? "← 브랜드" : "기타";
        more.onclick = () => fill(!other);
        grid.append(more);
        grid.scrollTop = 0;
        if (dialog.open) grid.firstElementChild.focus();
      };
      fill(false);
      dialog.showModal();
    };
  }

  function resetNewAgent() {
    const id = document.getElementById("setNewAgentId");
    const name = document.getElementById("setNewAgentName");
    const engine = document.getElementById("setNewAgentEngine");
    id.value = name.value = engine.value = document.getElementById("setNewAgentRole").value = "";
    engine.hidden = true;
    newAvatar = null;
    bindAvatar(document.getElementById("setNewAgentIcon"), null, "새 AI", (item) => {
      const previous = iconChoices.get(newAvatar);
      newAvatar = item.value;
      const brand = item.value.startsWith("brand:");
      if (!id.value || id.value === previous?.id) id.value = brand ? item.id : "";
      if (!name.value || name.value === previous?.name) name.value = brand ? item.name : "";
      if (!brand) name.focus();
    });
  }

  function renderSettingsAgents() {
    const agContainer = document.getElementById("setAgentsList");
    renderAgentEditor(agContainer, settingsAgents, renderSettingsAgents, true);
  }

  function renderSessionsList(rows) {
    const box = document.getElementById("sessionsList");
    box.textContent = "";
    if (!rows.length) {
      const p = document.createElement("p");
      p.className = "step-lead";
      p.textContent = "활성 로그인 세션이 없습니다.";
      box.appendChild(p);
      return;
    }
    rows.forEach((r) => {
      const row = document.createElement("div");
      row.className = "session-row";
      const info = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = (r.label || "브라우저") + (r.current ? " (현재 기기)" : "");
      const meta = document.createElement("div");
      meta.className = "field-help";
      meta.style.margin = "2px 0 0";
      meta.textContent = `시작: ${r.created_at} · 최근: ${r.last_seen}${r.remember ? " · 30일 기억" : ""}`;
      info.appendChild(title);
      info.appendChild(meta);
      row.appendChild(info);

      if (!r.current) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn-danger-ghost";
        btn.textContent = "로그아웃";
        btn.addEventListener("click", async () => {
          await fetch("/api/auth/sessions/revoke", {
            method: "POST",
            headers: chat().buildPostHeaders(),
            body: JSON.stringify({ session_id: r.id }),
          });
          openSettings("security");
        });
        row.appendChild(btn);
      }
      box.appendChild(row);
    });
  }

  function switchSettingsTab(tabName) {
    document.querySelectorAll(".settings-tab").forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll(".settings-pane").forEach((pane) => {
      pane.hidden = pane.dataset.tabPane !== tabName;
    });
  }

  async function openSettings(initialTab) {
    showView("settings");
    resetNewAgent();
    document.getElementById("setMailboxResult").hidden = true;
    const content = document.querySelector(".settings-content");
    content.inert = true;
    const alertEl = document.getElementById("settingsAlert");
    showBanner(alertEl, "", "");
    try {
      const [setResp, sessResp, catalog] = await Promise.all([
        fetch("/api/settings", { cache: "no-store" }),
        fetch("/api/auth/sessions", { cache: "no-store" }),
        fetch("/static/icons/index.json").then((r) => r.json()).catch(() => null),
      ]);
      if (setResp.status === 401) {
        showView("login");
        return;
      }
      const s = await setResp.json();
      if (catalog) {
        for (const group of ["brands", "mascots", "symbols"]) {
          for (const item of catalog[group] || []) {
            const value = (group === "brands" ? "brand:" : "mascot:") + item.id;
            iconChoices.set(value, { ...item, value });
          }
        }
      }
      if (!iconChoices.size) showBanner(alertEl, "아이콘 목록을 불러오지 못했습니다.", "error");
      savedAvatars = Object.assign(Object.create(null), s.avatars);
      avatarChanges = Object.create(null);
      profileAvatar = undefined;
      bindAvatar(document.getElementById("setProfileIcon"), savedAvatars.boss, "내 프로필", (item) => {
        profileAvatar = item.value;
      });
      document.getElementById("setUserName").value = s.user_name || "사용자";
      settingsAgents = Array.isArray(s.agents) ? s.agents.slice() : [];
      renderSettingsAgents();

      const n = s.notifications || {};
      try {
        const sndRes = await fetch("/api/sounds", { cache: "no-store" });
        if (sndRes.ok) {
          const sndJson = await sndRes.json();
          cachedCustomSounds = Array.isArray(sndJson.custom) ? sndJson.custom : [];
        }
      } catch (_) {}
      populateSoundSelect(document.getElementById("setNotifySound"), false, n.sound || "tugitok");
      populateSoundSelect(document.getElementById("setUrgentSound"), false, n.urgent_sound || "alarm");
      document.getElementById("setNotifyEnabled").checked = Boolean(n.enabled);
      document.getElementById("setNotifyVolume").value = Number(n.volume ?? 80);
      document.getElementById("setNotifyVolLabel").textContent = String(n.volume ?? 80);
      document.getElementById("setDndEnabled").checked = Boolean(n.dnd_enabled);
      document.getElementById("setDndStart").value = n.dnd_start || "23:00";
      document.getElementById("setDndEnd").value = n.dnd_end || "07:00";
      const dndAllowEl = document.getElementById("setDndAllowUrgent");
      if (dndAllowEl) dndAllowEl.checked = n.dnd_allow_urgent !== false;
      renderSoundOverrides(n.overrides || {});
      updateBrowserNotifyBadge();

      const att = s.attachments || {};
      document.getElementById("setAttachMaxMb").value = Number(att.max_mb ?? 25);
      document.getElementById("setAttachMaxFiles").value = Number(att.max_files ?? 5);

      document.getElementById("setMailboxPath").value = s.mailbox || "";
      const mbBadge = document.getElementById("setMailboxBadge");
      mbBadge.textContent = s.mailbox_connected ? "연결됨" : "경로 없음";
      mbBadge.className = "status-chip " + (s.mailbox_connected ? "is-ok" : "is-err");

      const disp = s.display || {};
      document.getElementById("setThemeSelect").value = disp.theme || "system";
      document.getElementById("setFontSizeSelect").value = disp.font_size || "medium";
      document.getElementById("setDefaultDeviceSelect").value = disp.default_device || "desktop";

      const sec = s.security || {};
      document.getElementById("secAuthEnabled").checked = Boolean(sec.auth_enabled ?? true);
      document.getElementById("secAuthEnabled").disabled = Boolean(sec.remote_or_https);
      document.getElementById("aboutVersion").textContent = s.version || "0.1.0";

      if (sessResp.ok) {
        const sessData = await sessResp.json();
        renderSessionsList(sessData.sessions || []);
      }
      content.inert = false;
    } catch (_) {
      showBanner(alertEl, "설정을 불러오지 못했습니다.", "error");
    }
    if (initialTab) switchSettingsTab(initialTab);
  }

  async function saveSettingsTab(tab, payload) {
    const alertEl = document.getElementById("settingsAlert");
    const resp = await fetch("/api/settings", {
      method: "POST",
      headers: chat().buildPostHeaders(),
      body: JSON.stringify(Object.assign({ tab }, payload)),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      showBanner(alertEl, data.error || "저장에 실패했습니다.", "error");
      return false;
    }
    showBanner(alertEl, "설정을 저장했습니다.", "success");
    return data;
  }

  async function enterChat() {
    showView("chat");
    await chat().startChatScreen();
  }

  function bindGateEvents() {
    document.querySelectorAll(".js-theme-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cur = document.documentElement.dataset.theme || "light";
        applyTheme(cur === "dark" ? "light" : "dark", true);
      });
    });

    if (window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      const onMedia = () => {
        if ((document.documentElement.dataset.themePref || "system") === "system") {
          applyTheme("system", false);
        }
      };
      if (mq.addEventListener) mq.addEventListener("change", onMedia);
    }

    document.getElementById("splashRetryBtn").addEventListener("click", () => {
      document.getElementById("splashOfflineHelp").hidden = true;
      document.getElementById("splashLoading").hidden = false;
      bootApp();
    });

    document.querySelectorAll(".choice-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".choice-pill").forEach((b) => b.classList.remove("is-selected"));
        btn.classList.add("is-selected");
        wizState.mbMode = btn.dataset.mbMode;
      });
    });

    document.getElementById("wizTestMailboxBtn").addEventListener("click", async () => {
      const mb = document.getElementById("wizMailbox").value.trim();
      const box = document.getElementById("wizMailboxResult");
      const resp = await fetch("/api/setup/test-mailbox", {
        method: "POST",
        headers: chat().buildPostHeaders(),
        body: JSON.stringify({ mailbox: mb }),
      });
      const data = await resp.json().catch(() => ({}));
      wizState.mbTested = Boolean(resp.ok && data.ok);
      if (data.mailbox) document.getElementById("wizMailbox").value = data.mailbox;
      box.textContent = data.message || (wizState.mbTested ? "시험 통과" : "쓰기 시험 실패");
      box.className = "probe-result " + (wizState.mbTested ? "is-ok" : "is-err");
      box.hidden = false;
    });

    document.getElementById("wizAddAgentBtn").addEventListener("click", () => {
      const idEl = document.getElementById("wizNewAgentId");
      const nameEl = document.getElementById("wizNewAgentName");
      const engEl = document.getElementById("wizNewAgentEngine");
      const id = idEl.value.trim().toLowerCase().replace(/[^a-z0-9_.-]+/g, "-");
      const name = nameEl.value.trim() || id;
      if (!id) return;
      if (!wizState.agents.some((a) => a.id === id)) {
        wizState.agents.push({ id, name, engine: engEl.value.trim() });
      }
      idEl.value = "";
      nameEl.value = "";
      engEl.value = "";
      renderWizardAgents();
    });

    document.getElementById("wizPreviewSoundBtn").addEventListener("click", () => {
      playSynthSound(document.getElementById("wizSoundSelect").value, 80);
    });

    document.getElementById("wizEnableNotifyBtn").addEventListener("click", async () => {
      const st = document.getElementById("wizNotifyStatusText");
      if (!("Notification" in window)) {
        st.textContent = "이 브라우저는 데스크탑 알림을 지원하지 않습니다.";
        return;
      }
      const perm = await Notification.requestPermission();
      st.textContent = perm === "granted" ? "브라우저 알림이 켜졌습니다." : "알림 권한이 허용되지 않았습니다.";
    });

    document.getElementById("wizPrevBtn").addEventListener("click", () => {
      if (wizState.step > 1) {
        wizState.step -= 1;
        renderWizardStep();
      }
    });

    document.getElementById("wizNextBtn").addEventListener("click", async () => {
      const banner = document.getElementById("wizardStatusBanner");
      if (wizState.step === 2) {
        const pw1 = document.getElementById("wizPassword").value;
        const pw2 = document.getElementById("wizPasswordConfirm").value;
        if (pw1.length < 4) {
          showBanner(banner, "비밀번호(또는 PIN)를 4자 이상 입력해 주세요.", "error");
          return;
        }
        if (pw1 !== pw2) {
          showBanner(banner, "비밀번호 확인이 일치하지 않습니다.", "error");
          return;
        }
      }
      if (wizState.step === 3) {
        const mb = document.getElementById("wizMailbox").value.trim();
        if (!mb || !wizState.mbTested) {
          showBanner(banner, "보관함 경로를 입력하고 '쓰기 시험'을 통과해 주세요.", "error");
          return;
        }
      }
      if (wizState.step === 4 && !wizState.agents.length) {
        showBanner(banner, "최소 1명의 AI를 추가해 주세요.", "error");
        return;
      }
      try {
        await saveWizardProgress(wizState.step + 1);
        wizState.step += 1;
        renderWizardStep();
      } catch (err) {
        showBanner(banner, err.message, "error");
      }
    });

    document.getElementById("wizCompleteBtn").addEventListener("click", async () => {
      const banner = document.getElementById("wizardStatusBanner");
      try {
        const pw = document.getElementById("wizPassword").value;
        const body = {
          user_name: document.getElementById("wizUserName").value.trim() || "사용자",
          mailbox: document.getElementById("wizMailbox").value.trim(),
          secret: document.getElementById("wizSecret").value.trim(),
          agents: wizState.agents,
          theme: document.documentElement.dataset.themePref || "system",
          notifications: {
            sound: document.getElementById("wizSoundSelect").value,
            enabled: typeof Notification !== "undefined" && Notification.permission === "granted",
          },
        };
        if (pw) body.password = pw;
        const resp = await fetch("/api/setup/complete", {
          method: "POST",
          headers: chat().buildPostHeaders(),
          body: JSON.stringify(body),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(data.error || "완료 처리 실패");
        chat().state.userName = body.user_name;
        history.replaceState(null, "", "/");
        await enterChat();
      } catch (err) {
        showBanner(banner, err.message, "error");
      }
    });

    document.getElementById("toggleLoginPwBtn").addEventListener("click", () => {
      const inp = document.getElementById("loginPassword");
      const icon = document.querySelector("#toggleLoginPwBtn .ms-icon");
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      icon.classList.toggle("ms-visibility", !show);
      icon.classList.toggle("ms-visibility_off", show);
    });

    document.getElementById("loginForm").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const alertEl = document.getElementById("loginAlert");
      const pw = document.getElementById("loginPassword").value;
      const remember = document.getElementById("loginRemember").checked;
      const btn = document.getElementById("loginSubmitBtn");
      btn.disabled = true;
      try {
        const resp = await fetch("/api/auth/login", {
          method: "POST",
          headers: chat().buildPostHeaders(),
          body: JSON.stringify({ password: pw, remember }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          showBanner(alertEl, data.error || "로그인에 실패했습니다.", "error");
          return;
        }
        document.getElementById("loginPassword").value = "";
        showBanner(alertEl, "", "");
        history.replaceState(null, "", "/");
        await enterChat();
      } catch (_) {
        showBanner(alertEl, "서버와 통신하지 못했습니다.", "error");
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("openSettingsBtn").addEventListener("click", () => openSettings("profile"));
    document.getElementById("settingsIconClose").onclick = () => document.getElementById("settingsIcons").close();
    document.querySelectorAll(".settings-pane").forEach((pane) => {
      const back = document.createElement("button");
      back.type = "button";
      back.className = "settings-exit";
      back.dataset.settingsExit = "";
      back.textContent = "← 설정 나가기";
      pane.querySelector("h2").append(back);
    });
    document.querySelectorAll("#settingsBackBtn, [data-settings-exit]").forEach((btn) => {
      btn.title = "저장하지 않은 변경을 버리고 채팅으로 돌아가기";
      btn.addEventListener("click", () => {
        document.querySelectorAll("#settingsView input[type=password]").forEach((el) => { el.value = ""; });
        enterChat();
      });
    });
    document.getElementById("logoutBtn").addEventListener("click", async () => {
      await fetch("/api/auth/logout", { method: "POST", headers: chat().buildPostHeaders(), body: "{}" }).catch(() => {});
      showView("login");
    });

    document.querySelectorAll(".settings-tab").forEach((btn) => {
      btn.addEventListener("click", () => switchSettingsTab(btn.dataset.tab));
    });

    document.getElementById("saveProfileBtn").addEventListener("click", async () => {
      const res = await saveSettingsTab("profile", {
        user_name: document.getElementById("setUserName").value, avatar: profileAvatar,
      });
      if (res) {
        chat().state.userName = res.user_name;
        chat().state.avatars = res.avatars;
      }
    });

    document.getElementById("setNewAgentRole").addEventListener("change", (ev) => {
      const custom = document.getElementById("setNewAgentEngine");
      custom.hidden = ev.target.value !== "__custom";
      if (!custom.hidden) custom.focus();
    });

    document.getElementById("setAddAgentBtn").addEventListener("click", () => {
      const idEl = document.getElementById("setNewAgentId");
      const nameEl = document.getElementById("setNewAgentName");
      const engEl = document.getElementById("setNewAgentEngine");
      const id = idEl.value.trim().toLowerCase().replace(/[^a-z0-9_.-]+/g, "-").replace(/^-+|-+$/g, "");
      const name = nameEl.value.trim() || id;
      const alert = document.getElementById("settingsAlert");
      if (!id || ["group", "boss", "all", "user", "system"].includes(id) || settingsAgents.some((a) => a.id === id)) {
        showBanner(alert, "사용 가능한 새 AI ID를 입력하세요.", "error");
        idEl.focus();
        return;
      }
      if (newAvatar?.startsWith("mascot:") && !nameEl.value.trim()) {
        showBanner(alert, "기타 아이콘을 사용할 AI 이름을 입력하세요.", "error");
        nameEl.focus();
        return;
      }
      showBanner(alert, "", "");
      const role = document.getElementById("setNewAgentRole").value;
      settingsAgents.push({ id, name, engine: role === "__custom" ? engEl.value.trim() : role });
      avatarChanges[id] = newAvatar || "badge";
      resetNewAgent();
      renderSettingsAgents();
    });

    document.getElementById("saveAgentsBtn").addEventListener("click", async () => {
      const res = await saveSettingsTab("agents", { agents: settingsAgents, avatars: avatarChanges });
      if (res) chat().state.avatars = res.avatars;
    });

    document.getElementById("setNotifyVolume").addEventListener("input", (ev) => {
      document.getElementById("setNotifyVolLabel").textContent = ev.target.value;
    });
    document.getElementById("setPreviewSoundBtn").addEventListener("click", () => {
      playSynthSound(document.getElementById("setNotifySound").value, document.getElementById("setNotifyVolume").value);
    });
    const prevUrgentBtn = document.getElementById("setPreviewUrgentBtn");
    if (prevUrgentBtn) {
      prevUrgentBtn.addEventListener("click", () => {
        playSynthSound(document.getElementById("setUrgentSound").value, document.getElementById("setNotifyVolume").value);
      });
    }
    const sndUpBtn = document.getElementById("setSoundUploadBtn");
    const sndUpIn = document.getElementById("setSoundUploadInput");
    const sndUpMsg = document.getElementById("setSoundUploadMsg");
    if (sndUpBtn && sndUpIn) {
      sndUpBtn.addEventListener("click", () => { sndUpIn.value = ""; sndUpIn.click(); });
      sndUpIn.addEventListener("change", () => {
        const file = sndUpIn.files && sndUpIn.files[0];
        if (!file) return;
        if (file.size > 1024 * 1024) {
          if (sndUpMsg) sndUpMsg.textContent = "1MB 이하 파일만 올릴 수 있습니다.";
          return;
        }
        const reader = new FileReader();
        reader.onload = async () => {
          const resp = await fetch("/api/sounds/upload", {
            method: "POST",
            headers: chat().buildPostHeaders(),
            body: JSON.stringify({ filename: file.name, data_base64: String(reader.result || "") }),
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.ok) {
            if (sndUpMsg) sndUpMsg.textContent = data.error || "올리기 실패";
            return;
          }
          cachedCustomSounds.push({ id: data.id, name: data.name, file: data.url });
          populateSoundSelect(document.getElementById("setNotifySound"), false, data.id);
          populateSoundSelect(document.getElementById("setUrgentSound"), false, document.getElementById("setUrgentSound").value);
          renderSoundOverrides({});
          if (sndUpMsg) sndUpMsg.textContent = data.warning || "올리기 완료! 기본 알림음으로 선택했습니다.";
        };
        reader.readAsDataURL(file);
      });
    }
    const brNotifyBtn = document.getElementById("setBrowserNotifyBtn");
    if (brNotifyBtn) {
      brNotifyBtn.addEventListener("click", async () => {
        if (!("Notification" in window)) return;
        try { await Notification.requestPermission(); } catch (_) {}
        updateBrowserNotifyBadge();
      });
    }
    document.getElementById("saveNotifyBtn").addEventListener("click", async () => {
      const overrides = {};
      document.querySelectorAll("#setSoundOverrides select[data-override-target]").forEach((sel) => {
        if (sel.value) overrides[sel.dataset.overrideTarget] = sel.value;
      });
      const payload = {
        enabled: document.getElementById("setNotifyEnabled").checked,
        sound: document.getElementById("setNotifySound").value,
        urgent_sound: document.getElementById("setUrgentSound").value,
        volume: Number(document.getElementById("setNotifyVolume").value),
        dnd_enabled: document.getElementById("setDndEnabled").checked,
        dnd_start: document.getElementById("setDndStart").value,
        dnd_end: document.getElementById("setDndEnd").value,
        dnd_allow_urgent: document.getElementById("setDndAllowUrgent") ? document.getElementById("setDndAllowUrgent").checked : true,
        browser_notify: ("Notification" in window) && Notification.permission === "granted",
        overrides,
      };
      const res = await saveSettingsTab("notifications", { notifications: payload });
      if (res && res.notifications) {
        chat().state.notifications = res.notifications;
      }
    });

    document.getElementById("saveAttachBtn").addEventListener("click", async () => {
      await saveSettingsTab("attachments", {
        attachments: {
          max_mb: Number(document.getElementById("setAttachMaxMb").value),
          max_files: Number(document.getElementById("setAttachMaxFiles").value),
        },
      });
    });

    document.getElementById("setTestMailboxBtn").addEventListener("click", async () => {
      const box = document.getElementById("setMailboxResult");
      const resp = await fetch("/api/setup/test-mailbox", {
        method: "POST",
        headers: chat().buildPostHeaders(),
        body: JSON.stringify({ mailbox: document.getElementById("setMailboxPath").value }),
      });
      const data = await resp.json().catch(() => ({}));
      box.textContent = data.message || "시험 실패";
      box.className = "probe-result " + (resp.ok ? "is-ok" : "is-err");
      box.hidden = false;
    });

    document.getElementById("saveMailboxBtn").addEventListener("click", async () => {
      const res = await saveSettingsTab("mailbox", { mailbox: document.getElementById("setMailboxPath").value });
      if (res) {
        document.getElementById("setMailboxPath").value = res.mailbox;
        const badgeEl = document.getElementById("setMailboxBadge");
        badgeEl.textContent = "연결됨";
        badgeEl.className = "status-chip is-ok";
      }
    });

    document.getElementById("saveDisplayBtn").addEventListener("click", async () => {
      const theme = document.getElementById("setThemeSelect").value;
      const fontSize = document.getElementById("setFontSizeSelect").value;
      const defDev = document.getElementById("setDefaultDeviceSelect").value;
      const res = await saveSettingsTab("display", {
        display: { theme, font_size: fontSize, default_device: defDev },
      });
      if (res) {
        applyTheme(theme, false);
        applyFontSize(fontSize);
        chat().safeSetStorage(chat().deviceStorageKey, defDev);
      }
    });

    document.getElementById("changePwBtn").addEventListener("click", async () => {
      const alertEl = document.getElementById("settingsAlert");
      const resp = await fetch("/api/auth/password", {
        method: "POST",
        headers: chat().buildPostHeaders(),
        body: JSON.stringify({
          current_password: document.getElementById("secCurrentPw").value,
          new_password: document.getElementById("secNewPw").value,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        showBanner(alertEl, data.error || "비밀번호 변경 실패", "error");
        return;
      }
      document.getElementById("secCurrentPw").value = "";
      document.getElementById("secNewPw").value = "";
      showBanner(alertEl, "비밀번호를 변경했습니다.", "success");
      openSettings("security");
    });

    document.getElementById("saveSecurityToggleBtn").addEventListener("click", async () => {
      const enabled = document.getElementById("secAuthEnabled").checked;
      const res = await saveSettingsTab("security", { auth_enabled: enabled });
      if (res) chat().state.authEnabled = Boolean(res.auth_enabled);
    });

    document.getElementById("revokeOthersBtn").addEventListener("click", async () => {
      await fetch("/api/auth/sessions/revoke", {
        method: "POST",
        headers: chat().buildPostHeaders(),
        body: JSON.stringify({ all_others: true }),
      });
      openSettings("security");
    });
  }

  async function bootApp() {
    const startMs = Date.now();
    const qs = new URLSearchParams(window.location.search);
    const forcedView = qs.get("view");
    showView("splash");
    if (forcedView === "splash") return;

    try {
      const [statusResp, healthResp] = await Promise.all([
        fetch("/api/auth/status", { cache: "no-store" }),
        fetch("/api/health", { cache: "no-store" }),
      ]);
      if (!statusResp.ok || !healthResp.ok) throw new Error("offline");
      const st = await statusResp.json();
      const health = await healthResp.json();

      chat().state.pinRequired = Boolean(health.pin_required);
      chat().state.userName = st.user_name || "사용자";
      chat().state.authEnabled = Boolean(st.auth_enforced);
      chat().state.avatars = (st.avatars && typeof st.avatars === "object") ? st.avatars : {};
      chat().state.notifications = (st.notifications && typeof st.notifications === "object") ? st.notifications : {};
      if (st.theme && !chat().safeGetStorage("2gtalk_theme", "")) {
        applyTheme(st.theme, false);
      } else {
        applyTheme(chat().safeGetStorage("2gtalk_theme", st.theme || "light"), false);
      }
      if (st.font_size) applyFontSize(st.font_size);

      const elapsed = Date.now() - startMs;
      if (elapsed < 420) {
        await new Promise((r) => setTimeout(r, 420 - elapsed));
      }

      if (!st.setup_completed) {
        const stepParam = Number(qs.get("step") || 0) || undefined;
        await openWizard(stepParam);
        return;
      }
      if (!st.authenticated) {
        showView("login");
        if (st.locked) {
          showBanner(
            document.getElementById("loginAlert"),
            `로그인 5회 실패로 잠겼습니다. ${st.retry_after}초 뒤에 다시 시도해 주세요.`,
            "error"
          );
        }
        return;
      }
      if (window.location.pathname === "/settings" || forcedView === "settings") {
        await openSettings(qs.get("tab") || "profile");
        return;
      }
      await enterChat();
    } catch (_) {
      document.getElementById("splashLoading").hidden = true;
      document.getElementById("splashOfflineHelp").hidden = false;
    }
  }

  function initGate() {
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
    chat().state.token = chat().readToken();
    applyTheme(chat().safeGetStorage("2gtalk_theme", "light"), false);
    applyFontSize(chat().safeGetStorage("2gtalk_font_size", "medium"));
    bindGateEvents();
    bootApp();
  }

  window.__2GTalkGate = {
    onUnauthorized: () => showView("login"),
    applyTheme,
    openWizard,
    openSettings,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initGate);
  } else {
    initGate();
  }
})();
