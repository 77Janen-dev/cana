/* CANA 프론트엔드 클라이언트 (표준 바닐라 JS, 외부 의존성 0)
 * - XSS 방어: 메시지·파일 경로는 100% textContent / DOM API로만 렌더링
 * - 1.5초 증분 커서 폴링 (실패 시 1.5 -> 3 -> 6초 백오프)
 * - 기기 3종(desktop/tablet/phone), 단톡·사용자 1:1·AI 엿보기·AI별 프로필/통합 대화 뷰
 */
(function () {
  "use strict";

  const POLL_BASE_MS = 1500;
  const POLL_MAX_MS = 6000;
  const GAS_POLL_VISIBLE_MS = 5000;
  const GAS_POLL_HIDDEN_MS = 30000;
  const AGENT_POLL_EVERY = 4; // 약 6초마다 에이전트 생존 점 갱신

  const IS_GAS = typeof window.google !== "undefined" && Boolean(window.google && window.google.script && window.google.script.run);

  function readBootstrap() {
    try {
      const el = document.getElementById("twoGBootstrap");
      if (el && el.textContent) return JSON.parse(el.textContent);
    } catch (_) {}
    return {};
  }
  const BOOT = readBootstrap();

  async function apiCall(route, body, opts) {
    if (IS_GAS) {
      const gasRoute = String(route || "").replace(/^\/api\//, "");
      const payload = Object.assign({}, body || {});
      return new Promise((resolve, reject) => {
        window.google.script.run
          .withSuccessHandler((res) => resolve({ ok: Boolean(!res || res.ok !== false), status: (!res || res.ok !== false) ? 200 : 400, data: res || {} }))
          .withFailureHandler(() => reject(new Error("웹앱 연결 실패")))
          .api(gasRoute, payload);
      });
    }
    const method = (opts && opts.method) || "GET";
    const init = { method, cache: "no-store" };
    if (method !== "GET") {
      init.headers = buildPostHeaders();
      init.body = JSON.stringify(body || {});
    }
    const resp = await fetch(route, init);
    if (resp.status === 401) {
      return { ok: false, status: 401, data: {} };
    }
    const data = await resp.json().catch(() => ({}));
    return { ok: resp.ok, status: resp.status, data };
  }

  const DEVICE_STORAGE_KEY = "2gtalk_device_mode";
  const ROOM_STORAGE_KEY = "2gtalk_active_room";
  const SEEN_PREFIX = "2gtalk_seen_ts_";

  const AVATAR_URLS = Object.create(null);
  const BASE_ROOMS = Object.create(null);
  const ROOM_SHORT_LABELS = Object.create(null);

  function badge(name, index) {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 72;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = ["#245c67", "#365372", "#664778", "#805248"][index % 4];
    ctx.fillRect(0, 0, 72, 72);
    ctx.fillStyle = "#fff";
    ctx.font = "bold 34px system-ui";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(Array.from(name)[0] || "?", 36, 37);
    return canvas.toDataURL();
  }

  function defaultBrandForAgent(id) {
    const ag = state.agents && state.agents[id];
    const key = (((ag && ag.engine) || "") + " " + (id || "")).toLowerCase();
    const compact = key.replace(/[\s._-]+/g, "");
    if (compact.includes("claude")) return "claudecode";
    if (compact.includes("codex")) return "codex";
    if (compact.includes("hermes")) return "hermesagent";
    if (compact.includes("microsoftcopilot") || compact.includes("mscopilot")) return "mscopilot";
    if (compact.includes("zai")) return "zai";
    for (const bid of ["antigravity", "openclaw", "hermesagent", "cursor", "opencode", "ollama", "windsurf", "kiro", "cline", "roocode", "lmstudio", "openrouter", "minimax", "manus", "devin", "groq", "trae", "huggingface", "gemini", "deepseek", "nvidia", "grok", "qwen", "mistral", "llama", "copilot", "perplexity", "kimi", "glm"]) {
      if (compact.includes(bid)) return bid;
    }
    if (key.includes("nemotron")) return "nvidia";
    if (key.includes("meta")) return "llama";
    if (key.includes("chatgpt") || key.includes("openai")) return "openai";
    return "";
  }

  function applyAvatarImg(img, id) {
    if (!img) return;
    const url = AVATAR_URLS[id] || AVATAR_URLS.boss;
    if (url) img.src = url; // before configureRooms() runs this is undefined -> a request to ".../undefined" (404)
  }

  function resolveAvatarUrl(id, name, index) {
    const pref = state.avatars && state.avatars[id];
    const bAvatars = (BOOT && BOOT.avatars_data) || {};
    if (typeof pref === "string") {
      if (IS_GAS) return bAvatars[pref] || badge(name, index);
      if (pref.startsWith("brand:")) {
        const bid = pref.slice(6).replace(/[^a-z0-9_-]/gi, "");
        if (bid) return `/static/icons/brands/${bid}.svg`;
      } else if (pref.startsWith("mascot:")) {
        const mid = pref.slice(7).replace(/[^a-z0-9_-]/gi, "");
        if (mid) return `/static/icons/mascots/${mid}.svg`;
      } else if (pref.startsWith("custom:")) {
        const fname = pref.slice(7);
        if (!IS_GAS && /^[A-Za-z0-9_.-]{1,120}$/.test(fname) && !fname.includes("..")) {
          return `/api/avatars/${encodeURIComponent(fname)}`;
        }
      }
    } else if (!pref) {
      const defBid = defaultBrandForAgent(id);
      if (defBid) {
        if (IS_GAS && bAvatars["brand:" + defBid]) return bAvatars["brand:" + defBid];
        if (!IS_GAS) return `/static/icons/brands/${defBid}.svg`;
      }
    }
    return badge(name, index);
  }

  function configureRooms(list) {
    state.agents = Object.create(null);
    for (const id of Object.keys(BASE_ROOMS)) delete BASE_ROOMS[id];
    for (const id of Object.keys(ROOM_SHORT_LABELS)) delete ROOM_SHORT_LABELS[id];
    AVATAR_URLS.boss = resolveAvatarUrl("boss", state.userName || "사용자", 0);
    list.forEach((a, index) => {
      state.agents[a.id] = a;
      AVATAR_URLS[a.id] = resolveAvatarUrl(a.id, a.name, index + 1);
      const id = "boss-" + a.id;
      BASE_ROOMS[id] = {id, section: "direct", name: a.name, sub: a.engine || "1:1 대화",
        writable: true, sendTo: a.id, aiId: a.id, avatarType: "single"};
      ROOM_SHORT_LABELS[id] = "사용자 ↔ " + a.name;
    });

    (state.customRooms || []).forEach((rm) => {
      const rid = "room:" + rm.rid;
      const memberNames = (rm.members || []).map((mid) => (state.agents[mid] ? state.agents[mid].name : mid));
      BASE_ROOMS[rid] = {
        id: rid,
        rid: rm.rid,
        section: "custom",
        name: rm.name || rid,
        sub: [state.userName || "사용자", ...memberNames].join(" · "),
        members: rm.members || [],
        memberCount: (rm.members || []).length + 1,
        writable: true,
        sendTo: rid,
        avatarType: "grid4",
        gridCodes: ["boss", ...(rm.members || [])].slice(0, 4),
      };
      ROOM_SHORT_LABELS[rid] = rm.name || "단톡방";
    });

    if (state.hasLegacyAll) {
      BASE_ROOMS["legacy:all"] = {
        id: "legacy:all",
        section: "legacy",
        name: "이전 단톡(전체)",
        sub: "읽기 전용 보관 방",
        memberCount: 0,
        writable: false,
        avatarType: "grid4",
        gridCodes: ["boss", ...list.map(a => a.id)].slice(0, 4),
        readonlyNote: "이전 전체 단톡 보관 방 — 읽기 전용 (새 단톡방으로 대화하세요)",
      };
      ROOM_SHORT_LABELS["legacy:all"] = "이전 단톡";
    }

    const activePairs = new Set();
    Object.keys(state.roomsMeta || {}).forEach((k) => { if (k.startsWith("pair:")) activePairs.add(k); });
    (state.messages || []).forEach((m) => { if (m && typeof m.room === "string" && m.room.startsWith("pair:")) activePairs.add(m.room); });
    list.forEach((a, index) => {
      for (const other of list.slice(0, index)) {
        const pair = [other.id, a.id];
        const rid = "pair:" + JSON.stringify(pair.slice().sort((x, y) => {
          const aa = Array.from(x), bb = Array.from(y);
          for (let i = 0; i < Math.min(aa.length, bb.length); i++) {
            const diff = aa[i].codePointAt(0) - bb[i].codePointAt(0);
            if (diff) return diff;
          }
          return aa.length - bb.length;
        }));
        if (!activePairs.has(rid)) continue;
        const name = other.name + " ↔ " + a.name;
        BASE_ROOMS[rid] = {id: rid, section: "peek", name, sub: "AI 대화 · 보기 전용",
          writable: false, pair, avatarType: "pair"};
        ROOM_SHORT_LABELS[rid] = name;
      }
    });
  }

  function getDefaultRoomId() {
    const keys = Object.keys(BASE_ROOMS);
    return keys.find((k) => BASE_ROOMS[k].section === "direct")
      || keys.find((k) => BASE_ROOMS[k].section === "custom")
      || keys[0]
      || "";
  }

  const WEEKDAYS_KO = ["일요일", "월요일", "화요일", "수요일", "목요일", "금요일", "토요일"];

  const state = {
    token: "",
    pinRequired: false,
    bossPin: "",
    device: "desktop",
    mobilePane: "list", // first screen = contact list on phones; 'list' | 'chat'
    activeRoom: "",
    focusedRoomIdx: 0,
    orderedRoomIds: [],
    days: 2,
    hasMoreDays: false,
    cursor: "",
    messages: [], // 전체 병합 메시지
    roomsMeta: {},
    customRooms: [],
    hasLegacyAll: false,
    agents: Object.create(null),
    avatars: Object.create(null),
    notifications: Object.create(null),
    soundUnlocked: false,
    notifiedIds: new Set(),
    pendingFiles: [],
    iconCatalog: null,
    iconPickerAiId: null,
    iconPickerTab: "brands",
    roomModalEditRid: null,
    urgentMode: false,
    sending: false,
    lastFailedPayload: null,
    optimisticMsgs: [],
    optSeq: 0,
    burstPollsLeft: 0,
    burstIntervalMs: 1500,
    expandedMsgIds: new Set(),
    animatedBatonIds: new Set(),
    initialLoaded: false,
    pollDelayMs: POLL_BASE_MS,
    pollCount: 0,
    pollTimer: null,
    profileModalAiId: null,
    toastTimer: null,
    userName: "사용자",
    chatBooted: false,
    authEnabled: true,
  };

  const els = {};

  function cacheDom() {
    els.app = document.getElementById("app");
    els.deviceBtns = Array.from(document.querySelectorAll("#deviceSwitcher > button[data-device]"));
    els.headerAgentPills = document.getElementById("headerAgentPills");
    els.offlineBanner = document.getElementById("offlineBanner");
    els.offlineBannerText = document.getElementById("offlineBannerText");
    els.deviceClock = document.getElementById("deviceClock");
    els.messengerBody = document.getElementById("messengerBody");
    els.roomList = document.getElementById("roomList");
    els.mobileBackBtn = document.getElementById("mobileBackBtn");
    els.chatHeaderAvatarWrap = document.getElementById("chatHeaderAvatarWrap");
    els.chatRoomTitle = document.getElementById("chatRoomTitle");
    els.chatMemberCount = document.getElementById("chatMemberCount");
    els.chatRoomSub = document.getElementById("chatRoomSub");
    els.chatHeaderActions = document.getElementById("chatHeaderActions");
    els.messageViewport = document.getElementById("messageViewport");
    els.moreDaysWrap = document.getElementById("moreDaysWrap");
    els.moreDaysBtn = document.getElementById("moreDaysBtn");
    els.messageList = document.getElementById("messageList");
    els.newMsgJumpBtn = document.getElementById("newMsgJumpBtn");
    els.sendErrorBar = document.getElementById("sendErrorBar");
    els.sendErrorText = document.getElementById("sendErrorText");
    els.retrySendBtn = document.getElementById("retrySendBtn");
    els.readonlyBar = document.getElementById("readonlyBar");
    els.readonlyBarText = document.getElementById("readonlyBarText");
    els.composerForm = document.getElementById("composerForm");
    els.urgentToggleBtn = document.getElementById("urgentToggleBtn");
    els.msgInput = document.getElementById("msgInput");
    els.sendBtn = document.getElementById("sendBtn");
    els.profileModalBackdrop = document.getElementById("profileModalBackdrop");
    els.closeProfileModalBtn = document.getElementById("closeProfileModalBtn");
    els.profileModalAvatar = document.getElementById("profileModalAvatar");
    els.profileModalStatus = document.getElementById("profileModalStatus");
    els.profileModalDot = document.getElementById("profileModalDot");
    els.profileModalStatusText = document.getElementById("profileModalStatusText");
    els.profileModalName = document.getElementById("profileModalName");
    els.profileModalTitle = document.getElementById("profileModalTitle");
    els.profileModalEngine = document.getElementById("profileModalEngine");
    els.profileModalLastSeen = document.getElementById("profileModalLastSeen");
    els.profileDirectChatBtn = document.getElementById("profileDirectChatBtn");
    els.profileAllChatsBtn = document.getElementById("profileAllChatsBtn");
    els.profileChangeIconBtn = document.getElementById("profileChangeIconBtn");
    els.iconPickerModalBackdrop = document.getElementById("iconPickerModalBackdrop");
    els.closeIconPickerBtn = document.getElementById("closeIconPickerBtn");
    els.iconSearchInput = document.getElementById("iconSearchInput");
    els.iconPickerGrid = document.getElementById("iconPickerGrid");
    els.iconUploadBtn = document.getElementById("iconUploadBtn");
    els.iconUploadInput = document.getElementById("iconUploadInput");
    els.iconPickerMsg = document.getElementById("iconPickerMsg");
    els.notifyUnlockBar = document.getElementById("notifyUnlockBar");
    els.unlockNotifyBtn = document.getElementById("unlockNotifyBtn");
    els.attachBtn = document.getElementById("attachBtn");
    els.attachInput = document.getElementById("attachInput");
    els.attachQueueBar = document.getElementById("attachQueueBar");
    els.newGroupRoomBtn = document.getElementById("newGroupRoomBtn");
    els.roomModalBackdrop = document.getElementById("roomModalBackdrop");
    els.closeRoomModalBtn = document.getElementById("closeRoomModalBtn");
    els.roomModalTitle = document.getElementById("roomModalTitle");
    els.roomNeedTwoBox = document.getElementById("roomNeedTwoBox");
    els.roomGoAgentsBtn = document.getElementById("roomGoAgentsBtn");
    els.roomModalForm = document.getElementById("roomModalForm");
    els.roomNameInput = document.getElementById("roomNameInput");
    els.roomMembersList = document.getElementById("roomMembersList");
    els.roomModalMsg = document.getElementById("roomModalMsg");
    els.roomDeleteBtn = document.getElementById("roomDeleteBtn");
    els.roomSaveBtn = document.getElementById("roomSaveBtn");
    els.toastNotice = document.getElementById("toastNotice");
  }

  function readToken() {
    const meta = document.querySelector('meta[name="2g-token"]');
    return meta ? (meta.getAttribute("content") || "").trim() : "";
  }

  function safeGetStorage(key, fallback) {
    try {
      return window.localStorage.getItem(key) || fallback;
    } catch (_) {
      return fallback;
    }
  }

  function safeSetStorage(key, val) {
    try {
      window.localStorage.setItem(key, String(val));
    } catch (_) {
      /* ignore */
    }
  }

  function getRoomInfo(roomId) {
    if (BASE_ROOMS[roomId]) {
      return BASE_ROOMS[roomId];
    }
    if (roomId && roomId.startsWith("all-")) {
      const aiId = roomId.slice(4);
      const ag = state.agents[aiId];
      if (ag) {
        return {
          id: roomId,
          section: "all-ai",
          name: `${ag.name}의 모든 대화`,
          sub: `${ag.title} (${ag.engine}) · 단톡 + 1:1 시간순 모아보기`,
          memberCount: 0,
          writable: false,
          aiId: aiId,
          avatarType: "single",
          readonlyNote: `${ag.name} 참여 전체 대화 — 보기 전용`,
        };
      }
    }
    return BASE_ROOMS[getDefaultRoomId()] || {
      id: "",
      section: "empty",
      name: "대화방 없음",
      sub: "AI를 추가하거나 단톡방을 만들어 주세요",
      memberCount: 0,
      writable: false,
      avatarType: "grid4",
      gridCodes: ["boss"],
      readonlyNote: "설정에서 AI를 등록한 뒤 대화를 시작하세요.",
    };
  }

  /* 날짜 · 시각 포맷 유틸 */
  function parseLocalDate(tsStr) {
    if (!tsStr || typeof tsStr !== "string") return null;
    const m = tsStr.match(/^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2})(?::(\d{2}))?/);
    if (!m) return null;
    return new Date(
      Number(m[1]),
      Number(m[2]) - 1,
      Number(m[3]),
      Number(m[4]),
      Number(m[5]),
      Number(m[6] || 0)
    );
  }

  function formatKoreanTime(tsStr) {
    const d = parseLocalDate(tsStr);
    if (!d) return "";
    const h = d.getHours();
    const min = String(d.getMinutes()).padStart(2, "0");
    const period = h < 12 ? "오전" : "오후";
    const h12 = h % 12 === 0 ? 12 : h % 12;
    return `${period} ${h12}:${min}`;
  }

  function formatDateDivider(tsStr) {
    const d = parseLocalDate(tsStr);
    if (!d) return tsStr ? tsStr.slice(0, 10) : "";
    const y = d.getFullYear();
    const mo = d.getMonth() + 1;
    const day = d.getDate();
    const wk = WEEKDAYS_KO[d.getDay()];
    return `${y}년 ${mo}월 ${day}일 ${wk}`;
  }

  function formatRoomListTime(tsStr) {
    const d = parseLocalDate(tsStr);
    if (!d) return "";
    const now = new Date();
    const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    const targetStart = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    const diffDays = Math.round((todayStart - targetStart) / 86400000);

    if (diffDays === 0) {
      return formatKoreanTime(tsStr);
    }
    if (diffDays === 1) {
      return "어제";
    }
    if (d.getFullYear() === now.getFullYear()) {
      return `${d.getMonth() + 1}월 ${d.getDate()}일`;
    }
    return `${d.getFullYear()}.${d.getMonth() + 1}.${d.getDate()}`;
  }

  function updateDeviceClock() {
    if (!els.deviceClock) return;
    const now = new Date();
    const hh = String(now.getHours()).padStart(2, "0");
    const mm = String(now.getMinutes()).padStart(2, "0");
    els.deviceClock.textContent = `${hh}:${mm}`;
  }

  /* 본문 내 [2G→...|파일=경로: ...] 에서 |파일=경로 만 분리하고 태그 원문 보존 */
  function extractFilesAndCleanText(rawMsg, explicitFile) {
    const files = [];
    const addFile = (p) => {
      const trimmed = (p || "").trim();
      if (trimmed && !files.includes(trimmed)) {
        files.push(trimmed);
      }
    };
    if (explicitFile) {
      addFile(explicitFile);
    }

    let text = String(rawMsg || "");
    text = text.replace(
      /(\[2G!?→[^:\]|]+)\|파일=([A-Za-z]:[^:\]]*|[^:\]]+)(:)/g,
      function (_whole, prefix, fpath, colon) {
        addFile(fpath);
        return prefix + colon;
      }
    );
    return { text, files };
  }

  function splitFilePath(fullPath) {
    const norm = String(fullPath || "");
    const lastSlash = Math.max(norm.lastIndexOf("\\"), norm.lastIndexOf("/"));
    if (lastSlash === -1) {
      return { name: norm, dir: "" };
    }
    return {
      name: norm.slice(lastSlash + 1) || norm,
      dir: norm.slice(0, lastSlash),
    };
  }

  /* 단톡방 시각 구분 도우미: AI별 색 레인, 답장 대상 추정, 파일 종류 배지 */
  const LANE_COUNT = 6;

  function laneForSender(code) {
    if (!code || code === "boss") return "boss";
    const ids = Object.keys(state.agents || {});
    const idx = ids.indexOf(code);
    if (idx >= 0) return String((idx % LANE_COUNT) + 1);
    let h = 0;
    for (const ch of String(code)) h = (h * 31 + ch.codePointAt(0)) >>> 0;
    return String((h % LANE_COUNT) + 1);
  }

  function escapeRegExp(str) {
    return String(str).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  // 본문 첫머리 호칭("Gemini,", "Claude님:"), @멘션, [2G→이름: …] 태그로 답장 대상을 찾는다.
  // 백엔드에 답장 필드가 없으므로 글에 적힌 이름만 쓰고, 이름이 없으면 추정하지 않는다.
  function detectAddressees(text, people, selfCode) {
    const found = [];
    const add = (person) => {
      if (person && person.code !== selfCode && !found.some((f) => f.code === person.code)) found.push(person);
    };
    const src = String(text || "");
    const byLength = people.filter((x) => x && x.name).sort((a, b) => b.name.length - a.name.length);
    let rest = src.replace(/^\s+/, "");
    for (let guard = 0; guard < 4; guard += 1) {
      let hit = null;
      for (const person of byLength) {
        const nm = escapeRegExp(person.name);
        const m = rest.match(new RegExp("^@?" + nm + "(?:님|아|야|에게)?\\s*[,，:、]\\s*", "i"))
          || rest.match(new RegExp("^@" + nm + "(?=\\s)\\s*", "i"));
        if (m) {
          hit = m[0];
          add(person);
          break;
        }
      }
      if (!hit) break;
      rest = rest.slice(hit.length);
    }
    for (const person of byLength) {
      const re = new RegExp("(^|[\\s(\\[])@" + escapeRegExp(person.name) + "(?![0-9A-Za-z가-힣_])", "i");
      if (re.test(src)) add(person);
    }
    const tagRe = /\[2G!?→([^:\]|]+)/g;
    let t;
    while ((t = tagRe.exec(src))) {
      const nm = t[1].trim().toLowerCase();
      add(people.find((x) => x.name.toLowerCase() === nm || x.code === nm));
    }
    return found;
  }

  function roomPeople() {
    const list = Object.values(state.agents || {}).map((a) => ({ code: a.id, name: a.name }));
    list.push({ code: "boss", name: state.userName || "사용자" });
    return list;
  }

  function replyTargetsFor(msg) {
    const people = roomPeople();
    const addressed = detectAddressees(msg.msg, people, msg.from_code);
    if (addressed.length) return addressed;
    const to = String(msg.to_code || "");
    if (to && to !== "all" && !to.startsWith("room:") && to !== msg.from_code) {
      const person = people.find((x) => x.code === to);
      if (person) return [person];
    }
    return [];
  }

  function buildReplyChip(targets) {
    const chip = document.createElement("span");
    chip.className = "msg-reply-chip";
    const names = targets.map((x) => x.name).join(", ");
    chip.setAttribute("aria-label", `${names}에게 보내는 말`);
    const arrow = document.createElement("span");
    arrow.className = "msg-reply-arrow";
    arrow.setAttribute("aria-hidden", "true");
    arrow.textContent = "↪";
    chip.appendChild(arrow);
    targets.forEach((person) => {
      const who = document.createElement("span");
      who.className = "msg-reply-target";
      who.dataset.lane = laneForSender(person.code);
      who.setAttribute("aria-hidden", "true");
      const img = document.createElement("img");
      applyAvatarImg(img, person.code);
      img.alt = "";
      who.appendChild(img);
      who.appendChild(document.createTextNode(person.name));
      chip.appendChild(who);
    });
    const tail = document.createElement("span");
    tail.className = "msg-reply-tail";
    tail.setAttribute("aria-hidden", "true");
    tail.textContent = "에게";
    chip.appendChild(tail);
    return chip;
  }

  const FILE_KINDS = {
    png: "image", jpg: "image", jpeg: "image", webp: "image", gif: "image", heic: "image",
    md: "doc", txt: "doc", pdf: "doc", docx: "doc", hwp: "doc", hwpx: "doc", odt: "doc", log: "doc",
    csv: "sheet", xlsx: "sheet", json: "sheet", pptx: "slide", zip: "archive", "7z": "archive",
    mp3: "media", wav: "media", ogg: "media", m4a: "media", mp4: "media", mov: "media", webm: "media",
  };

  function fileKindOf(name) {
    const raw = String(name || "");
    const ext = raw.includes(".") ? raw.split(".").pop().toLowerCase() : "";
    return { ext: ext && ext.length <= 4 ? ext.toUpperCase() : "FILE", kind: FILE_KINDS[ext] || "other" };
  }

  function buildFileBadge(card, name) {
    const info = fileKindOf(name);
    card.dataset.kind = info.kind;
    const iconWrap = document.createElement("span");
    iconWrap.className = "file-card-icon";
    iconWrap.setAttribute("aria-hidden", "true");
    const ext = document.createElement("span");
    ext.className = "file-card-ext";
    ext.textContent = info.ext;
    iconWrap.appendChild(ext);
    return iconWrap;
  }

  function showToast(message) {
    if (!els.toastNotice) return;
    els.toastNotice.textContent = message;
    els.toastNotice.hidden = false;
    if (state.toastTimer) clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => {
      els.toastNotice.hidden = true;
    }, 2000);
  }

  async function copyPathToClipboard(fullPath) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(fullPath);
        showToast("파일 경로가 복사되었습니다");
        return;
      }
    } catch (_) {
      /* fallback below */
    }
    const ta = document.createElement("textarea");
    ta.value = fullPath;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      showToast("파일 경로가 복사되었습니다");
    } catch (_) {
      showToast(fullPath);
    } finally {
      document.body.removeChild(ta);
    }
  }

  /* 아바타 DOM 빌더 */
  function createAvatarNode(roomInfo, clickableProfile) {
    if (roomInfo.avatarType === "grid4") {
      const grid = document.createElement("div");
      grid.className = "avatar-grid-4";
      (roomInfo.gridCodes || ["boss", ...Object.keys(state.agents)]).slice(0, 4).forEach((code) => {
        const img = document.createElement("img");
        applyAvatarImg(img, code);
        img.alt = "";
        grid.appendChild(img);
      });
      return grid;
    }

    if (roomInfo.avatarType === "pair" && Array.isArray(roomInfo.pair)) {
      const pair = document.createElement("div");
      pair.className = "avatar-pair";
      roomInfo.pair.forEach((code) => {
        const img = document.createElement("img");
        applyAvatarImg(img, code);
        img.alt = "";
        pair.appendChild(img);
      });
      return pair;
    }

    const aiId = roomInfo.aiId || "boss";
    const ag = state.agents[aiId];
    const box = document.createElement(clickableProfile ? "button" : "div");
    box.className = clickableProfile ? "avatar-box avatar-btn" : "avatar-box";
    if (clickableProfile) {
      box.type = "button";
      box.setAttribute("aria-label", `${ag ? ag.name : aiId} 프로필 열기`);
      box.addEventListener("click", (ev) => {
        ev.stopPropagation();
        openProfileModal(aiId);
      });
    }
    const img = document.createElement("img");
    img.className = "avatar-img";
    applyAvatarImg(img, aiId);
    img.alt = ag ? `${ag.name} 아바타` : "";
    box.appendChild(img);

    if (ag) {
      const dot = document.createElement("span");
      dot.className = "avatar-status-dot" + (ag.alive ? " is-alive" : "");
      dot.title = ag.alive ? "대기 중" : "꺼짐";
      box.appendChild(dot);
    }
    return box;
  }

  /* 방별 안 읽은 배지 계산 */
  function getUnreadBadgeForRoom(roomId) {
    const meta = state.roomsMeta[roomId] || {};
    if (roomId.startsWith("boss-")) {
      return Number(meta.unread || 0);
    }
    const seenMs = Number(safeGetStorage(SEEN_PREFIX + roomId, "0")) || 0;
    if (!seenMs) return 0;
    let cnt = 0;
    for (const m of state.messages) {
      if (m.room === roomId && m.from_code !== "boss" && (m.ts_ms || 0) > seenMs) {
        cnt += 1;
      }
    }
    return cnt;
  }

  function markRoomSeenLocally(roomId) {
    let maxTs = Date.now();
    for (const m of state.messages) {
      if (m.room === roomId && (m.ts_ms || 0) > maxTs) {
        maxTs = m.ts_ms;
      }
    }
    safeSetStorage(SEEN_PREFIX + roomId, String(maxTs));
  }

  /* 상단 에이전트 상태 알약 렌더링 */
  function renderHeaderAgentPills() {
    els.headerAgentPills.textContent = "";
    Object.keys(state.agents).forEach((id) => {
      const ag = state.agents[id];
      if (!ag) return;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "agent-pill-btn";
      btn.title = `${ag.name} (${ag.title}) — ${ag.alive ? "대기 중" : "꺼짐"}${ag.status_note ? " · " + ag.status_note : ""}`;
      btn.setAttribute("aria-label", `${ag.name} 프로필 및 상태 보기`);
      btn.addEventListener("click", () => openProfileModal(id));

      const dot = document.createElement("span");
      dot.className = "status-dot" + (ag.alive ? " is-alive" : "");
      const label = document.createElement("span");
      label.textContent = ag.name;
      btn.appendChild(dot);
      btn.appendChild(label);
      els.headerAgentPills.appendChild(btn);
    });
  }

  /* 좌측 방 목록(3구역) 렌더링 */
  function renderRoomList() {
    const sortByLastTs = (ids) =>
      ids.slice().sort((a, b) => {
        const ta = (state.roomsMeta[a] && state.roomsMeta[a].last_ts_ms) || 0;
        const tb = (state.roomsMeta[b] && state.roomsMeta[b].last_ts_ms) || 0;
        return tb - ta;
      });

    const groupIds = sortByLastTs(Object.keys(BASE_ROOMS).filter(id => BASE_ROOMS[id].section === "custom"));
    if (BASE_ROOMS["legacy:all"]) groupIds.push("legacy:all");
    const directIds = sortByLastTs(Object.keys(BASE_ROOMS).filter(id => BASE_ROOMS[id].section === "direct"));
    const peekIds = sortByLastTs(Object.keys(BASE_ROOMS).filter(id => BASE_ROOMS[id].section === "peek"));

    const sections = [];
    if (groupIds.length > 0) sections.push({ title: "단톡방", ids: groupIds });
    if (directIds.length > 0) sections.push({ title: "사용자와 1:1", ids: directIds });
    if (peekIds.length > 0) sections.push({ title: "AI끼리 (엿보기)", ids: peekIds });

    state.orderedRoomIds = [...groupIds, ...directIds, ...peekIds];
    const activeIdx = state.orderedRoomIds.indexOf(state.activeRoom);
    if (activeIdx >= 0) {
      state.focusedRoomIdx = activeIdx;
    }

    els.roomList.textContent = "";
    const frag = document.createDocumentFragment();

    sections.forEach((sec) => {
      const secTitle = document.createElement("div");
      secTitle.className = "room-section-label";
      secTitle.textContent = sec.title;
      frag.appendChild(secTitle);

      sec.ids.forEach((rid) => {
        const rInfo = BASE_ROOMS[rid];
        const meta = state.roomsMeta[rid] || {};
        const item = document.createElement("div");
        const idx = state.orderedRoomIds.indexOf(rid);
        item.className =
          "room-item" +
          (!els.messengerBody.classList.contains("chat-closed") && state.activeRoom === rid ? " is-active" : "") +
          (state.focusedRoomIdx === idx ? " is-focused" : "");
        item.setAttribute("role", "option");
        item.setAttribute("aria-selected", !els.messengerBody.classList.contains("chat-closed") && state.activeRoom === rid ? "true" : "false");
        item.dataset.roomId = rid;
        item.addEventListener("click", () => selectRoom(rid));

        // 아바타 (사용자 1:1 방은 아바타 클릭 시 프로필 모달)
        const avatarNode = createAvatarNode(rInfo, rInfo.section === "direct");
        item.appendChild(avatarNode);

        const body = document.createElement("div");
        body.className = "room-meta";

        const topRow = document.createElement("div");
        topRow.className = "room-top-row";

        const nameWrap = document.createElement("div");
        nameWrap.className = "room-name-wrap";

        const nameEl = document.createElement("span");
        nameEl.className = "room-name";
        nameEl.textContent = rInfo.name;
        nameWrap.appendChild(nameEl);

        if (rInfo.memberCount > 0) {
          const cntEl = document.createElement("span");
          cntEl.className = "room-count";
          cntEl.textContent = String(rInfo.memberCount);
          nameWrap.appendChild(cntEl);
        }
        if (rInfo.section === "peek") {
          const peekEl = document.createElement("span");
          peekEl.className = "room-peek-tag";
          peekEl.textContent = "엿보기";
          nameWrap.appendChild(peekEl);
        }

        const timeEl = document.createElement("span");
        timeEl.className = "room-time";
        timeEl.textContent = meta.last_ts ? formatRoomListTime(meta.last_ts) : "";

        topRow.appendChild(nameWrap);
        topRow.appendChild(timeEl);

        const bottomRow = document.createElement("div");
        bottomRow.className = "room-bottom-row";

        const previewEl = document.createElement("span");
        previewEl.className = "room-preview";
        if (meta.last_msg) {
          const cleaned = extractFilesAndCleanText(meta.last_msg, "").text.replace(/\s+/g, " ").trim();
          const isGroupLike = rid.startsWith("room:") || rid === "legacy:all";
          const prefix = isGroupLike && meta.last_from ? `${meta.last_from}: ` : "";
          previewEl.textContent = prefix + (cleaned || "(파일 첨부)");
        } else {
          previewEl.textContent = "아직 대화가 없어요";
        }
        bottomRow.appendChild(previewEl);

        const badgeCount = getUnreadBadgeForRoom(rid);
        if (badgeCount > 0) {
          const badge = document.createElement("span");
          badge.className = "unread-badge";
          badge.textContent = badgeCount > 99 ? "99+" : String(badgeCount);
          badge.setAttribute("aria-label", `안 읽은 문자 ${badgeCount}개`);
          bottomRow.appendChild(badge);
        }

        body.appendChild(topRow);
        body.appendChild(bottomRow);
        item.appendChild(body);
        frag.appendChild(item);
      });
    });

    els.roomList.appendChild(frag);
  }

  /* 대화창 상단 헤더 및 하단 입력창 상태 동기화 */
  function renderChatHeaderAndComposer() {
    const rInfo = getRoomInfo(state.activeRoom);
    els.chatHeaderAvatarWrap.textContent = "";
    els.chatHeaderAvatarWrap.appendChild(createAvatarNode(rInfo, Boolean(rInfo.aiId)));

    els.chatRoomTitle.textContent = rInfo.name;
    if (rInfo.memberCount > 0) {
      els.chatMemberCount.textContent = String(rInfo.memberCount);
      els.chatMemberCount.hidden = false;
    } else {
      els.chatMemberCount.hidden = true;
    }

    if (rInfo.aiId && state.agents[rInfo.aiId]) {
      const ag = state.agents[rInfo.aiId];
      const stLabel = ag.alive ? "대기 중" : "꺼짐";
      els.chatRoomSub.textContent =
        rInfo.section === "all-ai"
          ? `${ag.title} · ${ag.engine} (${stLabel}) · 모든 방 통합`
          : `${ag.title} · ${ag.engine} (${stLabel})`;
    } else {
      els.chatRoomSub.textContent = rInfo.sub || "";
    }

    // 상단 액션 칩 (AI 프로필 바로가기 등)
    els.chatHeaderActions.textContent = "";
    if (rInfo.section === "custom") {
      const mBtn = document.createElement("button");
      mBtn.type = "button";
      mBtn.className = "header-profile-chip";
      mBtn.textContent = IS_GAS ? "방 정보(PC)" : "방 관리";
      mBtn.setAttribute("aria-label", "단톡방 멤버 초대 · 내보내기 · 이름 변경 · 삭제");
      mBtn.addEventListener("click", () => {
        if (IS_GAS) {
          showToast("단톡방 만들기·수정은 PC CANA에서 진행해 주세요.");
          return;
        }
        openRoomModal(rInfo.rid);
      });
      els.chatHeaderActions.appendChild(mBtn);
    } else if (rInfo.aiId) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "header-profile-chip";
      chip.textContent = "프로필";
      chip.setAttribute("aria-label", `${state.agents[rInfo.aiId].name} 프로필 열기`);
      chip.addEventListener("click", () => openProfileModal(rInfo.aiId));
      els.chatHeaderActions.appendChild(chip);
    } else if (rInfo.pair) {
      rInfo.pair.forEach((aid) => {
        const ag = state.agents[aid];
        if (!ag) return;
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "header-profile-chip";
        chip.textContent = ag.name;
        chip.setAttribute("aria-label", `${ag.name} 프로필 열기`);
        chip.addEventListener("click", () => openProfileModal(aid));
        els.chatHeaderActions.appendChild(chip);
      });
    }
    if (els.app && (els.app.classList.contains("is-native-phone") || (IS_GAS && isSinglePaneViewport()))) {
      const setBtn = document.createElement("button");
      setBtn.type = "button";
      setBtn.className = "icon-btn";
      setBtn.style.display = "inline-flex";
      setBtn.setAttribute("aria-label", "설정 열기");
      setBtn.title = "설정";
      const ic = document.createElement("span");
      ic.className = "ms-icon ms-settings";
      ic.setAttribute("aria-hidden", "true");
      setBtn.appendChild(ic);
      setBtn.addEventListener("click", () => {
        const topSet = document.getElementById("openSettingsBtn");
        if (topSet) topSet.click();
      });
      els.chatHeaderActions.appendChild(setBtn);
    }

    // 하단 입력창 vs 보기 전용 띠
    if (rInfo.writable) {
      els.readonlyBar.hidden = true;
      els.composerForm.hidden = false;
      if (state.device === "phone" || window.innerWidth <= 760) {
        els.msgInput.placeholder = "메시지";
      } else {
        els.msgInput.placeholder =
          rInfo.id.startsWith("room:")
            ? `${rInfo.name}에 사용자 메시지 보내기 (Enter 전송)`
            : `${rInfo.name}에게 1:1 메시지 보내기 (Enter 전송)`;
      }
    } else {
      els.composerForm.hidden = true;
      els.readonlyBar.hidden = false;
      els.readonlyBarText.textContent = rInfo.readonlyNote || "AI끼리 대화 — 보기 전용 (엿보기)";
    }
  }

  function pruneConfirmedOptimisticMsgs() {
    if (!state.optimisticMsgs.length) return;
    const known = new Set();
    state.messages.forEach((m) => { if (m && m.id) known.add(m.id); });
    state.optimisticMsgs = state.optimisticMsgs.filter(
      (opt) => !(known.has(opt.id) || (opt._confirmedId && known.has(opt._confirmedId)))
    );
  }

  /* 현재 활성 방에 해당하는 메시지 필터링 */
  function getMessagesForActiveRoom() {
    const rid = state.activeRoom;
    let base;
    if (rid.startsWith("all-")) {
      const aiId = rid.slice(4);
      base = state.messages.filter(
        (m) =>
          m.from_code === aiId ||
          m.to_code === aiId ||
          ((m.room && (m.room.startsWith("room:") || m.room === "legacy:all")) && Array.isArray(m.recipients) && m.recipients.some((r) => r.to === aiId))
      );
    } else {
      base = state.messages.filter((m) => m.room === rid);
    }
    if (!state.optimisticMsgs.length) return base;
    const known = new Set(base.map((m) => m.id));
    const extras = state.optimisticMsgs.filter(
      (opt) => opt.room === rid && !known.has(opt.id) && !(opt._confirmedId && known.has(opt._confirmedId))
    );
    return extras.length ? base.concat(extras) : base;
  }

  function isSameMinuteGroup(prev, cur, isAllAiView) {
    if (!prev || !cur) return false;
    if (prev.from_code !== cur.from_code) return false;
    if (isAllAiView && prev.room !== cur.room) return false;
    const prevDay = (prev.ts || "").slice(0, 10);
    const curDay = (cur.ts || "").slice(0, 10);
    if (!prevDay || prevDay !== curDay) return false;
    const prevMin = (prev.ts || "").slice(0, 16);
    const curMin = (cur.ts || "").slice(0, 16);
    if (prevMin && prevMin === curMin) return true;
    const diff = Math.abs((cur.ts_ms || 0) - (prev.ts_ms || 0));
    return diff >= 0 && diff < 60000;
  }

  function isViewportNearBottom() {
    const vp = els.messageViewport;
    if (!vp) return true;
    return vp.scrollHeight - vp.scrollTop - vp.clientHeight <= 84;
  }

  function scrollToBottom() {
    const vp = els.messageViewport;
    if (!vp) return;
    vp.scrollTop = vp.scrollHeight;
    els.newMsgJumpBtn.hidden = true;
  }

  /* 대화창 메시지 목록 렌더링 */
  function renderMessages(options) {
    const opts = options || {};
    const wasNearBottom = opts.forceScrollBottom || isViewportNearBottom();
    const prevScrollTop = els.messageViewport.scrollTop;
    const prevScrollHeight = els.messageViewport.scrollHeight;

    els.moreDaysWrap.hidden = !state.hasMoreDays;

    const list = getMessagesForActiveRoom();
    const isAllAiView = state.activeRoom.startsWith("all-");
    const rInfo = getRoomInfo(state.activeRoom);

    els.messageList.textContent = "";

    if (list.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      const avatarCode = rInfo.aiId || (rInfo.pair ? rInfo.pair[0] : "boss");
      const img = document.createElement("img");
      applyAvatarImg(img, avatarCode);
      img.alt = "";
      const p = document.createElement("p");
      p.textContent = "아직 대화가 없어요";
      const sub = document.createElement("span");
      sub.textContent = rInfo.writable
        ? "아래 입력창에서 첫 문자를 보내 보세요."
        : "대화가 오가면 여기에 실시간으로 표시됩니다.";
      empty.appendChild(img);
      empty.appendChild(p);
      empty.appendChild(sub);
      els.messageList.appendChild(empty);
      return;
    }

    const frag = document.createDocumentFragment();
    let lastDateKey = "";

    for (let i = 0; i < list.length; i += 1) {
      const msg = list[i];
      const prev = i > 0 ? list[i - 1] : null;
      const next = i + 1 < list.length ? list[i + 1] : null;

      const dateKey = (msg.ts || "").slice(0, 10);
      if (dateKey && dateKey !== lastDateKey) {
        lastDateKey = dateKey;
        const div = document.createElement("div");
        div.className = "date-divider";
        const pill = document.createElement("span");
        pill.textContent = formatDateDivider(msg.ts);
        div.appendChild(pill);
        frag.appendChild(div);
      }

      const groupedWithPrev = isSameMinuteGroup(prev, msg, isAllAiView);
      const groupedWithNext = isSameMinuteGroup(msg, next, isAllAiView);
      const isMine = msg.from_code === "boss";

      const row = document.createElement("div");
      row.className =
        "msg-row" +
        (isMine ? " is-mine" : "") +
        (groupedWithPrev ? " is-Grouped" : "");
      row.dataset.msgId = msg.id;
      row.dataset.lane = laneForSender(isMine ? "boss" : msg.from_code);
      if (msg.kind === "baton") row.classList.add("is-handoff");

      // 상대방 아바타 열 (연속 문자는 공간만 유지하고 프로필 생략)
      if (!isMine) {
        const avCol = document.createElement("div");
        avCol.className = "msg-avatar-col";
        if (!groupedWithPrev) {
          const avBtn = document.createElement("button");
          avBtn.type = "button";
          avBtn.className = "avatar-btn";
          avBtn.setAttribute("aria-label", `${msg.from} 프로필 열기`);
          avBtn.addEventListener("click", () => {
            if (state.agents[msg.from_code]) {
              openProfileModal(msg.from_code);
            }
          });
          const avImg = document.createElement("img");
          applyAvatarImg(avImg, msg.from_code);
          avImg.alt = `${msg.from} 프로필`;
          avBtn.appendChild(avImg);
          avCol.appendChild(avBtn);
        }
        row.appendChild(avCol);
      }

      const contentCol = document.createElement("div");
      contentCol.className = "msg-content-col";

      // 발신자 이름 & 답장 대상 & (통합 뷰일 때) 방 출처 배지
      const showsReplyTo = rInfo.section === "custom" || rInfo.section === "legacy" || isAllAiView;
      const replyTargets = showsReplyTo ? replyTargetsFor(msg) : [];
      const showSender = !groupedWithPrev && (!isMine || isAllAiView);
      if (showSender || replyTargets.length > 0) {
        const senderLine = document.createElement("div");
        senderLine.className = "msg-sender-line";
        if (!isMine && showSender) {
          const nameSpan = document.createElement("span");
          nameSpan.className = "msg-sender-name";
          nameSpan.textContent = msg.from;
          senderLine.appendChild(nameSpan);
        }
        if (replyTargets.length > 0) {
          senderLine.appendChild(buildReplyChip(replyTargets));
        }
        if (isAllAiView && showSender) {
          const originBadge = document.createElement("span");
          originBadge.className = "msg-room-origin";
          originBadge.textContent = ROOM_SHORT_LABELS[msg.room] || msg.room;
          senderLine.appendChild(originBadge);
        }
        contentCol.appendChild(senderLine);
      }

      const bubbleLine = document.createElement("div");
      bubbleLine.className = "msg-bubble-line";

      const bubble = document.createElement("div");
      const isBaton = msg.kind === "baton";
      let freshBaton = false;
      if (isBaton && !state.animatedBatonIds.has(msg.id)) {
        state.animatedBatonIds.add(msg.id);
        if (state.initialLoaded) {
          freshBaton = true;
        }
      }
      bubble.className =
        "msg-bubble" +
        (isBaton ? " is-baton" : "") +
        (freshBaton ? " is-baton-fresh" : "") +
        (msg._optState === "sending" ? " is-sending" : "");

      if (isBaton) {
        const banner = document.createElement("div");
        banner.className = "baton-banner";
        const bLabel = document.createElement("span");
        bLabel.className = "baton-label";
        bLabel.textContent = msg.boss ? "긴급 · 사용자 직접 지시" : "긴급 바통";
        banner.appendChild(bLabel);
        const handTo = replyTargetsFor(msg);
        const route = document.createElement("span");
        route.className = "baton-route";
        route.textContent = `${msg.from} → ${handTo.length ? handTo.map((x) => x.name).join(", ") : (msg.to || "전체")}`;
        banner.appendChild(route);
        bubble.appendChild(banner);
      }

      const { text: cleanedText, files } = extractFilesAndCleanText(msg.msg, msg.file);
      const isLongText = cleanedText.length > 3000;
      const isExpanded = state.expandedMsgIds.has(msg.id);

      if (cleanedText) {
        const textDiv = document.createElement("div");
        textDiv.className = "msg-text" + (isLongText && !isExpanded ? " is-clamped" : "");
        textDiv.textContent = cleanedText;
        bubble.appendChild(textDiv);

        if (isLongText) {
          const expBtn = document.createElement("button");
          expBtn.type = "button";
          expBtn.className = "expand-msg-btn";
          expBtn.textContent = isExpanded ? "접기" : "전체 보기";
          expBtn.addEventListener("click", () => {
            if (state.expandedMsgIds.has(msg.id)) {
              state.expandedMsgIds.delete(msg.id);
            } else {
              state.expandedMsgIds.add(msg.id);
            }
            renderMessages({ preserveScroll: true });
          });
          bubble.appendChild(expBtn);
        }
      }

      if (files.length > 0) {
        const cardsWrap = document.createElement("div");
        cardsWrap.className = "file-cards";
        files.forEach((fp, idx) => {
          const isPrimary = idx === 0 && msg.file === fp && msg.attach_status;
          if (isPrimary && msg.attach_status === "ok" && msg.attach_url) {
            const name = msg.attach_name || splitFilePath(fp).name;
            const ext = (name.split(".").pop() || "").toLowerCase();
            const isImg = ["png", "jpg", "jpeg", "webp", "gif"].includes(ext);
            const isDriveUrl = String(msg.attach_url).startsWith("https://");
            const sizeTxt = msg.attach_size != null ? `${Math.max(1, Math.round(msg.attach_size / 1024))}KB` : "";
            if (isImg && !isDriveUrl) {
              const link = document.createElement("a");
              link.className = "attach-thumb-link";
              link.href = msg.attach_url;
              link.download = name;
              link.title = `${name} 내려받기`;
              const img = document.createElement("img");
              img.className = "attach-thumb";
              img.src = msg.attach_url + "?inline=1";
              img.alt = name;
              link.appendChild(img);
              cardsWrap.appendChild(link);
            }
            const dl = document.createElement("a");
            dl.className = "file-card";
            dl.href = msg.attach_url;
            if (isDriveUrl) {
              dl.target = "_blank";
              dl.rel = "noopener noreferrer";
            } else {
              dl.download = name;
            }
            dl.style.textDecoration = "none";
            dl.setAttribute("aria-label", `${name} 내려받기`);
            const iconWrap = buildFileBadge(dl, name);
            const info = document.createElement("span");
            info.className = "file-card-info";
            const nSp = document.createElement("span");
            nSp.className = "file-card-name";
            nSp.textContent = name;
            const dSp = document.createElement("span");
            dSp.className = "file-card-dir";
            const actionTxt = isDriveUrl ? "드라이브에서 열기" : "눌러서 내려받기";
            dSp.textContent = sizeTxt ? `${sizeTxt} · ${actionTxt}` : actionTxt;
            info.appendChild(nSp);
            info.appendChild(dSp);
            dl.appendChild(iconWrap);
            dl.appendChild(info);
            cardsWrap.appendChild(dl);
            return;
          }
          if (isPrimary && (msg.attach_status === "syncing" || msg.attach_status === "tampered" || msg.attach_status === "blocked")) {
            const card = document.createElement("div");
            card.className = "file-card" + (msg.attach_status !== "syncing" ? " is-warn" : "");
            card.appendChild(buildFileBadge(card, msg.attach_name || splitFilePath(fp).name));
            const info = document.createElement("span");
            info.className = "file-card-info";
            const nSp = document.createElement("span");
            nSp.className = "file-card-name";
            nSp.textContent = msg.attach_name || splitFilePath(fp).name;
            const dSp = document.createElement("span");
            dSp.className = "file-card-dir";
            dSp.textContent = msg.attach_status === "blocked"
              ? "차단된 형식 — 열지 말 것"
              : msg.attach_status === "tampered"
                ? "변조 또는 동기화 덜 됨 (열 수 없음)"
                : "받는 중… (동기화 대기)";
            info.appendChild(nSp);
            info.appendChild(dSp);
            card.appendChild(info);
            cardsWrap.appendChild(card);
            return;
          }

          const parts = splitFilePath(fp);
          const card = document.createElement("button");
          card.type = "button";
          card.className = "file-card";
          // 화면에는 파일 이름만 보이고, 폴더 경로는 누를 때 클립보드로만 복사한다.
          card.title = "클릭하여 경로 복사";
          card.setAttribute("aria-label", `첨부 파일 ${parts.name} 경로 복사`);
          card.addEventListener("click", () => copyPathToClipboard(fp));

          const iconWrap = buildFileBadge(card, parts.name);

          const info = document.createElement("span");
          info.className = "file-card-info";
          const nameSpan = document.createElement("span");
          nameSpan.className = "file-card-name";
          nameSpan.textContent = parts.name;
          const dirSpan = document.createElement("span");
          dirSpan.className = "file-card-dir";
          dirSpan.textContent = "눌러서 경로 복사";
          info.appendChild(nameSpan);
          info.appendChild(dirSpan);

          card.appendChild(iconWrap);
          card.appendChild(info);
          cardsWrap.appendChild(card);
        });
        bubble.appendChild(cardsWrap);
      }

      bubbleLine.appendChild(bubble);

      // 옆 메타 (읽음 숫자 + 시각은 묶음 마지막에만)
      const sideMeta = document.createElement("div");
      sideMeta.className = "msg-side-meta";

      if (msg._optState === "sending") {
        const sLbl = document.createElement("span");
        sLbl.className = "msg-sending-label";
        sLbl.textContent = "보내는 중…";
        sideMeta.appendChild(sLbl);
      } else if (msg._optState === "failed") {
        const box = document.createElement("div");
        box.className = "opt-fail-actions";
        const rBtn = document.createElement("button");
        rBtn.type = "button";
        rBtn.className = "opt-retry-btn";
        rBtn.textContent = "재시도";
        rBtn.addEventListener("click", () => {
          if (msg._isAttach && msg._attachFiles) {
            sendWithAttachments(msg._toVal, msg._rawText, msg._urgent, msg);
          } else if (msg._payload) {
            sendPayload(msg._payload, msg);
          }
        });
        const cBtn = document.createElement("button");
        cBtn.type = "button";
        cBtn.className = "opt-cancel-btn";
        cBtn.textContent = "×";
        cBtn.title = msg._err || "전송 취소";
        cBtn.setAttribute("aria-label", "전송 취소");
        cBtn.addEventListener("click", () => {
          state.optimisticMsgs = state.optimisticMsgs.filter((x) => x !== msg);
          if (!els.msgInput.value.trim() && msg._payload && msg._payload.msg) {
            els.msgInput.value = msg._payload.msg;
            autoResizeInput();
          }
          renderMessages({ preserveScroll: true });
        });
        box.appendChild(rBtn);
        box.appendChild(cBtn);
        sideMeta.appendChild(box);
      } else {
        const unreadCnt = Number(msg.unread_count || 0);
        if (unreadCnt > 0) {
          const unreadSpan = document.createElement("span");
          unreadSpan.className = isMine ? "unread-count-boss" : "unread-count-ai";
          unreadSpan.textContent = String(unreadCnt);
          if (Array.isArray(msg.recipients)) {
            const waitingNames = msg.recipients
              .filter((r) => !r.read)
              .map((r) => r.to_label || r.to)
              .join(", ");
            if (waitingNames) {
              unreadSpan.title = `아직 안 읽음: ${waitingNames}`;
            }
          }
          sideMeta.appendChild(unreadSpan);
        }

        if (!groupedWithNext) {
          const timeSpan = document.createElement("span");
          timeSpan.className = "msg-time";
          const tLabel = formatKoreanTime(msg.ts);
          timeSpan.textContent = msg.via_mobile ? `📱 ${tLabel}` : tLabel;
          sideMeta.appendChild(timeSpan);
        }
      }

      if (sideMeta.childNodes.length > 0) {
        bubbleLine.appendChild(sideMeta);
      }

      contentCol.appendChild(bubbleLine);
      row.appendChild(contentCol);
      frag.appendChild(row);
    }

    els.messageList.appendChild(frag);

    if (opts.prependDays) {
      const addedHeight = els.messageViewport.scrollHeight - prevScrollHeight;
      els.messageViewport.scrollTop = prevScrollTop + Math.max(0, addedHeight);
    } else if (opts.preserveScroll) {
      els.messageViewport.scrollTop = prevScrollTop;
    } else if (wasNearBottom) {
      scrollToBottom();
    } else if (opts.hasNewMessages) {
      els.newMsgJumpBtn.hidden = false;
    }
  }

  function buildPostHeaders() {
    const hdrs = {
      "Content-Type": "application/json",
      "X-2G-Token": state.token,
    };
    if (state.bossPin) {
      hdrs["X-2G-Pin"] = state.bossPin;
    }
    return hdrs;
  }

  function ensureBossPinIfRequired() {
    if (!state.pinRequired || state.bossPin) return true;
    const entered = window.prompt("CANA 사용자 본인 인증 PIN을 입력하세요:");
    if (!entered || !entered.trim()) return false;
    state.bossPin = entered.trim();
    return true;
  }

  /* 사용자 읽음 API 호출 */
  function chatVisible() {
    return !els.messengerBody.classList.contains("chat-closed") &&
      Boolean(els.messengerBody.querySelector(".chat-panel")?.getClientRects().length);
  }

  async function syncBossReadForActiveRoom() {
    if (!chatVisible()) return;
    const rid = state.activeRoom;
    if (!rid || (!rid.startsWith("room:") && !rid.startsWith("boss-"))) return;
    const meta = state.roomsMeta[rid];
    if (!meta || !meta.unread) return;
    if (state.pinRequired && !state.bossPin) return;
    try {
      const res = await apiCall("/api/read", { room: rid }, { method: "POST" });
      if (res.ok) {
        meta.unread = 0;
        renderRoomList();
      }
    } catch (_) {
      /* 다음 폴링에서 재시도 */
    }
  }

  // Real phone/tablet (decided by pointer, not by GAS): no mockup frame. Desktop with a mouse keeps the 3-mode toggle.
  function isNativeTouchDevice() {
    const mm = (q) => Boolean(window.matchMedia && window.matchMedia(q).matches);
    if (mm("(hover: none) and (pointer: coarse)")) return true;
    // iPad (Safari says "Macintosh") and pen/keyboard tablets report pointer: fine, so check the platform too
    const ua = navigator.userAgent || "";
    const uaMobile = navigator.userAgentData ? navigator.userAgentData.mobile : false;
    if (uaMobile || /Android|iPhone|iPad|iPod|Mobile/i.test(ua)) return true;
    if (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1) return true;
    return Boolean(navigator.maxTouchPoints > 0 && !mm("(pointer: fine)"));
  }

  // Single pane (list <-> chat) on phones; two panes from ~700px wide (unfolded foldables, tablets either way).
  function isSinglePaneViewport() {
    return window.innerWidth < 700 || window.innerHeight < 500; // phones (incl. landscape) single; unfolded foldables & tablets two-pane
  }

  function syncNativePhoneShell() {
    if (!els.app) return;
    const native = isNativeTouchDevice();
    const nativePhone = native && isSinglePaneViewport();
    els.app.classList.toggle("is-native", native);
    els.app.classList.toggle("is-native-phone", nativePhone);
    if (native) {
      // follow the real screen (rotation included) instead of the saved mockup mode
      els.app.classList.remove("mode-desktop", "mode-tablet", "mode-phone");
      els.app.classList.add(nativePhone ? "mode-phone" : "mode-tablet");
    }
    els.app.classList.toggle("is-gas", IS_GAS);
    els.app.classList.toggle("pane-chat", state.mobilePane === "chat");
    els.app.classList.toggle("pane-list", state.mobilePane !== "chat");
  }

  /* 방 전환 */
  function selectRoom(roomId, openMobileChat = true, restoring = false) {
    els.messengerBody.classList.remove("chat-closed");
    state.activeRoom = roomId;
    if (BASE_ROOMS[roomId]) {
      safeSetStorage(ROOM_STORAGE_KEY, roomId);
    }
    if (openMobileChat) {
      state.mobilePane = "chat";
      if (IS_GAS && !restoring && (isSinglePaneViewport() || gasPage === "profileCard" || state.device === "phone")) {
        rememberGasPage("room", gasPage === "room" || gasPage === "profileCard");
      }
      els.messengerBody.classList.remove("mobile-view-list");
      els.messengerBody.classList.add("mobile-view-chat");
    }
    syncNativePhoneShell();
    markRoomSeenLocally(roomId);
    renderChatHeaderAndComposer();
    renderRoomList();
    renderMessages({ forceScrollBottom: true });
    syncBossReadForActiveRoom();
  }

  function showRoomList() {
    state.mobilePane = "list";
    els.messengerBody.classList.remove("mobile-view-chat");
    els.messengerBody.classList.add("mobile-view-list");
    syncNativePhoneShell();
  }

  /* 기기 모드 전환 */
  function setDeviceMode(mode) {
    const valid = ["desktop", "tablet", "phone"].includes(mode) ? mode : "desktop";
    const vp = els.messageViewport;
    const atEnd = vp && vp.scrollHeight - vp.scrollTop - vp.clientHeight < 90;
    state.device = valid;
    safeSetStorage(DEVICE_STORAGE_KEY, valid);

    els.app.classList.remove("mode-desktop", "mode-tablet", "mode-phone");
    els.app.classList.add(`mode-${valid}`);

    if (atEnd) requestAnimationFrame(() => { vp.scrollTop = vp.scrollHeight; });
    els.deviceBtns.forEach((btn) => {
      const active = btn.dataset.device === valid;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    syncNativePhoneShell();
    if (els.msgInput) {
      renderChatHeaderAndComposer();
    }
    enforceModeMinWindow();
  }

  // Smallest inner size that still shows the whole mockup for each mode (frame + bezel + toolbar).
  // Width never below 700: style.css drops the mockup and the mode switcher under 700px (isSinglePaneViewport).
  const MODE_MIN_INNER = { phone: [700, 760], tablet: [900, 760], desktop: [1000, 640] };
  let minWindowTimer = 0;

  function growToModeMin() {
    const min = MODE_MIN_INNER[state.device];
    if (!min) return;
    const needW = Math.max(0, min[0] - window.innerWidth);
    const needH = Math.max(0, min[1] - window.innerHeight);
    if (!needW && !needH) return;
    const maxW = (window.screen && window.screen.availWidth) || Infinity;
    const maxH = (window.screen && window.screen.availHeight) || Infinity;
    try {
      window.resizeTo(Math.min(maxW, window.outerWidth + needW), Math.min(maxH, window.outerHeight + needH));
    } catch (_) { /* not allowed here */ }
  }

  // App window (--app) only: grow back to the chosen mode's size instead of squashing the frame.
  // Windows ignores resizeTo while the user is still dragging the border, so retry once the drag stops.
  // Browsers ignore resizeTo in normal tabs, so this is a no-op there; real touch devices are skipped.
  function enforceModeMinWindow() {
    if (IS_GAS || isNativeTouchDevice()) return;
    growToModeMin();
    // a held drag sends no resize event after release, so keep checking (two number compares per tick)
    if (!minWindowTimer) minWindowTimer = setInterval(growToModeMin, 700);
  }

  /* AI 프로필 모달 */
  function openProfileModal(aiId) {
    const ag = state.agents[aiId];
    if (!ag) return;
    state.profileModalAiId = aiId;
    if (IS_GAS && gasPage !== "profileCard") rememberGasPage("profileCard");
    applyAvatarImg(els.profileModalAvatar, aiId);
    els.profileModalName.textContent = ag.name;
    els.profileModalTitle.textContent = ag.title;
    els.profileModalEngine.textContent = ag.engine;
    els.profileModalDot.className = "status-dot" + (ag.alive ? " is-alive" : "");
    els.profileModalStatusText.textContent = ag.alive ? "대기 중" : "꺼짐";
    els.profileModalStatus.title = ag.status_note || "";
    els.profileModalLastSeen.textContent = ag.last_seen
      ? `최근 활동: ${ag.last_seen}`
      : ag.status_note || "";
    els.profileModalBackdrop.hidden = false;
    els.closeProfileModalBtn.focus();
  }

  function closeProfileModal(skipHistory = false) {
    els.profileModalBackdrop.hidden = true;
    state.profileModalAiId = null;
    if (IS_GAS && skipHistory !== true && gasPage === "profileCard") gasBack();
  }

  /* 아이콘 고르기 모달 */
  function setIconPickerMsg(text, isErr) {
    if (!els.iconPickerMsg) return;
    els.iconPickerMsg.textContent = text || "";
    els.iconPickerMsg.classList.toggle("is-error", Boolean(isErr));
  }

  async function ensureIconCatalog() {
    if (state.iconCatalog) return state.iconCatalog;
    try {
      const resp = await fetch("/static/icons/index.json", { cache: "no-store" });
      if (resp.ok) {
        state.iconCatalog = await resp.json();
        return state.iconCatalog;
      }
    } catch (_) {}
    state.iconCatalog = { brands: [], mascots: [] };
    return state.iconCatalog;
  }

  function refreshAllAvatars() {
    const list = Object.values(state.agents || {});
    configureRooms(list);
    renderHeaderAgentPills();
    renderRoomList();
    renderChatHeaderAndComposer();
    renderMessages();
    if (state.profileModalAiId && els.profileModalAvatar) {
      applyAvatarImg(els.profileModalAvatar, state.profileModalAiId);
    }
  }

  async function saveAvatarChoice(aiId, avatarVal) {
    setIconPickerMsg("저장 중...", false);
    try {
      const resp = await fetch("/api/prefs/avatar", {
        method: "POST",
        headers: buildPostHeaders(),
        body: JSON.stringify({ agent: aiId, avatar: avatarVal }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.ok) {
        setIconPickerMsg(data.error || "아이콘을 저장하지 못했습니다.", true);
        return;
      }
      state.avatars = Object.assign(Object.create(null), data.avatars || {});
      refreshAllAvatars();
      closeIconPicker();
      showToast("아이콘을 바꿨습니다.");
    } catch (_) {
      setIconPickerMsg("네트워크 오류가 발생했습니다.", true);
    }
  }

  async function uploadAvatarFile(aiId, file) {
    if (!file) return;
    const ext = (file.name || "").split(".").pop().toLowerCase();
    if (!["png", "jpg", "jpeg", "webp"].includes(ext)) {
      setIconPickerMsg("PNG, JPG, WebP 파일만 올릴 수 있습니다.", true);
      return;
    }
    if (file.size > 512 * 1024) {
      setIconPickerMsg("이미지 크기는 512KB 이하여야 합니다.", true);
      return;
    }
    setIconPickerMsg("이미지 올리는 중...", false);
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const resp = await fetch("/api/avatars/upload", {
          method: "POST",
          headers: buildPostHeaders(),
          body: JSON.stringify({
            agent: aiId,
            filename: file.name,
            data_base64: String(reader.result || ""),
          }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || !data.ok) {
          setIconPickerMsg(data.error || "이미지를 올리지 못했습니다.", true);
          return;
        }
        state.avatars = Object.assign(Object.create(null), data.avatars || {});
        refreshAllAvatars();
        closeIconPicker();
        showToast("내 이미지를 적용했습니다.");
      } catch (_) {
        setIconPickerMsg("업로드 중 네트워크 오류가 발생했습니다.", true);
      }
    };
    reader.onerror = () => setIconPickerMsg("파일을 읽지 못했습니다.", true);
    reader.readAsDataURL(file);
  }

  function renderIconPickerGrid() {
    if (!els.iconPickerGrid) return;
    const grid = els.iconPickerGrid;
    grid.textContent = "";
    const cat = state.iconCatalog || { brands: [], mascots: [] };
    const q = (els.iconSearchInput ? els.iconSearchInput.value : "").trim().toLowerCase();
    const tab = state.iconPickerTab || "brands";
    const aiId = state.iconPickerAiId;
    const curVal = (aiId && state.avatars && state.avatars[aiId]) || (defaultBrandForAgent(aiId) ? "brand:" + defaultBrandForAgent(aiId) : "badge");

    const addCard = (label, imgSrc, val, isMono) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "icon-choice-card" + (curVal === val ? " is-selected" : "");
      btn.setAttribute("role", "option");
      btn.setAttribute("aria-selected", curVal === val ? "true" : "false");
      const img = document.createElement("img");
      img.className = "icon-choice-thumb" + (isMono ? " is-mono-brand" : "");
      img.src = imgSrc;
      img.alt = label;
      const span = document.createElement("span");
      span.className = "icon-choice-name";
      span.textContent = label;
      btn.appendChild(img);
      btn.appendChild(span);
      btn.addEventListener("click", () => saveAvatarChoice(aiId, val));
      grid.appendChild(btn);
    };

    if (tab === "badge") {
      const ag = state.agents[aiId];
      const name = ag ? ag.name : (state.userName || "사용자");
      const idx = ag ? Math.max(1, Object.keys(state.agents).indexOf(aiId) + 1) : 0;
      addCard("기본 배지", badge(name, idx), "badge", false);
      return;
    }

    const items = tab === "mascots" ? (cat.mascots || []) : (cat.brands || []);
    const prefix = tab === "mascots" ? "mascot:" : "brand:";
    const filtered = items.filter((item) => {
      if (!q) return true;
      const hay = [item.id, item.name].concat(item.keywords || []).join(" ").toLowerCase();
      return hay.includes(q);
    });
    if (!filtered.length) {
      const empty = document.createElement("p");
      empty.className = "field-help";
      empty.textContent = "검색 결과가 없습니다.";
      grid.appendChild(empty);
      return;
    }
    filtered.forEach((item) => {
      addCard(item.name, `/static/icons/${item.file}`, `${prefix}${item.id}`, Boolean(item.mono));
    });
  }

  async function openIconPicker(aiId) {
    if (!aiId || !els.iconPickerModalBackdrop) return;
    state.iconPickerAiId = aiId;
    state.iconPickerTab = "brands";
    if (els.iconSearchInput) els.iconSearchInput.value = "";
    setIconPickerMsg("", false);
    document.querySelectorAll(".icon-tab-btn").forEach((b) => {
      const active = b.dataset.iconTab === "brands";
      b.classList.toggle("is-active", active);
      b.setAttribute("aria-selected", active ? "true" : "false");
    });
    els.iconPickerModalBackdrop.hidden = false;
    await ensureIconCatalog();
    renderIconPickerGrid();
    if (els.iconSearchInput) els.iconSearchInput.focus();
  }

  function closeIconPicker() {
    if (!els.iconPickerModalBackdrop) return;
    els.iconPickerModalBackdrop.hidden = true;
    state.iconPickerAiId = null;
  }

  let lastRoomTrigger;
  function openRoomModal(editRid) {
    lastRoomTrigger = document.activeElement;
    if (!els.roomModalBackdrop) return;
    const agentList = Object.values(state.agents || {});
    state.roomModalEditRid = editRid || null;
    if (els.roomModalMsg) els.roomModalMsg.textContent = "";

    const existing = editRid ? BASE_ROOMS["room:" + editRid] : null;
    if (!existing && agentList.length < 2) {
      els.roomModalTitle.textContent = "새 단톡방 만들기";
      els.roomNeedTwoBox.hidden = false;
      els.roomModalForm.hidden = true;
      els.roomModalBackdrop.hidden = false;
      if (!els.app.contains(els.roomModalBackdrop)) els.app.inert = true;
      els.closeRoomModalBtn.focus();
      return;
    }

    els.roomNeedTwoBox.hidden = true;
    els.roomModalForm.hidden = false;
    els.roomModalTitle.textContent = existing ? "단톡방 관리 (초대 · 내보내기 · 이름)" : "새 단톡방 만들기";
    els.roomNameInput.value = existing ? existing.name : "";
    els.roomSaveBtn.textContent = existing ? "저장" : "만들기";
    els.roomDeleteBtn.hidden = !existing;

    const selectedSet = new Set(existing ? (existing.members || []) : agentList.map((a) => a.id));
    els.roomMembersList.textContent = "";
    agentList.forEach((ag) => {
      const lbl = document.createElement("label");
      lbl.className = "room-member-item";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = ag.id;
      cb.checked = selectedSet.has(ag.id);
      const img = document.createElement("img");
      img.className = "room-member-avatar";
      applyAvatarImg(img, ag.id);
      img.alt = "";
      const sp = document.createElement("span");
      sp.className = "room-member-name";
      sp.textContent = ag.engine ? `${ag.name} (${ag.engine})` : ag.name;
      lbl.appendChild(cb);
      lbl.appendChild(img);
      lbl.appendChild(sp);
      els.roomMembersList.appendChild(lbl);
    });

    els.roomModalBackdrop.hidden = false;
    if (!els.app.contains(els.roomModalBackdrop)) els.app.inert = true;
    els.roomNameInput.focus();
  }

  function closeRoomModal() {
    if (!els.roomModalBackdrop) return;
    els.roomModalBackdrop.hidden = true;
    els.app.inert = false;
    const trigger = lastRoomTrigger?.isConnected ? lastRoomTrigger : els.newGroupRoomBtn;
    trigger?.focus();
    state.roomModalEditRid = null;
  }

  /* 서버 폴링 (메시지 + 에이전트 상태) */
  async function fetchAgents() {
    try {
      const res = await apiCall("/api/agents");
      if (res.status === 401) {
        if (window.__2GTalkGate) window.__2GTalkGate.onUnauthorized();
        return;
      }
      if (!res.ok) return;
      let list;
      if (IS_GAS) {
        const seenMap = (res.data && res.data.last_seen) || {};
        gasSeenIds = Object.keys(seenMap).filter((id) => /^[a-z0-9][a-z0-9_.-]{0,39}$/.test(id));
        list = gasAgents.map((ag) => {
          const ts = seenMap[ag.id] || "";
          const tsMs = ts ? Date.parse(ts.replace(" ", "T")) : 0;
          const alive = Boolean(tsMs && (Date.now() - tsMs) < 15 * 60 * 1000);
          return Object.assign({}, ag, { alive, last_seen: ts, status_note: "최근 메시지 기준" });
        });
      } else {
        list = res.data;
      }
      if (!Array.isArray(list)) return;
      configureRooms(list);
      if (!BASE_ROOMS[state.activeRoom] && !state.activeRoom.startsWith("all-")) state.activeRoom = getDefaultRoomId();
      renderHeaderAgentPills();
      renderRoomList();
      renderChatHeaderAndComposer();
      if (state.profileModalAiId) {
        openProfileModal(state.profileModalAiId);
      }
    } catch (_) {
      /* 오프라인 처리는 메시지 폴링에서 일괄 수행 */
    }
  }

  function setOfflineState(isOffline) {
    if (!isOffline) {
      state.pollDelayMs = POLL_BASE_MS;
      els.offlineBanner.hidden = true;
      return;
    }
    const secText = (state.pollDelayMs / 1000).toFixed(state.pollDelayMs % 1000 === 0 ? 0 : 1);
    els.offlineBannerText.textContent = `서버 연결 끊김 — 다시 시도 중(${secText}초)`;
    els.offlineBanner.hidden = false;
  }

  function isDndActive(n) {
    if (!n || !n.dnd_enabled) return false;
    const parseMin = (hhmm) => {
      const m = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm || ""));
      return m ? (Number(m[1]) * 60 + Number(m[2])) : 0;
    };
    const now = new Date();
    const cur = now.getHours() * 60 + now.getMinutes();
    const s = parseMin(n.dnd_start || "23:00");
    const e = parseMin(n.dnd_end || "07:00");
    if (s === e) return true;
    return s < e ? (cur >= s && cur < e) : (cur >= s || cur < e);
  }

  const VOICE_SOUND_IDS = new Set(["tugitok_woman", "tugitok_baby", "tugitok_man", "tugitok_grandpa"]);
  function playAlertTone(soundId, volPct) {
    if (!soundId || soundId === "silent" || !state.soundUnlocked) return;
    let url;
    if (IS_GAS) {
      const sMap = (BOOT && BOOT.sounds_data) || {};
      url = sMap[soundId] || sMap.tugitok || "";
      if (!url) return;
    } else {
      url = soundId.startsWith("custom:")
        ? "/api/sounds/" + encodeURIComponent(soundId.slice(7))
        : VOICE_SOUND_IDS.has(soundId)
          ? `/static/sounds/voice/${encodeURIComponent(soundId)}.wav`
          : `/static/sounds/${encodeURIComponent(soundId)}.wav`;
    }
    try {
      const a = new Audio(url);
      a.volume = Math.max(0, Math.min(1, Number(volPct ?? 80) / 100));
      a.play().catch(() => {});
    } catch (_) {}
  }

  function notifyNewMessages(list) {
    const n = state.notifications || {};
    if (!n.enabled || !Array.isArray(list)) return;
    const dnd = isDndActive(n);
    const allowUrgent = n.dnd_allow_urgent !== false;
    const ov = n.overrides || {};

    list.forEach((msg) => {
      if (!msg || !msg.id || state.notifiedIds.has(msg.id)) return;
      state.notifiedIds.add(msg.id);
      if (msg.from_code === "boss") return;
      const urgent = Boolean(msg.urgent || msg.kind === "baton");
      if (dnd && !(urgent && allowUrgent)) return;

      const sid = ov[msg.room_id] || ov[msg.from_code] || (urgent ? (n.urgent_sound || "alarm") : (n.sound || "tugitok"));
      playAlertTone(sid, n.volume ?? 80);

      if (n.browser_notify && document.hidden && "Notification" in window && Notification.permission === "granted") {
        try {
          const sender = (state.agents[msg.from_code] && state.agents[msg.from_code].name) || msg.from || "CANA";
          new Notification(urgent ? `[긴급] ${sender}` : sender, {
            body: String(msg.msg || "").slice(0, 120),
          });
        } catch (_) {}
      }
    });
  }

  function updateNotifyUnlockBanner() {
    if (!els.notifyUnlockBar) return;
    const enabled = Boolean(state.notifications && state.notifications.enabled);
    els.notifyUnlockBar.hidden = !enabled || state.soundUnlocked;
  }

  async function pollOnce(options) {
    const opts = options || {};
    const useCursor = opts.fullReload ? "" : state.cursor;
    const qs = new URLSearchParams({ days: String(state.days) });
    if (useCursor) {
      qs.set("since", useCursor);
    }

    try {
      let data;
      if (IS_GAS) {
        const res = await apiCall("messages", {
          days: state.days,
          since: useCursor,
          agent_ids: Object.keys(state.agents || {}),
        });
        if (!res.ok) throw new Error((res.data && res.data.error) || "GAS 오류");
        data = res.data;
      } else {
        const resp = await fetch(`/api/messages?${qs.toString()}`, { cache: "no-store" });
        if (resp.status === 401) {
          if (window.__2GTalkGate) window.__2GTalkGate.onUnauthorized();
          return;
        }
        if (!resp.ok) {
          throw new Error(`HTTP ${resp.status}`);
        }
        data = await resp.json();
      }
      setOfflineState(false);

      if (data.unchanged) {
        return;
      }

      const prevLastId = state.messages.length > 0 ? state.messages[state.messages.length - 1].id : "";
      state.cursor = data.cursor || "";
      state.hasMoreDays = Boolean(data.has_more_days);
      state.roomsMeta = data.rooms || {};
      state.customRooms = Array.isArray(data.custom_rooms) ? data.custom_rooms : [];
      state.hasLegacyAll = Boolean(data.has_legacy_all);

      if (Array.isArray(data.messages)) {
        state.messages = data.messages;
        if (IS_GAS) applyGasNames();
        pruneConfirmedOptimisticMsgs();
      }
      configureRooms(Object.values(state.agents || {}));
      if (!BASE_ROOMS[state.activeRoom] && !state.activeRoom.startsWith("all-")) {
        state.activeRoom = getDefaultRoomId();
      }

      const newLastId = state.messages.length > 0 ? state.messages[state.messages.length - 1].id : "";
      const hasNew = Boolean(state.initialLoaded && newLastId && newLastId !== prevLastId);

      // 첫 로드 시 모든 방의 기존 문자를 읽음 기준선으로 초기화(과거 기록에 가짜 배지 방지)
      if (!state.initialLoaded) {
        state.messages.forEach((m) => { if (m && m.id) state.notifiedIds.add(m.id); });
        Object.keys(BASE_ROOMS).forEach((rid) => {
          if (!rid.startsWith("boss-") && !safeGetStorage(SEEN_PREFIX + rid, "")) {
            markRoomSeenLocally(rid);
          }
        });
      } else if (hasNew) {
        notifyNewMessages(state.messages);
      }
      if (chatVisible()) markRoomSeenLocally(state.activeRoom);

      renderRoomList();
      renderChatHeaderAndComposer();
      renderMessages({
        forceScrollBottom: !state.initialLoaded || opts.forceScrollBottom,
        prependDays: opts.prependDays,
        hasNewMessages: hasNew,
      });

      state.initialLoaded = true;
      syncBossReadForActiveRoom();
    } catch (_) {
      setOfflineState(true);
      state.pollDelayMs = Math.min(POLL_MAX_MS, state.pollDelayMs * 2);
    }
  }

  function currentPollIntervalMs() {
    if (state.burstPollsLeft > 0) {
      state.burstPollsLeft -= 1;
      return state.burstIntervalMs || 1500;
    }
    if (IS_GAS) {
      return document.hidden ? GAS_POLL_HIDDEN_MS : GAS_POLL_VISIBLE_MS;
    }
    return state.pollDelayMs;
  }

  function triggerBurstPoll(count, intervalMs) {
    state.burstPollsLeft = Math.max(state.burstPollsLeft || 0, count || 3);
    state.burstIntervalMs = intervalMs || 1500;
    if (state.pollTimer) clearTimeout(state.pollTimer);
    state.pollTimer = setTimeout(async () => {
      await pollOnce({ fullReload: true });
      scheduleNextPoll();
    }, 1200);
  }

  function makeNowTs() {
    const d = new Date();
    const p = (n) => (n < 10 ? "0" : "") + n;
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  }

  function createOptimisticEntry(roomId, msgText, urgent, extra) {
    const rInfo = getRoomInfo(roomId);
    return Object.assign({
      id: `opt-${Date.now()}-${++state.optSeq}`,
      room: roomId,
      ts: makeNowTs(),
      ts_ms: Date.now(),
      from: state.userName || "사용자",
      from_code: "boss",
      to: rInfo.name || "",
      to_code: rInfo.sendTo || "",
      msg: msgText,
      file: "",
      kind: urgent ? "baton" : "text",
      boss: true,
      via_mobile: IS_GAS,
      unread_count: 0,
      recipients: [],
      _optState: "sending",
    }, extra || {});
  }

  function scheduleNextPoll() {
    if (state.pollTimer) clearTimeout(state.pollTimer);
    if (IS_GAS && els.app.hidden) return;
    state.pollTimer = setTimeout(async () => {
      state.pollCount += 1;
      await pollOnce();
      if (state.pollCount % AGENT_POLL_EVERY === 0) {
        await fetchAgents();
      }
      scheduleNextPoll();
    }, currentPollIntervalMs());
  }

  /* 메시지 발송 & 실패 시 입력창 복원 / 재시도 */
  function autoResizeInput() {
    const ta = els.msgInput;
    ta.style.height = "40px";
    const sh = ta.scrollHeight;
    const nextH = Math.min(120, Math.max(40, sh));
    ta.style.height = nextH + "px";
    ta.style.overflowY = sh > 120 ? "auto" : "hidden";
  }

  async function sendPayload(payload, existingOpt) {
    if (!ensureBossPinIfRequired()) {
      els.msgInput.value = payload.msg;
      autoResizeInput();
      return;
    }
    els.sendErrorBar.hidden = true;
    if (state.urgentMode) {
      state.urgentMode = false;
      syncUrgentButton();
    }

    const rInfo = getRoomInfo(state.activeRoom);
    const opt = existingOpt || createOptimisticEntry(state.activeRoom, payload.msg, payload.urgent, { _payload: payload });
    opt._optState = "sending";
    opt._err = "";
    if (!existingOpt) state.optimisticMsgs.push(opt);
    renderMessages({ forceScrollBottom: true });

    try {
      const res = await apiCall("/api/send", payload, { method: "POST" });
      if (!res.ok) {
        const reason = (res.data && res.data.error) || `HTTP ${res.status}`;
        if (res.status === 403 && state.pinRequired) {
          state.bossPin = "";
        }
        throw new Error(reason);
      }

      const realId = (res.data && res.data.id) || "";
      if (realId) {
        opt._confirmedId = realId;
        opt.id = realId;
      }
      opt._optState = "sent";
      opt.unread_count = Math.max(1, rInfo.memberCount ? rInfo.memberCount - 1 : 1);
      state.lastFailedPayload = null;
      renderMessages({ forceScrollBottom: true });
      triggerBurstPoll(3, 1500);
    } catch (err) {
      opt._optState = "failed";
      opt._err = IS_GAS ? "연결 상태를 확인하세요." : err.message || "네트워크 오류";
      state.lastFailedPayload = payload;
      renderMessages({ preserveScroll: true });
      showToast(`전송 실패 (${opt._err}) — 말풍선 옆 [재시도]를 눌러 주세요.`);
    } finally {
      els.msgInput.focus();
    }
  }

  const ALLOWED_EXTS = new Set([
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic",
    ".pdf", ".txt", ".md", ".csv", ".json", ".log",
    ".docx", ".xlsx", ".pptx", ".hwp", ".hwpx", ".odt",
    ".zip", ".7z",
    ".mp3", ".wav", ".ogg", ".m4a", ".mp4", ".mov", ".webm",
  ]);
  const BLOCKED_EXTS = new Set([
    ".exe", ".bat", ".cmd", ".ps1", ".ps1xml", ".vbs", ".js", ".msi", ".scr", ".lnk",
    ".dll", ".com", ".jar", ".sh", ".reg", ".hta", ".pif", ".cpl", ".msc",
    ".url", ".appref-ms", ".iso", ".vhd", ".chm", ".msix", ".application",
    ".docm", ".xlsm", ".pptm", ".html", ".htm", ".svg",
  ]);

  function renderAttachQueue() {
    if (!els.attachQueueBar) return;
    els.attachQueueBar.textContent = "";
    if (!state.pendingFiles.length) {
      els.attachQueueBar.hidden = true;
      return;
    }
    els.attachQueueBar.hidden = false;
    state.pendingFiles.forEach((file, idx) => {
      const chip = document.createElement("span");
      chip.className = "attach-chip";
      const label = document.createElement("span");
      label.textContent = `${file.name} (${Math.max(1, Math.round(file.size / 1024))}KB)`;
      const rm = document.createElement("button");
      rm.type = "button";
      rm.className = "attach-chip-remove";
      rm.textContent = "×";
      rm.setAttribute("aria-label", `${file.name} 첨부 취소`);
      rm.addEventListener("click", () => {
        state.pendingFiles.splice(idx, 1);
        renderAttachQueue();
      });
      chip.appendChild(label);
      chip.appendChild(rm);
      els.attachQueueBar.appendChild(chip);
    });
  }

  function queueAttachments(fileList) {
    const incoming = Array.from(fileList || []);
    const maxBytes = IS_GAS ? (10 * 1024 * 1024) : (25 * 1024 * 1024);
    const maxFiles = IS_GAS ? 1 : 5;
    for (const f of incoming) {
      if (state.pendingFiles.length >= maxFiles) {
        showToast(IS_GAS ? "핸드폰에서는 한 번에 1개 파일만 첨부할 수 있습니다." : "한 번에 최대 5개까지 첨부할 수 있습니다.");
        break;
      }
      const lower = (f.name || "").replace(/[. ]+$/, "").toLowerCase();
      const parts = lower.split(".");
      const lastExt = parts.length > 1 ? "." + parts[parts.length - 1] : "";
      if (!lastExt || !ALLOWED_EXTS.has(lastExt) || parts.slice(1).some((ext) => BLOCKED_EXTS.has("." + ext))) {
        showToast(`허용되지 않는 파일 형식입니다: ${f.name}`);
        continue;
      }
      if (f.size > maxBytes) {
        showToast(`${Math.round(maxBytes / (1024 * 1024))}MB 이하 파일만 첨부할 수 있습니다: ${f.name}`);
        continue;
      }
      state.pendingFiles.push(f);
    }
    renderAttachQueue();
  }

  function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result || ""));
      r.onerror = () => reject(new Error("파일을 읽지 못했습니다."));
      r.readAsDataURL(file);
    });
  }

  async function sendWithAttachments(toVal, text, urgent, existingOpt) {
    const filesSnap = existingOpt && existingOpt._attachFiles ? existingOpt._attachFiles : state.pendingFiles.slice();
    if (!existingOpt) {
      state.pendingFiles = [];
      renderAttachQueue();
    }
    const labelTxt = text || `[첨부] ${filesSnap.map((f) => f.name).join(", ")}`;
    const opt = existingOpt || createOptimisticEntry(state.activeRoom, labelTxt, urgent, {
      _isAttach: true,
      _attachFiles: filesSnap,
      _toVal: toVal,
      _rawText: text,
      _urgent: urgent,
    });
    opt._optState = "sending";
    if (!existingOpt) state.optimisticMsgs.push(opt);
    renderMessages({ forceScrollBottom: true });

    if (IS_GAS) {
      try {
        const f = filesSnap[0];
        const b64 = await readFileAsDataUrl(f);
        const res = await apiCall("send", {
          to: toVal,
          msg: text,
          urgent: Boolean(urgent),
          attachment: { name: f.name, data_base64: b64 },
        }, { method: "POST" });
        if (!res.ok) throw new Error((res.data && res.data.error) || "파일 첨부 전송 실패");
        if (res.data && res.data.id) {
          opt._confirmedId = res.data.id;
          opt.id = res.data.id;
        }
        opt._optState = "sent";
        opt.unread_count = 1;
        renderMessages({ forceScrollBottom: true });
        triggerBurstPoll(3, 1500);
      } catch (err) {
        opt._optState = "failed";
        opt._err = "첨부 파일과 연결 상태를 확인하세요.";
        renderMessages({ preserveScroll: true });
        showToast(opt._err);
      }
      return;
    }
    const fd = new FormData();
    fd.append("to", toVal);
    fd.append("msg", text);
    fd.append("kind", urgent ? "baton" : "text");
    filesSnap.forEach((f) => fd.append("file", f, f.name));
    const hdrs = {};
    if (state.token) hdrs["X-2G-Token"] = state.token;
    try {
      const resp = await fetch("/api/upload", { method: "POST", headers: hdrs, body: fd });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.ok) throw new Error(data.error || "파일 첨부 전송 실패");
      const firstSent = Array.isArray(data.messages) && data.messages[0];
      if (firstSent && firstSent.id) {
        opt._confirmedId = firstSent.id;
        opt.id = firstSent.id;
      }
      opt._optState = "sent";
      renderMessages({ forceScrollBottom: true });
      triggerBurstPoll(2, 1200);
    } catch (err) {
      opt._optState = "failed";
      opt._err = (err && err.message) || "네트워크 오류";
      renderMessages({ preserveScroll: true });
      showToast(opt._err);
    }
  }

  function handleFormSubmit(ev) {
    ev.preventDefault();
    const rInfo = getRoomInfo(state.activeRoom);
    if (!rInfo.writable) return;

    const text = els.msgInput.value.replace(/\r\n/g, "\n").trim();
    if (state.pendingFiles.length > 0) {
      const urgent = state.urgentMode;
      els.msgInput.value = "";
      autoResizeInput();
      sendWithAttachments(rInfo.sendTo, text, urgent);
      return;
    }
    if (!text) return;

    const payload = {
      to: rInfo.sendTo,
      msg: text,
      urgent: state.urgentMode,
    };
    els.msgInput.value = "";
    autoResizeInput();
    sendPayload(payload);
  }

  function syncUrgentButton() {
    els.urgentToggleBtn.classList.toggle("is-urgent", state.urgentMode);
    els.urgentToggleBtn.setAttribute("aria-pressed", state.urgentMode ? "true" : "false");
  }

  function bindEvents() {
    // 기기 3종 토글 및 창 크기 변경 시 placeholder 동기화
    els.deviceBtns.forEach((btn) => {
      btn.addEventListener("click", () => setDeviceMode(btn.dataset.device));
    });
    window.addEventListener("resize", () => {
      syncNativePhoneShell();
      renderChatHeaderAndComposer();
      enforceModeMinWindow();
    });

    // 핸드폰 뒤로가기 버튼 (대화창 -> 방 목록)
    document.getElementById("closeChat").addEventListener("click", () => {
      els.messengerBody.classList.add("chat-closed");
      els.mobileBackBtn.click();
      renderRoomList();
      els.roomList.focus();
    });
    els.mobileBackBtn.addEventListener("click", () => {
      if (IS_GAS && gasPage === "room") gasBack();
      else showRoomList();
    });

    // 이전 대화 하루 더 보기
    els.moreDaysBtn.addEventListener("click", async () => {
      state.days += 1;
      await pollOnce({ fullReload: true, prependDays: true });
    });

    // 스크롤 시 새 문자 버튼 자동 숨김
    els.messageViewport.addEventListener("scroll", () => {
      if (isViewportNearBottom()) {
        els.newMsgJumpBtn.hidden = true;
      }
    });

    els.newMsgJumpBtn.addEventListener("click", scrollToBottom);

    // 긴급 바통 토글
    els.urgentToggleBtn.addEventListener("click", () => {
      state.urgentMode = !state.urgentMode;
      syncUrgentButton();
      els.msgInput.focus();
    });

    // 입력창 Enter 전송 / Shift+Enter 줄바꿈
    els.msgInput.addEventListener("input", autoResizeInput);
    els.msgInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
        ev.preventDefault();
        els.composerForm.requestSubmit();
      }
    });

    els.composerForm.addEventListener("submit", handleFormSubmit);

    // 실패 재전송 버튼
    els.retrySendBtn.addEventListener("click", () => {
      if (!state.lastFailedPayload) return;
      const retryPayload = state.lastFailedPayload;
      if (els.msgInput.value.trim() === retryPayload.msg) {
        els.msgInput.value = "";
        autoResizeInput();
      }
      sendPayload(retryPayload);
    });

    // 방 목록 키보드 탐색 (↑ / ↓ / Enter)
    els.roomList.addEventListener("keydown", (ev) => {
      if (!state.orderedRoomIds.length) return;
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        state.focusedRoomIdx = (state.focusedRoomIdx + 1) % state.orderedRoomIds.length;
        renderRoomList();
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        state.focusedRoomIdx =
          (state.focusedRoomIdx - 1 + state.orderedRoomIds.length) % state.orderedRoomIds.length;
        renderRoomList();
      } else if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        const rid = state.orderedRoomIds[state.focusedRoomIdx];
        if (rid) selectRoom(rid);
      }
    });

    // 프로필 모달 닫기 및 버튼 2종
    els.closeProfileModalBtn.addEventListener("click", closeProfileModal);
    els.profileModalBackdrop.addEventListener("click", (ev) => {
      if (ev.target === els.profileModalBackdrop) closeProfileModal();
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && !els.profileModalBackdrop.hidden) {
        closeProfileModal();
      }
    });

    els.profileDirectChatBtn.addEventListener("click", () => {
      const aid = state.profileModalAiId;
      closeProfileModal(true);
      if (aid) selectRoom(`boss-${aid}`, true);
    });

    els.profileAllChatsBtn.addEventListener("click", () => {
      const aid = state.profileModalAiId;
      closeProfileModal(true);
      if (aid) selectRoom(`all-${aid}`, true);
    });

    if (els.profileChangeIconBtn) {
      els.profileChangeIconBtn.addEventListener("click", () => {
        if (state.profileModalAiId) openIconPicker(state.profileModalAiId);
      });
    }
    if (!IS_GAS && els.profileModalAvatar) {
      els.profileModalAvatar.style.cursor = "pointer";
      els.profileModalAvatar.title = "클릭해서 아이콘 바꾸기";
      els.profileModalAvatar.addEventListener("click", () => {
        if (state.profileModalAiId) openIconPicker(state.profileModalAiId);
      });
    }
    if (els.closeIconPickerBtn) {
      els.closeIconPickerBtn.addEventListener("click", closeIconPicker);
    }
    if (els.iconPickerModalBackdrop) {
      els.iconPickerModalBackdrop.addEventListener("click", (ev) => {
        if (ev.target === els.iconPickerModalBackdrop) closeIconPicker();
      });
    }
    if (els.iconSearchInput) {
      els.iconSearchInput.addEventListener("input", renderIconPickerGrid);
    }
    document.querySelectorAll(".icon-tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.iconPickerTab = btn.dataset.iconTab || "brands";
        document.querySelectorAll(".icon-tab-btn").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        });
        renderIconPickerGrid();
      });
    });
    if (els.iconUploadBtn && els.iconUploadInput) {
      els.iconUploadBtn.addEventListener("click", () => {
        els.iconUploadInput.value = "";
        els.iconUploadInput.click();
      });
      els.iconUploadInput.addEventListener("change", () => {
        const file = els.iconUploadInput.files && els.iconUploadInput.files[0];
        if (file && state.iconPickerAiId) {
          uploadAvatarFile(state.iconPickerAiId, file);
        }
      });
    }
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && els.iconPickerModalBackdrop && !els.iconPickerModalBackdrop.hidden) {
        closeIconPicker();
      } else if (ev.key === "Escape" && els.roomModalBackdrop && !els.roomModalBackdrop.hidden) {
        closeRoomModal();
      }
    });
    if (els.newGroupRoomBtn) {
      els.newGroupRoomBtn.addEventListener("click", () => openRoomModal(null));
    }
    if (els.closeRoomModalBtn) {
      els.closeRoomModalBtn.addEventListener("click", closeRoomModal);
      document.getElementById("cancelRoom").addEventListener("click", closeRoomModal);
      els.roomModalBackdrop.addEventListener("keydown", (ev) => {
        if (ev.key !== "Tab") return;
        const controls = Array.from(els.roomModalBackdrop.querySelectorAll("input, button"))
          .filter((item) => item.offsetWidth && !item.disabled);
        const first = controls[0];
        const last = controls[controls.length - 1];
        if (document.activeElement === (ev.shiftKey ? first : last)) {
          ev.preventDefault();
          (ev.shiftKey ? last : first)?.focus();
        }
      });
    }
    if (els.roomModalBackdrop) {
      els.roomModalBackdrop.addEventListener("click", (ev) => {
        if (ev.target === els.roomModalBackdrop) closeRoomModal();
      });
    }
    if (els.roomGoAgentsBtn) {
      els.roomGoAgentsBtn.addEventListener("click", () => {
        closeRoomModal();
        if (window.__2GTalkGate && window.__2GTalkGate.openSettings) {
          window.__2GTalkGate.openSettings("agents");
        }
      });
    }
    if (els.roomModalForm) {
      els.roomModalForm.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const name = (els.roomNameInput.value || "").trim();
        const members = Array.from(els.roomMembersList.querySelectorAll("input:checked")).map((cb) => cb.value);
        if (!name) {
          els.roomModalMsg.textContent = "단톡방 이름을 입력해 주세요.";
          return;
        }
        if (members.length < 2) {
          els.roomModalMsg.textContent = "참여할 AI를 2명 이상 선택해 주세요.";
          return;
        }
        const editRid = state.roomModalEditRid;
        const url = editRid ? "/api/rooms/update" : "/api/rooms/create";
        const payload = editRid ? { rid: editRid, name, members } : { name, members };
        try {
          const resp = await fetch(url, {
            method: "POST",
            headers: buildPostHeaders(),
            body: JSON.stringify(payload),
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.ok) {
            els.roomModalMsg.textContent = data.error || "저장하지 못했습니다.";
            return;
          }
          state.customRooms = Array.isArray(data.rooms) ? data.rooms : [];
          configureRooms(Object.values(state.agents || {}));
          closeRoomModal();
          if (data.room && data.room.rid) {
            selectRoom("room:" + data.room.rid);
          } else {
            renderRoomList();
            renderChatHeaderAndComposer();
          }
          showToast(editRid ? "단톡방 설정을 저장했습니다." : "새 단톡방을 만들었습니다.");
        } catch (_) {
          els.roomModalMsg.textContent = "네트워크 오류가 발생했습니다.";
        }
      });
    }
    if (els.roomDeleteBtn) {
      els.roomDeleteBtn.addEventListener("click", async () => {
        const rid = state.roomModalEditRid;
        if (!rid) return;
        try {
          const resp = await fetch("/api/rooms/delete", {
            method: "POST",
            headers: buildPostHeaders(),
            body: JSON.stringify({ rid }),
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.ok) {
            els.roomModalMsg.textContent = data.error || "삭제하지 못했습니다.";
            return;
          }
          state.customRooms = Array.isArray(data.rooms) ? data.rooms : [];
          closeRoomModal();
          configureRooms(Object.values(state.agents || {}));
          if (state.activeRoom === "room:" + rid) {
            state.activeRoom = getDefaultRoomId();
          }
          renderRoomList();
          renderChatHeaderAndComposer();
          renderMessages({ forceScrollBottom: true });
          showToast("단톡방을 삭제했습니다.");
        } catch (_) {
          els.roomModalMsg.textContent = "네트워크 오류가 발생했습니다.";
        }
      });
    }
    if (els.unlockNotifyBtn) {
      els.unlockNotifyBtn.addEventListener("click", () => {
        state.soundUnlocked = true;
        if (!IS_GAS) {
          try {
            const a = new Audio("/static/sounds/silent.wav");
            a.volume = 0;
            a.play().catch(() => {});
          } catch (_) {}
        } else if (BOOT && BOOT.sounds_data && BOOT.sounds_data.tugitok) {
          try {
            const a = new Audio(BOOT.sounds_data.tugitok);
            a.volume = 0;
            a.play().catch(() => {});
          } catch (_) {}
        }
        updateNotifyUnlockBanner();
        showToast("알림음이 켜졌습니다.");
      });
    }
    if (els.attachBtn && els.attachInput) {
      els.attachBtn.addEventListener("click", () => {
        els.attachInput.value = "";
        els.attachInput.click();
      });
      els.attachInput.addEventListener("change", () => {
        queueAttachments(els.attachInput.files);
      });
    }
    if (els.msgInput) {
      els.msgInput.addEventListener("paste", (ev) => {
        const items = ev.clipboardData && ev.clipboardData.files;
        if (items && items.length > 0) {
          queueAttachments(items);
        }
      });
    }
    if (els.composerForm) {
      const area = els.composerForm.closest(".composer-area") || els.composerForm;
      area.addEventListener("dragover", (ev) => {
        ev.preventDefault();
        area.classList.add("is-dragover");
      });
      area.addEventListener("dragleave", () => area.classList.remove("is-dragover"));
      area.addEventListener("drop", (ev) => {
        ev.preventDefault();
        area.classList.remove("is-dragover");
        if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length > 0) {
          queueAttachments(ev.dataTransfer.files);
        }
      });
    }
  }

  function stopChatPolling() {
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
  }

  async function startChatScreen() {
    if (!state.chatBooted) {
      state.chatBooted = true;
      const savedDevice = safeGetStorage(DEVICE_STORAGE_KEY, "desktop");
      setDeviceMode(savedDevice);
      updateDeviceClock();
      setInterval(updateDeviceClock, 15000);
      bindEvents();
    }
    const logoutBtn = document.getElementById("logoutBtn");
    if (logoutBtn) logoutBtn.hidden = !state.authEnabled;

    AVATAR_URLS.boss = resolveAvatarUrl("boss", state.userName || "사용자", 0);
    syncNativePhoneShell();
    updateNotifyUnlockBanner();
    await fetchAgents();
    const savedRoom = safeGetStorage(ROOM_STORAGE_KEY, "");
    state.activeRoom = (savedRoom && BASE_ROOMS[savedRoom]) ? savedRoom : getDefaultRoomId();
    renderHeaderAgentPills();
    renderChatHeaderAndComposer();
    renderRoomList();
    await pollOnce({ fullReload: true, forceScrollBottom: true });
    if (!BASE_ROOMS[state.activeRoom]) {
      state.activeRoom = getDefaultRoomId();
      renderRoomList();
      renderChatHeaderAndComposer();
      renderMessages({ forceScrollBottom: true });
    }
    scheduleNextPoll();
  }

  cacheDom();
  state.token = readToken();

  window.__2GTalkChat = {
    state,
    readToken,
    buildPostHeaders,
    safeGetStorage,
    safeSetStorage,
    setDeviceMode,
    startChatScreen,
    stopChatPolling,
    openIconPicker,
    deviceStorageKey: DEVICE_STORAGE_KEY,
  };

  function applyGasTheme(pref) {
    const valid = ["light", "dark", "system"].includes(pref) ? pref : "system";
    const resolved = valid === "system"
      ? (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")
      : valid;
    document.documentElement.dataset.themePref = valid;
    document.documentElement.dataset.theme = resolved;
    safeSetStorage("2gtalk_theme", valid);
    const iconUri = BOOT.avatars_data?.["app_" + resolved];
    if (iconUri) {
      const fav = document.getElementById("app-favicon") || document.createElement("link");
      fav.id = "app-favicon";
      fav.rel = "icon";
      fav.href = iconUri;
      if (!fav.isConnected) document.head.append(fav);
    }
    document.querySelectorAll(".js-theme-icon").forEach((el) => {
      el.classList.toggle("ms-light_mode", resolved === "dark");
      el.classList.toggle("ms-dark_mode", resolved !== "dark");
    });
  }

  const gasEl = (id) => document.getElementById(id);
  const gasPeopleKey = "2gtalk_people_" + (BOOT.agents || []).map((a) => a.id).join(",");
  let gasAgents = BOOT.agents || [];
  let gasSeenIds = [];
  let gasIcons = {};
  let gasPane = "";
  let gasPage = "list";

  function applyGasNames() {
    for (const msg of state.messages) {
      msg.from = msg.from_code === "boss" ? state.userName : state.agents[msg.from_code]?.name || msg.from;
    }
  }

  function showGasScreen(view) {
    gasEl("splash").hidden = true;
    gasEl("gasSetupView").hidden = view !== "setup";
    gasEl("gasSettingsView").hidden = view !== "settings";
    els.app.hidden = view !== "chat";
  }

  // Keep the URL (including any pairing parameters) out of navigation state.
  function rememberGasPage(page, replace = false) {
    gasPage = page;
    try {
      history[replace ? "replaceState" : "pushState"]({ cana: page, room: state.activeRoom, agent: state.profileModalAiId }, "");
    } catch (_) { /* embedded browsers may disable history */ }
  }

  function gasBack(exit = false) {
    const levels = exit && gasPane && history.state?.cana === gasPane ? 2 : 1;
    if (history.state?.cana === gasPage && gasPage !== "list") {
      history.go(-levels);
    } else if (gasPane && !exit) {
      openGasSettings();
    } else {
      restoreGasPage({ cana: gasPage === "room" ? "list" : state.mobilePane === "chat" ? "room" : "list" });
    }
  }

  function restoreGasPage(entry) {
    if (!state.chatBooted || !gasEl("gasSetupView").hidden) return;
    gasPage = entry?.cana || "list";
    closeProfileModal(true);
    if (gasPage === "settings" || gasEl("gasSettingsView").querySelector('[data-pane="' + CSS.escape(gasPage) + '"]')) {
      openGasSettings(gasPage === "settings" ? "" : gasPage);
      return;
    }
    gasPane = "";
    showGasScreen("chat");
    if (gasPage === "room") {
      const room = BASE_ROOMS[entry.room] || entry.room?.startsWith("all-") ? entry.room : state.activeRoom;
      selectRoom(room, true, true);
    } else if (gasPage === "profileCard" && state.agents[entry.agent]) {
      openProfileModal(entry.agent);
    } else if (gasPage === "list") {
      showRoomList();
    }
    scheduleNextPoll();
  }

  function avatarChoices(id) {
    const row = document.createElement("div");
    row.className = "gas-avatar-choices";
    row.setAttribute("role", "group");
    row.setAttribute("aria-label", "아이콘 선택");
    const choices = [...new Set([...Object.keys(gasIcons), ...Object.keys(BOOT.avatars_data || {})])]
      .filter((v) => /^(brand|mascot|custom):/.test(v));
    const current = state.avatars[id] || (defaultBrandForAgent(id) ? "brand:" + defaultBrandForAgent(id) : "badge");
    row.dataset.avatar = choices.includes(current) ? current : "badge";
    for (const value of ["badge", ...choices]) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.setAttribute("aria-pressed", String(row.dataset.avatar === value));
      if (value === "badge") btn.textContent = "첫 글자";
      else {
        const img = document.createElement("img");
        img.src = BOOT.avatars_data[value];
        img.alt = gasIcons[value]?.name || (value.startsWith("custom:") ? "사용자 이미지" : value.split(":")[1]);
        btn.title = img.alt;
        btn.append(img);
      }
      btn.onclick = () => {
        row.querySelector('[aria-pressed=true]').setAttribute("aria-pressed", "false");
        row.dataset.avatar = value;
        btn.setAttribute("aria-pressed", "true");
      };
      row.append(btn);
    }
    return row;
  }

  function appendGasAgent(agent) {
    const row = gasEl("gasAgentFields").content.firstElementChild.cloneNode(true);
    const { preset, agentId: id, displayName: name, role, customRole } = row.elements;
    const options = new Map(BOOT.agents.map((a) => [a.id, a]));
    for (const key of gasSeenIds) {
      if (!options.has(key)) options.set(key, { id: key, name: key });
    }
    for (const a of gasAgents) options.set(a.id, a);
    preset.add(new Option("AI를 선택하세요", ""));
    for (const a of options.values()) {
      const label = a.name === a.id ? a.id : a.name + " (" + a.id + ")";
      preset.add(new Option(label, a.id));
    }
    preset.add(new Option("직접 입력…", "__custom"));
    preset.value = agent.id || "";
    preset.disabled = Boolean(agent.id);
    id.value = agent.id || "";
    id.disabled = true;
    name.value = agent.name || "";
    const setRole = (value) => {
      role.value = value || "";
      const custom = role.selectedIndex < 0;
      if (custom) role.value = "__custom";
      customRole.value = custom ? value : "";
      role.onchange();
    };
    role.onchange = () => {
      customRole.parentElement.hidden = role.value !== "__custom";
      customRole.required = !customRole.parentElement.hidden;
    };
    setRole(agent.engine);
    const icons = row.querySelector("details");
    icons.append(avatarChoices(id.value));
    preset.onchange = () => {
      const chosen = options.get(preset.value);
      id.disabled = id.parentElement.hidden = preset.value !== "__custom";
      id.value = chosen?.id || "";
      name.value = chosen?.name || "";
      setRole(chosen?.engine);
      icons.querySelector(".gas-avatar-choices").replaceWith(avatarChoices(id.value));
      if (!id.disabled) id.focus();
    };
    const remove = document.createElement("button");
    remove.className = "btn-danger-ghost";
    remove.type = "button";
    remove.textContent = "삭제";
    const cancel = document.createElement("button");
    cancel.className = "btn-secondary";
    cancel.type = "button";
    cancel.textContent = "취소";
    cancel.hidden = true;
    remove.onclick = () => {
      if (!cancel.hidden || !agent.id) return row.remove();
      cancel.hidden = false;
      remove.textContent = "목록에서 삭제할까요?";
    };
    cancel.onclick = () => { cancel.hidden = true; remove.textContent = "삭제"; };
    row.append(remove, cancel);
    gasEl("gasAgentsList").append(row);
    if (!agent.id) preset.focus();
  }

  function openGasSettings(pane = "") {
    gasPane = pane;
    stopChatPolling();
    showGasScreen("settings");
    const view = gasEl("gasSettingsView");
    view.classList.toggle("has-pane", Boolean(pane));
    gasEl("gasSettingsAlert").hidden = true;
    view.querySelectorAll(".settings-tab").forEach((btn) => btn.classList.toggle("is-active", btn.dataset.tab === pane));
    view.querySelectorAll(".settings-pane").forEach((el) => { el.hidden = el.dataset.pane !== pane; });
    gasEl("gasHeading").textContent = pane ? view.querySelector(".settings-pane:not([hidden]) h2").textContent : "설정";
    if (pane === "profile") {
      gasEl("gasUserName").value = state.userName;
      gasEl("gasProfileAvatar").replaceChildren(avatarChoices("boss"));
    } else if (pane === "agents") {
      gasEl("gasAgentsList").replaceChildren();
      gasAgents.forEach(appendGasAgent);
    } else if (pane === "display") {
      gasEl("gasThemeSelect").value = document.documentElement.dataset.themePref || "system";
      gasEl("gasFontSize").value = document.documentElement.dataset.fontSize || "medium";
    } else if (pane === "notifications") {
      gasEl("gasNotifyEnabled").checked = Boolean(state.notifications.enabled);
      gasEl("gasVolume").value = state.notifications.volume ?? 80;
      gasEl("gasSoundSelect").value = state.notifications.sound || "tugitok";
    }
    window.scrollTo(0, 0);
  }

  function saveGasPeople(pane) {
    const avatars = Object.assign(Object.create(null), state.avatars);
    let userName = state.userName;
    let agents = gasAgents;
    if (pane === "profile") {
      userName = gasEl("gasUserName").value.trim();
      if (!userName) return "표시 이름을 입력하세요.";
      avatars.boss = gasEl("gasProfileAvatar").firstElementChild.dataset.avatar;
    } else {
      agents = [];
      const seen = new Set(["boss", "group", "user", "system", "all"]);
      for (const row of gasEl("gasAgentsList").children) {
        const fields = row.elements;
        const id = fields.agentId.value.trim().toLowerCase();
        const name = fields.displayName.value.trim();
        const engine = fields.role.value === "__custom" ? fields.customRole.value.trim() : fields.role.value;
        if (!name || !/^[a-z0-9][a-z0-9_.-]{0,39}$/.test(id) || seen.has(id)) {
          return "이름과 중복되지 않는 영문·숫자 AI ID를 확인하세요.";
        }
        seen.add(id);
        agents.push({ ...gasAgents.find((a) => a.id === id), id, name, engine });
        avatars[id] = row.querySelector(".gas-avatar-choices").dataset.avatar;
      }
      if (!agents.length) return "대화할 AI를 한 명 이상 남겨 주세요.";
    }
    localStorage.setItem(gasPeopleKey, JSON.stringify({ userName, avatars, agents }));
    state.userName = userName;
    gasAgents = agents;
    state.avatars = avatars;
    configureRooms(agents.map((a) => ({ ...state.agents[a.id], ...a })));
    applyGasNames();
    if (!BASE_ROOMS[state.activeRoom]) state.activeRoom = getDefaultRoomId();
    renderHeaderAgentPills();
    renderRoomList();
    renderChatHeaderAndComposer();
    renderMessages({ preserveScroll: true });
  }

  async function saveGasSettings(event) {
    event.preventDefault();
    const form = event.target;
    const pane = form.dataset.pane;
    const submit = form.querySelector(".btn-primary");
    const alert = gasEl("gasSettingsAlert");
    submit.disabled = true;
    let error;
    try {
      if (pane === "profile" || pane === "agents") {
        error = saveGasPeople(pane);
      } else {
        const patch = pane === "display"
          ? { theme: gasEl("gasThemeSelect").value, font_size: gasEl("gasFontSize").value }
          : { notifications: { ...state.notifications, enabled: gasEl("gasNotifyEnabled").checked,
              sound: gasEl("gasSoundSelect").value, volume: Number(gasEl("gasVolume").value) } };
        const res = await apiCall("prefs", patch);
        if (!res.ok) throw new Error();
        if (patch.theme) {
          applyGasTheme(patch.theme);
          document.documentElement.dataset.fontSize = patch.font_size;
        } else {
          state.notifications = patch.notifications;
          updateNotifyUnlockBanner();
        }
      }
    } catch (_) { error = "저장하지 못했습니다. 브라우저 저장 권한과 연결을 확인하세요."; }
    submit.disabled = false;
    if (gasPane !== pane) return;
    alert.className = "inline-banner " + (error ? "is-error" : "is-success");
    alert.textContent = error || "설정을 저장했습니다.";
    alert.hidden = false;
    alert.scrollIntoView({ block: "nearest" });
  }

  function bindGasChromeEvents() {
    const view = gasEl("gasSettingsView");
    const nav = view.querySelector("nav");
    view.querySelectorAll(".settings-pane").forEach((pane) => {
      const btn = document.createElement("button");
      btn.className = "settings-tab";
      btn.dataset.tab = pane.dataset.pane;
      const icon = document.createElement("span");
      icon.className = "ms-icon ms-" + pane.dataset.icon;
      btn.append(icon, pane.querySelector("h2").textContent);
      btn.onclick = () => {
        rememberGasPage(btn.dataset.tab, Boolean(gasPane));
        openGasSettings(btn.dataset.tab);
      };
      nav.append(btn);
    });
    gasEl("openSettingsBtn").onclick = () => {
      rememberGasPage("settings");
      const initial = window.innerWidth > 820 ? "profile" : "";
      if (initial) rememberGasPage(initial);
      openGasSettings(initial);
    };
    gasEl("gasBack").onclick = () => gasBack();
    gasEl("gasExit").onclick = () => gasBack(true);
    gasEl("gasAddAgent").onclick = () => appendGasAgent({});
    view.addEventListener("submit", saveGasSettings);
    const sound = gasEl("gasSoundSelect");
    for (const id of Object.keys(BOOT.sounds_data || {})) sound.add(new Option(BOOT.sounds_labels?.[id] || id, id));
    sound.add(new Option("무음", "silent"));
    gasEl("newGroupRoomBtn").hidden = true;
    els.profileChangeIconBtn.hidden = true;
    state.authEnabled = false;
    window.addEventListener("popstate", (event) => restoreGasPage(event.state));
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && !els.app.hidden) {
        pollOnce();
        scheduleNextPoll();
      }
    });
  }

  function showPairStatus(message, pending = false) {
    gasEl("gasSetupAlert").textContent = message;
    gasEl("gasRecheckBtn").disabled = pending;
    showGasScreen("setup");
  }

  async function checkGasConnection(deadline = Date.now() + 120000) {
    gasEl("gasRecheckBtn").disabled = true;
    try {
      const res = await apiCall("state");
      if (!res.ok) throw new Error();
      // Only routeState_ supplies these fixed UI messages. Never echo transport errors.
      const { connected, pair_status: status, pair_message: message } = res.data;
      if (!connected) {
        if (status === "pending" && Date.now() < deadline) {
          showPairStatus(message || "PC와 연결 중…", true);
          setTimeout(() => checkGasConnection(deadline), 5000);
          return;
        }
        if (!status) return showPairStatus("연결을 기다리고 있어요.");
        const retry = "PC에서 새 QR을 만들어 다시 찍어 주세요.";
        return showPairStatus(["expired", "invalid", "failed"].includes(status) && message || retry);
      }
      const prefs = res.data.prefs || {};
      gasIcons = res.data.icons || {};
      for (const [ref, icon] of Object.entries(gasIcons)) {
        if (icon.src) BOOT.avatars_data[ref] = icon.src;
      }
      if (prefs.theme) applyGasTheme(prefs.theme);
      document.documentElement.dataset.fontSize = prefs.font_size || BOOT.font_size || "medium";
      Object.assign(state.notifications, prefs.notifications || {});
      showGasScreen("chat");
      rememberGasPage("list", true);
      await startChatScreen();
      if (status === "connected") showToast(message || "연결됨");
    } catch (_) {
      showPairStatus("연결 상태를 확인하지 못했습니다.");
    }
  }

  function bootGasApp() {
    applyGasTheme(safeGetStorage("2gtalk_theme", BOOT.theme || "light"));
    state.userName = BOOT.user_name || "사용자";
    state.notifications = { ...BOOT.notifications };
    state.avatars = Object.assign(Object.create(null), BOOT.avatars);
    try {
      const local = JSON.parse(safeGetStorage(gasPeopleKey, "null"));
      if (local?.userName && Array.isArray(local.agents) && local.agents.length) {
        state.userName = local.userName;
        gasAgents = local.agents;
        Object.assign(state.avatars, local.avatars);
      }
    } catch (_) { /* use the PC defaults */ }
    bindGasChromeEvents();
    gasEl("gasRecheckBtn").onclick = () => checkGasConnection();
    checkGasConnection();
  }

  if (IS_GAS) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bootGasApp);
    else bootGasApp();
  }
})();
