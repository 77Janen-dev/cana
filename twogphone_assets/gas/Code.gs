/* 2G Phone Google Apps Script WebApp Server
 * - Public entrypoints: doGet(e) and api(route, body) ONLY.
 * - Every helper ends with '_' so google.script.run cannot invoke them.
 * - SECRET, MOBILE_USER_KEY, MAILBOX_FOLDER_ID live ONLY in UserProperties and are NEVER returned.
 */

var PROP_SECRET_ = "TWOG_SECRET";
var PROP_MOBILE_KEY_ = "TWOG_MOBILE_USER_KEY";
var PROP_FOLDER_ID_ = "TWOG_MAILBOX_FOLDER_ID";
var PROP_PREFS_ = "TWOG_MOBILE_PREFS";
var PROP_PAIR_ = "TWOG_PAIR_PENDING";
var MAX_GAS_ATTACH_BYTES_ = 10 * 1024 * 1024;
var MAX_MSG_CHARS_ = 2000;

function doGet(e) {
  var pairCode = e && e.parameter ? String(e.parameter.pair || "") : "";
  if (pairCode) {
    try { startPair_(pairCode); } catch (_) { /* the phone sees the outcome through the state route */ }
  }
  var tpl = HtmlService.createHtmlOutputFromFile("Index");
  tpl.setTitle("2G톡 — 모바일");
  tpl.setXFrameOptionsMode(HtmlService.XFrameOptionsMode.DEFAULT);
  tpl.addMetaTag("viewport", "width=device-width, initial-scale=1.0, viewport-fit=cover");
  return tpl;
}

function api(route, body) {
  var r = String(route || "").trim();
  var req = body && typeof body === "object" ? body : {};
  try {
    if (r === "state") return routeState_();
    if (r === "connect") return routeConnect_(req);
    if (r === "reset_keys") return routeResetKeys_();
    if (r === "messages") return routeMessages_(req);
    if (r === "agents") return routeAgents_();
    if (r === "rooms") return routeRooms_();
    if (r === "send") return routeSend_(req);
    if (r === "read") return routeRead_(req);
    if (r === "prefs") return routePrefs_(req);
    return { ok: false, error: "허용되지 않은 API 경로입니다." };
  } catch (err) {
    return { ok: false, error: err && err.message ? String(err.message) : "서버 처리 오류" };
  }
}

function props_() {
  return PropertiesService.getUserProperties();
}

function creds_() {
  var p = props_();
  return {
    secret: p.getProperty(PROP_SECRET_) || "",
    mobileKey: p.getProperty(PROP_MOBILE_KEY_) || "",
    folderId: p.getProperty(PROP_FOLDER_ID_) || ""
  };
}

function loadPrefs_() {
  var raw = props_().getProperty(PROP_PREFS_);
  if (!raw) return {};
  try {
    var parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch (_) {
    return {};
  }
}

function hmacHex_(keyStr, canonStr) {
  if (!keyStr) return "";
  var sigBytes = Utilities.computeHmacSha256Signature(String(canonStr), String(keyStr), Utilities.Charset.UTF_8);
  return TwoGCore_.bytesToHex(sigBytes);
}

function sha256Hex_(bytesOrStr) {
  var digest = typeof bytesOrStr === "string"
    ? Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, bytesOrStr, Utilities.Charset.UTF_8)
    : Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, bytesOrStr);
  return TwoGCore_.bytesToHex(digest);
}

function verifyRowSig_(secret, row) {
  if (!secret || !row || typeof row.sig !== "string") return false;
  var expected = hmacHex_(secret, TwoGCore_.canonMsg(row));
  return TwoGCore_.constTimeHexEq(expected, row.sig);
}

function verifyMobileUserSig_(mobileKey, row) {
  if (!mobileKey || !row || typeof row.user_sig !== "string") return false;
  var expected = hmacHex_(mobileKey, TwoGCore_.canonMsg(row));
  return TwoGCore_.constTimeHexEq(expected, row.user_sig);
}

function newMobileId_() {
  var rnd = "";
  for (var i = 0; i < 8; i++) rnd += Math.floor(Math.random() * 16).toString(16);
  return String(Date.now()) + "000000-mobile-" + rnd;
}

