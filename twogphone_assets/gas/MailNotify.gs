/* ---------- Optional Gmail self-notification & Cloud Relay trigger (bundled only when mobile_mail_notify.enabled) ---------- */
var PROP_MAIL_NOTIFY_STATE_ = "TWOG_MAIL_NOTIFY_STATE";
var PROP_RELAY_PROCESSED_ = "TWOG_RELAY_PROCESSED";
var MAIL_NOTIFY_HANDLER_ = "checkMailNotify";
var MAIL_NOTIFY_MAX_SEEN_ = 250;
var RELAY_MAX_PROCESSED_ = 300;
var RELAY_MAX_FILE_BYTES_ = 64 * 1024;
var RELAY_MAX_ROWS_PER_FILE_ = 20;
var MAIL_NOTIFY_VALID_INTERVALS_ = [1, 5, 10, 15, 30];

function mailNotifyConfig_() {
  var cfg = (typeof MOBILE_MAIL_NOTIFY_ === "object" && MOBILE_MAIL_NOTIFY_) ? MOBILE_MAIL_NOTIFY_ : {};
  var target = String(cfg.target_agent || "ruel").trim().toLowerCase();
  var subject = String(cfg.subject || "[CANA] 루엘 새 문자").trim() || "[CANA] 루엘 새 문자";
  var interval = Number(cfg.interval_minutes) || 1;
  if (MAIL_NOTIFY_VALID_INTERVALS_.indexOf(interval) === -1) interval = 1;
  var relays = Array.isArray(cfg.relay_senders) ? cfg.relay_senders : [];
  return {
    enabled: Boolean(cfg.enabled),
    target_agent: target,
    subject: subject,
    interval_minutes: interval,
    relay_senders: relays
  };
}

function newRelayId_() {
  var rnd = "";
  for (var i = 0; i < 8; i++) rnd += Math.floor(Math.random() * 16).toString(16);
  return String(Date.now()) + "000000-relay-" + rnd;
}

function loadRelayProcessed_() {
  var raw = props_().getProperty(PROP_RELAY_PROCESSED_);
  if (!raw) return [];
  try {
    var arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr : [];
  } catch (_) {
    return [];
  }
}

function saveRelayProcessed_(ids) {
  var list = Array.isArray(ids) ? ids : [];
  if (list.length > RELAY_MAX_PROCESSED_) {
    list = list.slice(list.length - RELAY_MAX_PROCESSED_);
  }
  props_().setProperty(PROP_RELAY_PROCESSED_, JSON.stringify(list));
}

function appendRelayLines_(relDir, rows, secret) {
  var fname = TwoGCore_.formatYmd(new Date(), "-") + ".jsonl";
  var lines = [];
  for (var i = 0; i < rows.length; i++) {
    var row = rows[i];
    row.sig = hmacHex_(secret, TwoGCore_.canonMsg(row));
    lines.push(JSON.stringify(row));
  }
  var payload = lines.join("\n") + "\n";
  var existing = relDir.getFilesByName(fname);
  if (existing.hasNext()) {
    var f = existing.next();
    var prev = f.getBlob().getDataAsString("UTF-8");
    var sep = prev && !prev.endsWith("\n") ? "\n" : "";
    f.setContent(prev + sep + payload);
  } else {
    relDir.createFile(fname, payload, MimeType.PLAIN_TEXT);
  }
}

function parseRelayDrafts_(text, senderId) {
  var trimmed = String(text || "").trim();
  if (!trimmed) return [];
  var rawObjs = [];
  try {
    var single = JSON.parse(trimmed);
    if (single && typeof single === "object" && !Array.isArray(single)) {
      rawObjs = [single];
    }
  } catch (_) {
    var lines = trimmed.split(/\r?\n/);
    for (var i = 0; i < lines.length && rawObjs.length < RELAY_MAX_ROWS_PER_FILE_; i++) {
      var ln = lines[i].trim();
      if (!ln) continue;
      try {
        var obj = JSON.parse(ln);
        if (obj && typeof obj === "object" && !Array.isArray(obj)) rawObjs.push(obj);
      } catch (_e) {}
    }
  }
  var out = [];
  for (var j = 0; j < rawObjs.length && out.length < RELAY_MAX_ROWS_PER_FILE_; j++) {
    var d = rawObjs[j];
    var kind = String(d.kind || "text").trim().toLowerCase();
    if (["text", "baton", "urgent", "read"].indexOf(kind) === -1) kind = "text";
    if (kind === "read") {
      if (!Array.isArray(d.ref) || !d.ref.length) continue;
      var refs = [];
      for (var r = 0; r < d.ref.length && refs.length < 50; r++) {
        if (typeof d.ref[r] === "string" && d.ref[r].trim()) refs.push(d.ref[r].trim());
      }
      if (!refs.length) continue;
      out.push({
        id: newRelayId_() + "-r",
        ts: TwoGCore_.formatTs(new Date()),
        from: senderId,
        to: "",
        msg: "",
        file: "",
        kind: "read",
        ref: refs
      });
      continue;
    }
    var to = String(d.to || "").trim().toLowerCase();
    if (!to || !/^[a-z0-9][a-z0-9_.:-]{0,48}$/.test(to)) continue;
    var msg = String(d.msg || "").trim();
    if (!msg) continue;
    if (msg.length > MAX_MSG_CHARS_) msg = msg.slice(0, MAX_MSG_CHARS_);
    out.push({
      id: newRelayId_(),
      ts: TwoGCore_.formatTs(new Date()),
      from: senderId,
      to: to,
      msg: msg,
      file: "",
      kind: kind
    });
  }
  return out;
}