function subFolder_(parent, name, createIfMissing) {
  var it = parent.getFoldersByName(name);
  if (it.hasNext()) return it.next();
  return createIfMissing ? parent.createFolder(name) : null;
}

function appendMobileRecord_(rootFolder, row, c) {
  row.sig = hmacHex_(c.secret, TwoGCore_.canonMsg(row));
  if (row.from === "user" && c.mobileKey) {
    row.user_sig = hmacHex_(c.mobileKey, TwoGCore_.canonMsg(row));
  }
  var lock = LockService.getUserLock();
  lock.waitLock(15000);
  try {
    var outboxDir = subFolder_(rootFolder, "outbox", true);
    var mobDir = subFolder_(outboxDir, "user@mobile", true);
    var fname = TwoGCore_.formatYmd(new Date(), "-") + ".jsonl";
    var line = JSON.stringify(row);
    var files = mobDir.getFilesByName(fname);
    if (files.hasNext()) {
      var f = files.next();
      var prev = f.getBlob().getDataAsString("UTF-8");
      var sep = prev && !prev.endsWith("\n") ? "\n" : "";
      f.setContent(prev + sep + line + "\n");
    } else {
      mobDir.createFile(fname, line + "\n", MimeType.PLAIN_TEXT);
    }
  } finally {
    lock.releaseLock();
  }
  return row;
}

function listRecentDatePrefixes_(days) {
  var n = Math.min(14, Math.max(1, Number(days) || 2));
  var out = {};
  var base = new Date();
  for (var i = 0; i < n; i++) {
    var d = new Date(base.getTime() - i * 86400000);
    out[TwoGCore_.formatYmd(d, "-")] = true;
  }
  return out;
}

function readOutboxLinesCached_(file) {
  var cache = CacheService.getUserCache();
  var fid = file.getId();
  var mtime = file.getLastUpdated().getTime();
  var ckey = "2gf_" + fid;
  var cachedRaw = cache.get(ckey);
  if (cachedRaw) {
    try {
      var parsed = JSON.parse(cachedRaw);
      if (parsed && parsed.m === mtime && Array.isArray(parsed.r)) return parsed.r;
    } catch (_) {}
  }
  var content = file.getBlob().getDataAsString("UTF-8");
  var lines = content.split(/\r?\n/);
  var rows = [];
  for (var i = 0; i < lines.length; i++) {
    var ln = lines[i].trim();
    if (!ln) continue;
    try {
      var obj = JSON.parse(ln);
      if (obj && typeof obj === "object" && typeof obj.id === "string") rows.push(obj);
    } catch (_) {}
  }
  try {
    var packed = JSON.stringify({ m: mtime, r: rows });
    if (packed.length < 90000) cache.put(ckey, packed, 600);
  } catch (_) {}
  return rows;
}

function loadAllRecentMessages_(rootFolder, secret, days) {
  var outbox = subFolder_(rootFolder, "outbox", false);
  if (!outbox) return [];
  var validDays = listRecentDatePrefixes_(days);
  var senders = outbox.getFolders();
  var seen = {};
  var list = [];
  while (senders.hasNext()) {
    var sFolder = senders.next();
    var files = sFolder.getFiles();
    while (files.hasNext()) {
      var f = files.next();
      var name = f.getName();
      if (!/^\d{4}-\d{2}-\d{2}/.test(name) || !name.endsWith(".jsonl")) continue;
      var prefix = name.slice(0, 10);
      if (!validDays[prefix]) continue;
      var rows = readOutboxLinesCached_(f);
      for (var i = 0; i < rows.length; i++) {
        var row = rows[i];
        if (seen[row.id]) continue;
        if (!verifyRowSig_(secret, row)) continue;
        seen[row.id] = true;
        list.push(row);
      }
    }
  }
  list.sort(function (a, b) {
    var ta = String(a.ts || "");
    var tb = String(b.ts || "");
    if (ta !== tb) return ta < tb ? -1 : 1;
    var pa = String(a.id || "").split("-")[0];
    var pb = String(b.id || "").split("-")[0];
    var na = /^\d+$/.test(pa) ? pa : "0";
    var nb = /^\d+$/.test(pb) ? pb : "0";
    if (na.length !== nb.length) return na.length - nb.length;
    return na < nb ? -1 : (na > nb ? 1 : 0);
  });
  return list;
}

function loadRooms_(rootFolder, secret) {
  var files = rootFolder.getFilesByName("rooms.json");
  if (!files.hasNext()) return {};
  var rawText = files.next().getBlob().getDataAsString("UTF-8");
  var parsed;
  try {
    parsed = JSON.parse(rawText);
  } catch (_) {
    return {};
  }
  var list = (parsed && !Array.isArray(parsed) && Array.isArray(parsed.rooms))
    ? parsed.rooms
    : (Array.isArray(parsed) ? parsed : []);
  var rooms = {};
  for (var i = 0; i < list.length; i++) {
    var r = list[i];
    if (!r || typeof r !== "object" || typeof r.rid !== "string") continue;
    var expected = hmacHex_(secret, TwoGCore_.canonRoom(r));
    if (!TwoGCore_.constTimeHexEq(expected, r.sig)) continue;
    var rid = String(r.rid).trim().toLowerCase();
    if (!/^[a-z0-9_-]{2,40}$/.test(rid)) continue;
    if (r.deleted) {
      delete rooms[rid];
      continue;
    }
    var mems = Array.isArray(r.members) ? r.members.slice() : [];
    if (mems.length < 2) continue;
    rooms[rid] = {
      rid: rid,
      name: String(r.name || rid),
      members: mems
    };
  }
  return rooms;
}

function resolveAttachmentMeta_(rootFolder, relFile, allowCode) {
  var rel = String(relFile || "").trim();
  if (!rel || rel.indexOf("\\") !== -1 || rel.indexOf(":") !== -1 || rel.indexOf("..") !== -1) {
    return { attach_name: rel, attach_blocked: true, attach_exists: false, attach_status: "blocked" };
  }
  var parts = rel.split("/").filter(function (p) { return Boolean(p); });
  if (parts.length < 2 || parts[0] !== "attachments") {
    return { attach_name: rel, attach_blocked: true, attach_exists: false, attach_status: "blocked" };
  }
  var name = parts[parts.length - 1];
  var blocked = TwoGCore_.isBlockedAttachment(name, Boolean(allowCode));
  var cur = rootFolder;
  for (var i = 0; i < parts.length - 1; i++) {
    cur = subFolder_(cur, parts[i], false);
    if (!cur) return { attach_name: name, attach_blocked: blocked, attach_exists: false, attach_status: blocked ? "blocked" : "syncing" };
  }
  var it = cur.getFilesByName(name);
  if (!it.hasNext()) return { attach_name: name, attach_blocked: blocked, attach_exists: false, attach_status: blocked ? "blocked" : "syncing" };
  var f = it.next();
  return {
    attach_name: name,
    attach_blocked: blocked,
    attach_exists: true,
    attach_status: blocked ? "blocked" : "ok",
    attach_size: f.getSize(),
    attach_url: blocked ? "" : f.getUrl()
  };
}

function routeState_() {
  var pair = resumePair_();
  if (pair && pair.pair_status !== "pending") props_().deleteProperty(PROP_PAIR_);
  var c = creds_();
  return {
    ok: true,
    connected: Boolean(c.secret && c.mobileKey && c.folderId),
    icons: c.secret && c.mobileKey && c.folderId && typeof MOBILE_ICONS_ !== "undefined" ? MOBILE_ICONS_ : {},
    secret_set: Boolean(c.secret),
    mobile_key_set: Boolean(c.mobileKey),
    folder_id_set: Boolean(c.folderId),
    pair_status: pair ? pair.pair_status : "",
    pair_message: pair ? pair.pair_message : "",
    prefs: loadPrefs_()
  };
}

function routeResetKeys_() {
  var p = props_();
  p.deleteProperty(PROP_PAIR_);
  p.deleteProperty(PROP_SECRET_);
  p.deleteProperty(PROP_MOBILE_KEY_);
  p.deleteProperty(PROP_FOLDER_ID_);
  return { ok: true, connected: false };
}