function processRelaySenders_(rootFolder, c, relays) {
  if (!Array.isArray(relays) || !relays.length) return 0;
  var outboxDir = subFolder_(rootFolder, "outbox", true);
  var processed = loadRelayProcessed_();
  var seen = {};
  for (var i = 0; i < processed.length; i++) seen[processed[i]] = true;
  var signedCount = 0;
  var dirty = false;
  for (var r = 0; r < relays.length; r++) {
    var rel = relays[r];
    if (!rel || !rel.folder || !rel.sender_id || !rel.owner_email) continue;
    var expectedOwner = String(rel.owner_email).trim().toLowerCase();
    var senderId = String(rel.sender_id).trim().toLowerCase();
    var relDir = subFolder_(outboxDir, String(rel.folder), true);
    var files = relDir.getFiles();
    while (files.hasNext()) {
      var f = files.next();
      var name = String(f.getName() || "");
      if (/^\d{4}-\d{2}-\d{2}.*\.jsonl$/.test(name) || name.endsWith(".signed")) continue;
      if (!name.endsWith(".json") && !name.endsWith(".draft.jsonl")) continue;
      var fid = f.getId();
      if (seen[fid]) continue;
      var owner = null;
      try { owner = f.getOwner(); } catch (_) {}
      var ownerEmail = owner ? String(owner.getEmail() || "").trim().toLowerCase() : "";
      if (!ownerEmail || ownerEmail !== expectedOwner) continue;
      var sz = 0;
      try { sz = Number(f.getSize()) || 0; } catch (_) {}
      if (sz > RELAY_MAX_FILE_BYTES_) continue;
      var text = "";
      try { text = f.getBlob().getDataAsString("UTF-8"); } catch (_) { continue; }
      var rows = parseRelayDrafts_(text, senderId);
      if (rows.length) {
        appendRelayLines_(relDir, rows, c.secret);
        signedCount += rows.length;
      }
      seen[fid] = true;
      processed.push(fid);
      dirty = true;
      try { f.setName(name + ".signed"); } catch (_) {}
    }
  }
  if (dirty) saveRelayProcessed_(processed);
  return signedCount;
}

function loadMailNotifyState_() {
  var raw = props_().getProperty(PROP_MAIL_NOTIFY_STATE_);
  if (!raw) return null;
  try {
    var st = JSON.parse(raw);
    if (st && typeof st === "object" && Array.isArray(st.seen_ids)) return st;
  } catch (_) {}
  return null;
}

function saveMailNotifyState_(st) {
  var ids = Array.isArray(st.seen_ids) ? st.seen_ids : [];
  if (ids.length > MAIL_NOTIFY_MAX_SEEN_) {
    ids = ids.slice(ids.length - MAIL_NOTIFY_MAX_SEEN_);
  }
  var payload = {
    v: 1,
    target_agent: String(st.target_agent || ""),
    installed_at_ms: Number(st.installed_at_ms) || Date.now(),
    seen_ids: ids
  };
  props_().setProperty(PROP_MAIL_NOTIFY_STATE_, JSON.stringify(payload));
  return payload;
}

function collectPendingMailNotifyIds_(rows, targetAgent, seenMap) {
  var target = String(targetAgent || "").trim().toLowerCase();
  if (!target || !Array.isArray(rows)) return [];
  var readByTarget = {};
  var i, j;
  for (i = 0; i < rows.length; i++) {
    var rr = rows[i];
    if (!rr || rr.kind !== "read" || !Array.isArray(rr.ref)) continue;
    if (String(rr.from || "").trim().toLowerCase() !== target) continue;
    for (j = 0; j < rr.ref.length; j++) {
      if (typeof rr.ref[j] === "string" && rr.ref[j]) {
        readByTarget[rr.ref[j]] = true;
      }
    }
  }
  var pending = [];
  var added = {};
  for (i = 0; i < rows.length; i++) {
    var row = rows[i];
    if (!row || typeof row.id !== "string" || !row.id) continue;
    if (row.kind === "read") continue;
    var sender = String(row.from || "").trim().toLowerCase();
    var recipient = String(row.to || "").trim().toLowerCase();
    if (!sender || sender === target) continue;
    if (recipient !== target) continue;
    if (readByTarget[row.id]) continue;
    if (seenMap && seenMap[row.id]) continue;
    if (added[row.id]) continue;
    added[row.id] = true;
    pending.push(row.id);
  }
  return pending;
}