function routeConnect_(req) {
  var p = props_();
  var fid = TwoGCore_.extractFolderId(req.folder_url);
  if (!fid) return { ok: false, error: "올바른 구글 드라이브 보관함 URL 또는 폴더 ID를 입력해 주세요." };

  var folder;
  try {
    folder = DriveApp.getFolderById(fid);
    folder.getName();
  } catch (_) {
    return { ok: false, error: "보관함 폴더를 열 수 없습니다. 구글 드라이브 공유/권한과 폴더 주소를 확인하세요." };
  }

  var secret = String(req.secret || "").trim() || (p.getProperty(PROP_SECRET_) || "");
  var mobileKey = String(req.mobile_user_key || "").trim() || (p.getProperty(PROP_MOBILE_KEY_) || "");
  if (!secret || !mobileKey) {
    return { ok: false, error: "SECRET과 MOBILE_USER_KEY를 모두 붙여넣어 주세요." };
  }
  return verifyAndSaveCreds_(folder, fid, secret, mobileKey);
}

/* Verify keys against the mailbox (PC signatures + a signed round-trip probe), then persist them.
 * Shared by manual connect and QR pairing so both enforce exactly the same checks. */
function verifyAndSaveCreds_(folder, fid, secret, mobileKey) {
  var p = props_();
  var hasOutbox = Boolean(subFolder_(folder, "outbox", false));
  var hasRooms = folder.getFilesByName("rooms.json").hasNext();

  // Verify PC signature on any recent non-mobile message in outbox BEFORE saving properties
  var pcChecked = 0;
  var pcMatched = 0;
  if (hasOutbox) {
    var outbox = subFolder_(folder, "outbox", false);
    var validDays = listRecentDatePrefixes_(7);
    var sFolders = outbox.getFolders();
    while (sFolders.hasNext() && pcMatched === 0 && pcChecked < 5) {
      var sf = sFolders.next();
      if (sf.getName() === "user@mobile") continue;
      var files = sf.getFiles();
      while (files.hasNext() && pcChecked < 5) {
        var f = files.next();
        if (!f.getName().endsWith(".jsonl")) continue;
        if (!validDays[f.getName().slice(0, 10)]) continue;
        var lns = f.getBlob().getDataAsString("UTF-8").split(/\r?\n/);
        for (var i = lns.length - 1; i >= 0 && pcChecked < 5; i--) {
          var ln = lns[i].trim();
          if (!ln) continue;
          try {
            var row = JSON.parse(ln);
            if (row && typeof row.sig === "string") {
              pcChecked += 1;
              if (verifyRowSig_(secret, row)) pcMatched += 1;
            }
          } catch (_) {}
        }
      }
    }
  }

  if (pcChecked > 0 && pcMatched === 0) {
    return {
      ok: false,
      status: "key_mismatch",
      error: "키 불일치: PC 보관함의 기존 문자 서명과 입력한 SECRET이 다릅니다. PC `/mobile-setup`에서 다시 복사해 주세요."
    };
  }

  // Write a harmless mobile-signed round-trip read marker and verify both signatures
  var c = { secret: secret, mobileKey: mobileKey, folderId: fid };
  var probeRow = {
    id: newMobileId_() + "-r",
    ts: TwoGCore_.formatTs(new Date()),
    from: "user",
    to: "",
    msg: "",
    file: "",
    kind: "read",
    ref: []
  };
  var written = appendMobileRecord_(folder, probeRow, c);
  var selfOk = verifyRowSig_(secret, written) && verifyMobileUserSig_(mobileKey, written);
  if (!selfOk) {
    return {
      ok: false,
      status: "self_verify_failed",
      error: "핸드폰 서명 왕복 검증에 실패했습니다. 키를 다시 확인해 주세요."
    };
  }

  // Persist credentials ONLY after PC + probe verification succeed
  p.setProperty(PROP_FOLDER_ID_, fid);
  p.setProperty(PROP_SECRET_, secret);
  p.setProperty(PROP_MOBILE_KEY_, mobileKey);

  return {
    ok: selfOk,
    status: pcChecked > 0 ? "connected" : "connected_no_pc_msgs",
    has_outbox: hasOutbox,
    has_rooms: hasRooms,
    pc_checked: pcChecked,
    pc_matched: pcMatched,
    self_verified: selfOk,
    message: pcChecked > 0
      ? "연결됨 — PC 서명 일치 확인 및 핸드폰 서명 왕복 검증 완료"
      : "폴더 연결 및 핸드폰 서명 왕복 검증 완료 (PC 문자가 아직 없어 PC 서명 대조는 첫 대화 후 확인됩니다)"
  };
}

/* ---------- One-time QR pairing (PC writes 2g-pair-<sha16>.json into the Drive mailbox) ---------- */
var PAIR_MSG_ = {
  connected: "연결됐어요. 이제 바로 문자를 주고받을 수 있습니다.",
  pending: "PC와 연결하는 중입니다… (드라이브 동기화를 기다리는 중, 최대 2분)",
  expired: "연결 QR이 만료됐어요. PC의 CANA에서 [폰 연결 QR 만들기]를 다시 눌러 주세요.",
  invalid: "연결 QR이 올바르지 않아요. PC의 CANA에서 QR을 다시 만들어 주세요.",
  failed: "연결 확인에 실패했어요. PC의 CANA에서 QR을 다시 만들어 주세요."
};
var PAIR_PENDING_MS_ = 2 * 60 * 1000;

function pairResult_(status, extra) {
  var r = { ok: status === "connected", pair_status: status, pair_message: PAIR_MSG_[status] || "" };
  if (extra) for (var k in extra) r[k] = extra[k];
  return r;
}

function tryPair_(code) {
  if (!TwoGCore_.isPairCode(code)) return pairResult_("invalid");
  var hash = TwoGCore_.bytesToHex(
    Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, code, Utilities.Charset.UTF_8));
  // hash is hex-only, so the query cannot be injected; 'me' in owners rejects files shared by others.
  var it = DriveApp.searchFiles("title = '2g-pair-" + hash.slice(0, 16) + ".json' and 'me' in owners and trashed = false");
  if (!it.hasNext()) return pairResult_("pending");
  var f = it.next();
  var data = null;
  try { data = JSON.parse(f.getBlob().getDataAsString("UTF-8")); } catch (_) {}
  if (!data || !TwoGCore_.constTimeHexEq(String(data.code_sha256 || ""), hash)) return pairResult_("invalid");
  if (!(Number(data.expires_ms) > Date.now())) {
    f.setTrashed(true);
    return pairResult_("expired");
  }
  var parents = f.getParents();
  if (!parents.hasNext()) return pairResult_("invalid");
  var folder = parents.next();
  var res = verifyAndSaveCreds_(folder, folder.getId(), String(data.secret || ""), String(data.mobile_user_key || ""));
  if (!res.ok) return pairResult_("failed");
  f.setTrashed(true); // single use
  return pairResult_("connected");
}

function startPair_(code) {
  var p = props_();
  var c = creds_();
  var wasConnected = Boolean(c.secret && c.mobileKey && c.folderId);
  p.setProperty(PROP_PAIR_, JSON.stringify({ code: code, until: Date.now() + PAIR_PENDING_MS_ }));
  var r = tryPair_(code);
  // A home-screen shortcut keeps the spent ?pair= URL: on an already-connected phone, ignore it quietly.
  if (wasConnected && r.pair_status !== "connected") {
    p.deleteProperty(PROP_PAIR_);
    return;
  }
  finishPair_(p, r);
}

/* Called from state polls: retries a pending pairing until Drive sync delivers the file. */
function resumePair_() {
  var p = props_();
  var raw = p.getProperty(PROP_PAIR_);
  if (!raw) return null;
  var st = null;
  try { st = JSON.parse(raw); } catch (_) {}
  if (!st || !st.code) { p.deleteProperty(PROP_PAIR_); return null; }
  if (st.result) return st.result;
  if (Date.now() > Number(st.until)) {
    var timeout = pairResult_("expired");
    finishPair_(p, timeout);
    return timeout;
  }
  var r = tryPair_(String(st.code));
  finishPair_(p, r);
  return r;
}

function finishPair_(p, r) {
  if (r.pair_status === "pending") return;
  // Keep only the outcome (no code) so the phone can show it once; cleared on the next state read.
  p.setProperty(PROP_PAIR_, JSON.stringify({ code: "-", result: { pair_status: r.pair_status, pair_message: r.pair_message } }));
}