function deleteMailNotifyTriggers_() {
  var triggers = ScriptApp.getProjectTriggers();
  var removed = 0;
  for (var i = 0; i < triggers.length; i++) {
    if (triggers[i].getHandlerFunction() === MAIL_NOTIFY_HANDLER_) {
      ScriptApp.deleteTrigger(triggers[i]);
      removed += 1;
    }
  }
  return removed;
}

function installMailNotifyTrigger() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) {
    return { ok: false, error: "다른 실행이 진행 중입니다. 잠시 후 다시 시도하세요." };
  }
  try {
    var cfg = mailNotifyConfig_();
    if (!cfg.enabled || !cfg.target_agent) {
      return { ok: false, error: "메일 알림 옵션이 비활성 상태입니다." };
    }
    var c = creds_();
    if (!c.secret || !c.folderId) {
      return { ok: false, error: "CANA 보관함 연결 설정이 없습니다. 먼저 웹앱 연결을 완료하세요." };
    }
    var folder = DriveApp.getFolderById(c.folderId);
    var relayed = processRelaySenders_(folder, c, cfg.relay_senders);
    var rows = loadAllRecentMessages_(folder, c.secret, 2);
    var existingIds = collectPendingMailNotifyIds_(rows, cfg.target_agent, null);
    saveMailNotifyState_({
      target_agent: cfg.target_agent,
      installed_at_ms: Date.now(),
      seen_ids: existingIds
    });
    var removed = deleteMailNotifyTriggers_();
    ScriptApp.newTrigger(MAIL_NOTIFY_HANDLER_)
      .timeBased()
      .everyMinutes(cfg.interval_minutes)
      .create();
    return {
      ok: true,
      target_agent: cfg.target_agent,
      interval_minutes: cfg.interval_minutes,
      baseline_count: existingIds.length,
      replaced_triggers: removed
    };
  } finally {
    lock.releaseLock();
  }
}

function uninstallMailNotifyTrigger() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) {
    return { ok: false, error: "다른 실행이 진행 중입니다. 잠시 후 다시 시도하세요." };
  }
  try {
    var removed = deleteMailNotifyTriggers_();
    props_().deleteProperty(PROP_MAIL_NOTIFY_STATE_);
    return { ok: true, removed_triggers: removed };
  } finally {
    lock.releaseLock();
  }
}

function mailNotifyStatus() {
  var cfg = mailNotifyConfig_();
  var triggers = ScriptApp.getProjectTriggers();
  var count = 0;
  for (var i = 0; i < triggers.length; i++) {
    if (triggers[i].getHandlerFunction() === MAIL_NOTIFY_HANDLER_) count += 1;
  }
  var st = loadMailNotifyState_();
  return {
    ok: true,
    enabled: cfg.enabled,
    target_agent: cfg.target_agent,
    interval_minutes: cfg.interval_minutes,
    trigger_count: count,
    initialized: Boolean(st),
    seen_count: st ? st.seen_ids.length : 0
  };
}

function checkMailNotify() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) {
    return { ok: false, skipped: "locked" };
  }
  try {
    var cfg = mailNotifyConfig_();
    if (!cfg.enabled || !cfg.target_agent) {
      return { ok: false, skipped: "disabled" };
    }
    var c = creds_();
    if (!c.secret || !c.folderId) {
      return { ok: false, skipped: "unconfigured" };
    }
    var folder = DriveApp.getFolderById(c.folderId);
    var relayed = processRelaySenders_(folder, c, cfg.relay_senders);
    var rows = loadAllRecentMessages_(folder, c.secret, 2);
    var st = loadMailNotifyState_();
    if (!st || st.target_agent !== cfg.target_agent) {
      var baseline = collectPendingMailNotifyIds_(rows, cfg.target_agent, null);
      saveMailNotifyState_({
        target_agent: cfg.target_agent,
        installed_at_ms: Date.now(),
        seen_ids: baseline
      });
      return { ok: true, initialized: true, sent: 0, baseline_count: baseline.length };
    }
    var seenMap = {};
    for (var i = 0; i < st.seen_ids.length; i++) {
      seenMap[st.seen_ids[i]] = true;
    }
    var pending = collectPendingMailNotifyIds_(rows, cfg.target_agent, seenMap);
    if (!pending.length) {
      return { ok: true, sent: 0 };
    }
    var recipient = String(Session.getEffectiveUser().getEmail() || "").trim();
    if (!recipient) {
      return { ok: false, error: "effective_user_email_unavailable" };
    }
    try {
      MailApp.sendEmail({
        to: recipient,
        subject: cfg.subject,
        body: "CANA에 새 개인 문자가 도착했습니다."
      });
    } catch (err) {
      return { ok: false, error: String(err), retry_pending: pending.length };
    }
    var nextSeen = st.seen_ids.concat(pending);
    saveMailNotifyState_({
      target_agent: cfg.target_agent,
      installed_at_ms: st.installed_at_ms,
      seen_ids: nextSeen
    });
    return { ok: true, sent: 1, matched: pending.length };
  } finally {
    lock.releaseLock();
  }
}