function routeMessages_(req) {
  var c = creds_();
  if (!c.secret || !c.folderId) return { ok: false, error: "초기 연결 설정이 필요합니다." };
  var folder = DriveApp.getFolderById(c.folderId);
  var days = Math.min(14, Math.max(1, Number(req.days) || 2));
  var rows = loadAllRecentMessages_(folder, c.secret, days);
  var roomsMap = loadRooms_(folder, c.secret);
  var prefs = loadPrefs_();
  var allowCode = Boolean(prefs.allow_code);

  var receipts = {};
  var i;
  for (i = 0; i < rows.length; i++) {
    var rr = rows[i];
    if (rr.kind === "read" && Array.isArray(rr.ref)) {
      for (var j = 0; j < rr.ref.length; j++) {
        var refId = rr.ref[j];
        if (typeof refId !== "string") continue;
        if (!receipts[refId]) receipts[refId] = {};
        receipts[refId][rr.from] = rr.ts;
      }
    }
  }

  var knownNames = { user: (prefs.user_name || "사용자"), system: "2G톡" };
  var agentHints = Array.isArray(req.agent_ids) ? req.agent_ids : [];
  for (i = 0; i < agentHints.length; i++) {
    var aid = String(agentHints[i] || "").trim().toLowerCase();
    if (aid && !knownNames[aid]) knownNames[aid] = aid;
  }
  Object.keys(roomsMap).forEach(function (rid) {
    (roomsMap[rid].members || []).forEach(function (m) {
      if (!knownNames[m]) knownNames[m] = m;
    });
  });
  for (i = 0; i < rows.length; i++) {
    var f0 = String(rows[i].from || "");
    if (f0 && !knownNames[f0]) knownNames[f0] = f0;
  }

  var messages = [];
  var rooms = {};
  var hasLegacyAll = false;
  for (i = 0; i < rows.length; i++) {
    var row = rows[i];
    if (row.kind === "read") continue;
    var sender = String(row.from || "");
    var target = String(row.to || "");
    if (!sender || !target) continue;
    var targets;
    if (target === "all") {
      hasLegacyAll = true;
      targets = Object.keys(knownNames).filter(function (k) { return k !== sender && k !== "system"; });
    } else if (target.indexOf("room:") === 0) {
      var rm = roomsMap[target.slice(5)];
      if (!rm) continue;
      var mems = (rm.members || []).slice();
      if (mems.indexOf("user") === -1) mems.push("user");
      targets = mems.filter(function (k) { return k !== sender; });
    } else {
      targets = [target];
    }

    var reads = receipts[row.id] || {};
    var rec = targets.map(function (k) {
      return {
        to: k === "user" ? "boss" : k,
        to_label: knownNames[k] || k,
        read: Boolean(reads[k]),
        read_at: reads[k] || ""
      };
    });
    var unread = rec.filter(function (r0) { return !r0.read; }).length;
    var rid = TwoGCore_.roomId(sender, target);
    var msgObj = {
      id: row.id,
      ts: row.ts,
      ts_ms: Date.parse(String(row.ts || "").replace(" ", "T")) || 0,
      from: knownNames[sender] || sender,
      from_code: sender === "user" ? "boss" : sender,
      to: target.indexOf("room:") === 0 && roomsMap[target.slice(5)] ? roomsMap[target.slice(5)].name : (knownNames[target] || target),
      to_code: target === "user" ? "boss" : target,
      room: rid,
      msg: String(row.msg || ""),
      file: String(row.file || ""),
      kind: (row.kind === "baton" || row.kind === "urgent") ? "baton" : "text",
      boss: sender === "user",
      via_mobile: sender === "user" && (String(row.id || "").indexOf("-mobile-") !== -1 || verifyMobileUserSig_(c.mobileKey, row)),
      unread_count: unread,
      total_targets: rec.length,
      recipients: rec
    };
    if (msgObj.file) {
      var attMeta = resolveAttachmentMeta_(folder, msgObj.file, allowCode);
      Object.keys(attMeta).forEach(function (ak) { msgObj[ak] = attMeta[ak]; });
    }
    messages.push(msgObj);
    if (!rooms[rid]) rooms[rid] = { unread: 0, pending_ai: 0 };
    if (targets.indexOf("user") !== -1 && !reads.user) rooms[rid].unread += 1;
    rooms[rid].pending_ai += rec.filter(function (r1) { return r1.to !== "boss" && !r1.read; }).length;
    rooms[rid].last_msg = msgObj.msg.slice(0, 120);
    rooms[rid].last_ts = row.ts;
    rooms[rid].last_ts_ms = msgObj.ts_ms;
    rooms[rid].last_from = msgObj.from;
    rooms[rid].last_from_code = msgObj.from_code;
  }

  var customRoomsList = Object.keys(roomsMap).map(function (k) { return roomsMap[k]; });
  var cursorSeed = messages.length + "|" + (messages.length ? messages[messages.length - 1].id : "") + "|" + Object.keys(receipts).length + "|" + customRoomsList.length;
  var cursor = sha256Hex_(cursorSeed).slice(0, 24);
  if (req.since && req.since === cursor) {
    return {
      ok: true,
      cursor: cursor,
      unchanged: true,
      messages: [],
      rooms: rooms,
      custom_rooms: customRoomsList,
      has_legacy_all: hasLegacyAll,
      days: days,
      has_more_days: false
    };
  }
  return {
    ok: true,
    cursor: cursor,
    unchanged: false,
    messages: messages,
    rooms: rooms,
    custom_rooms: customRoomsList,
    has_legacy_all: hasLegacyAll,
    days: days,
    has_more_days: days < 14
  };
}

function routeAgents_() {
  var c = creds_();
  if (!c.secret || !c.folderId) return { ok: true, agents: [] };
  var folder = DriveApp.getFolderById(c.folderId);
  var rows = loadAllRecentMessages_(folder, c.secret, 2);
  var lastSeen = {};
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    if (r.from && r.from !== "user" && r.from !== "system") {
      lastSeen[r.from] = r.ts;
    }
  }
  return { ok: true, last_seen: lastSeen };
}

function routeRooms_() {
  var c = creds_();
  if (!c.secret || !c.folderId) return { ok: true, rooms: [] };
  var folder = DriveApp.getFolderById(c.folderId);
  var rm = loadRooms_(folder, c.secret);
  return { ok: true, rooms: Object.keys(rm).map(function (k) { return rm[k]; }) };
}

function routeSend_(req) {
  var c = creds_();
  if (!c.secret || !c.mobileKey || !c.folderId) {
    return { ok: false, error: "먼저 보관함과 키 연결을 완료해 주세요." };
  }
  var toVal = String(req.to || "").trim().toLowerCase();
  if (!toVal || toVal === "all" || toVal === "user" || toVal === "system") {
    return { ok: false, error: "허용되지 않은 수신자입니다." };
  }
  var folder = DriveApp.getFolderById(c.folderId);
  if (toVal.indexOf("room:") === 0) {
    var rooms = loadRooms_(folder, c.secret);
    if (!rooms[toVal.slice(5)]) return { ok: false, error: "존재하지 않거나 서명되지 않은 단톡방입니다." };
  } else if (!/^[a-z0-9][a-z0-9_.-]{0,39}$/.test(toVal)) {
    return { ok: false, error: "올바르지 않은 수신자 ID입니다." };
  }

  var msgClean = String(req.msg || "").replace(/\r\n/g, "\n").trim();
  var att = req.attachment && typeof req.attachment === "object" ? req.attachment : null;
  if (!att && (msgClean.length < 1 || msgClean.length > MAX_MSG_CHARS_)) {
    return { ok: false, error: "메시지는 1~2000자여야 합니다." };
  }
  if (msgClean.length > MAX_MSG_CHARS_) {
    return { ok: false, error: "메시지는 2000자 이하여야 합니다." };
  }

  var msgId = newMobileId_();
  var fileRel = "";
  var fhash = "";
  var fsize = null;

  if (att) {
    var rawName = String(att.name || "");
    var cleanName = TwoGCore_.sanitizeAttachmentFilename(rawName);
    if (TwoGCore_.isBlockedAttachment(cleanName, false)) {
      return { ok: false, error: "허용되지 않는 첨부 파일 형식입니다: " + cleanName };
    }
    var b64 = String(att.data_base64 || "");
    var commaIdx = b64.indexOf(",");
    if (commaIdx !== -1 && b64.slice(0, 20).toLowerCase().indexOf("data:") === 0) {
      b64 = b64.slice(commaIdx + 1);
    }
    if (!b64 || b64.length > 14500000) {
      return { ok: false, error: "첨부 파일은 10MB 이하여야 합니다." };
    }
    var bytes = Utilities.base64Decode(b64);
    if (!bytes.length || bytes.length > MAX_GAS_ATTACH_BYTES_) {
      return { ok: false, error: "첨부 파일 크기는 1B~10MB여야 합니다." };
    }
    var dayCompact = TwoGCore_.formatYmd(new Date(), "");
    var attRoot = subFolder_(folder, "attachments", true);
    var dayDir = subFolder_(attRoot, dayCompact, true);
    var msgDir = subFolder_(dayDir, msgId, true);
    var blob = Utilities.newBlob(bytes, "application/octet-stream", cleanName);
    msgDir.createFile(blob);
    fileRel = "attachments/" + dayCompact + "/" + msgId + "/" + cleanName;
    fhash = sha256Hex_(bytes);
    fsize = bytes.length;
    if (!msgClean) msgClean = "[첨부] " + cleanName;
  }

  var row = {
    id: msgId,
    ts: TwoGCore_.formatTs(new Date()),
    from: "user",
    to: toVal,
    msg: msgClean,
    file: fileRel,
    kind: req.urgent ? "baton" : "text"
  };
  if (fhash) row.fhash = fhash;
  if (fsize !== null) row.fsize = fsize;

  appendMobileRecord_(folder, row, c);
  return { ok: true, sent: 1, id: row.id };
}

function routeRead_(req) {
  var c = creds_();
  if (!c.secret || !c.folderId) return { ok: true, read_count: 0 };
  var roomTarget = String(req.room || "").trim();
  if (!roomTarget) return { ok: true, read_count: 0 };
  var folder = DriveApp.getFolderById(c.folderId);
  var rows = loadAllRecentMessages_(folder, c.secret, 2);
  var readByUser = {};
  var i;
  for (i = 0; i < rows.length; i++) {
    if (rows[i].kind === "read" && rows[i].from === "user" && Array.isArray(rows[i].ref)) {
      for (var j = 0; j < rows[i].ref.length; j++) readByUser[rows[i].ref[j]] = true;
    }
  }
  var roomsMap = loadRooms_(folder, c.secret);
  var pendingIds = [];
  for (i = 0; i < rows.length; i++) {
    var r = rows[i];
    if (r.kind === "read" || r.from === "user" || readByUser[r.id]) continue;
    var to = String(r.to || "");
    var isTarget = to === "user" || to === "all" || (to.indexOf("room:") === 0 && Boolean(roomsMap[to.slice(5)]));
    if (!isTarget) continue;
    if (TwoGCore_.roomId(r.from, to) === roomTarget) pendingIds.push(r.id);
  }
  if (!pendingIds.length) return { ok: true, read_count: 0 };
  appendMobileRecord_(folder, {
    id: newMobileId_() + "-r",
    ts: TwoGCore_.formatTs(new Date()),
    from: "user",
    to: "",
    msg: "",
    file: "",
    kind: "read",
    ref: pendingIds
  }, c);
  return { ok: true, read_count: pendingIds.length };
}

function routePrefs_(req) {
  var cur = loadPrefs_();
  if (typeof req.theme === "string" && ["system", "light", "dark"].indexOf(req.theme) !== -1) {
    cur.theme = req.theme;
  }
  if (typeof req.font_size === "string" && ["small", "medium", "large"].indexOf(req.font_size) !== -1) {
    cur.font_size = req.font_size;
  }
  if (req.notifications && typeof req.notifications === "object") {
    cur.notifications = req.notifications;
  }
  var serialized = JSON.stringify(cur);
  if (serialized.length > 8000) {
    return { ok: false, error: "설정 크기가 허용 한도를 초과했습니다." };
  }
  props_().setProperty(PROP_PREFS_, serialized);
  return { ok: true, prefs: cur };
}
