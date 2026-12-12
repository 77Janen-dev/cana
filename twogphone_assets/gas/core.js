/* 2G Phone GAS/Browser shared pure core functions (zero side effects, Node + V8 GAS compatible). */
var TwoGCore_ = (function () {
  "use strict";

  var CANON_KEYS_ = ["id", "ts", "from", "to", "msg", "file", "kind", "ref"];
  var ALLOWED_ATTACH_EXTS_ = {
    ".png": true, ".jpg": true, ".jpeg": true, ".gif": true, ".webp": true, ".heic": true,
    ".pdf": true, ".txt": true, ".md": true, ".csv": true, ".json": true, ".log": true,
    ".docx": true, ".xlsx": true, ".pptx": true, ".hwp": true, ".hwpx": true, ".odt": true,
    ".zip": true, ".7z": true,
    ".mp3": true, ".wav": true, ".ogg": true, ".m4a": true, ".mp4": true, ".mov": true, ".webm": true
  };
  var CODE_TEXT_EXTS_ = {
    ".py": true, ".ts": true, ".tsx": true, ".js": true, ".jsx": true,
    ".css": true, ".yml": true, ".yaml": true, ".toml": true
  };
  var BLOCKED_ATTACH_EXTS_ = {
    ".exe": true, ".bat": true, ".cmd": true, ".ps1": true, ".ps1xml": true, ".vbs": true, ".js": true,
    ".msi": true, ".scr": true, ".lnk": true, ".dll": true, ".com": true, ".jar": true, ".sh": true,
    ".reg": true, ".hta": true, ".pif": true, ".cpl": true, ".msc": true, ".gadget": true, ".wsf": true,
    ".wsh": true, ".vbe": true, ".jse": true, ".url": true, ".appref-ms": true, ".iso": true, ".vhd": true,
    ".chm": true, ".msix": true, ".application": true, ".docm": true, ".xlsm": true, ".pptm": true,
    ".html": true, ".htm": true, ".svg": true
  };
  var WIN_RESERVED_ = {
    CON: true, PRN: true, AUX: true, NUL: true,
    COM1: true, COM2: true, COM3: true, COM4: true, COM5: true, COM6: true, COM7: true, COM8: true, COM9: true,
    LPT1: true, LPT2: true, LPT3: true, LPT4: true, LPT5: true, LPT6: true, LPT7: true, LPT8: true, LPT9: true
  };

  function pyCodepointCompare_(a, b) {
    var sa = Array.from(String(a));
    var sb = Array.from(String(b));
    var n = Math.min(sa.length, sb.length);
    for (var i = 0; i < n; i++) {
      var ca = sa[i].codePointAt(0);
      var cb = sb[i].codePointAt(0);
      if (ca !== cb) return ca < cb ? -1 : 1;
    }
    if (sa.length === sb.length) return 0;
    return sa.length < sb.length ? -1 : 1;
  }

  function pyJsonString_(str) {
    var s = String(str);
    var out = '"';
    for (var i = 0; i < s.length; i++) {
      var code = s.charCodeAt(i);
      if (code === 0x22) out += '\\"';
      else if (code === 0x5c) out += '\\\\';
      else if (code === 0x08) out += '\\b';
      else if (code === 0x0c) out += '\\f';
      else if (code === 0x0a) out += '\\n';
      else if (code === 0x0d) out += '\\r';
      else if (code === 0x09) out += '\\t';
      else if (code < 0x20) out += '\\u' + ('0000' + code.toString(16)).slice(-4);
      else out += s.charAt(i);
    }
    return out + '"';
  }

  function pyJsonValue_(val) {
    if (val === null || val === undefined) return "null";
    var t = typeof val;
    if (t === "boolean") return val ? "true" : "false";
    if (t === "number") return isFinite(val) ? String(val) : "null";
    if (t === "string") return pyJsonString_(val);
    if (Array.isArray(val)) {
      var items = [];
      for (var i = 0; i < val.length; i++) items.push(pyJsonValue_(val[i]));
      return "[" + items.join(", ") + "]";
    }
    if (t === "object") {
      var keys = Object.keys(val).sort(pyCodepointCompare_);
      var pairs = [];
      for (var j = 0; j < keys.length; j++) {
        var k = keys[j];
        if (val[k] === undefined) continue;
        pairs.push(pyJsonString_(k) + ": " + pyJsonValue_(val[k]));
      }
      return "{" + pairs.join(", ") + "}";
    }
    return "null";
  }

  function canonMsg_(m) {
    var src = m && typeof m === "object" ? m : {};
    var obj = {};
    for (var i = 0; i < CANON_KEYS_.length; i++) {
      var k = CANON_KEYS_[i];
      obj[k] = src[k] === undefined ? null : src[k];
    }
    if (src.fhash) obj.fhash = src.fhash;
    if (src.fsize !== undefined && src.fsize !== null && src.fsize !== "") obj.fsize = src.fsize;
    return pyJsonValue_(obj);
  }

  function canonRoom_(room) {
    var r = room && typeof room === "object" ? room : {};
    return pyJsonValue_({
      rid: String(r.rid || ""),
      name: String(r.name || ""),
      members: Array.isArray(r.members) ? r.members.slice() : [],
      created: String(r.created || ""),
      updated: String(r.updated || ""),
      deleted: Boolean(r.deleted)
    });
  }

  function bytesToHex_(bytes) {
    if (!bytes) return "";
    var out = "";
    for (var i = 0; i < bytes.length; i++) {
      var b = bytes[i] & 0xff;
      out += (b < 16 ? "0" : "") + b.toString(16);
    }
    return out;
  }

  function constTimeHexEq_(a, b) {
    if (typeof a !== "string" || typeof b !== "string") return false;
    if (a.length === 0 || a.length !== b.length) return false;
    var diff = 0;
    for (var i = 0; i < a.length; i++) {
      var ca = a.charCodeAt(i);
      if (ca > 127) return false;
      diff |= ca ^ b.charCodeAt(i);
    }
    return diff === 0;
  }

  function extractFolderId_(input) {
    var s = String(input || "").trim();
    if (!s) return "";
    var mFolder = s.match(/\/folders\/([A-Za-z0-9_-]{10,})/);
    if (mFolder) return mFolder[1];
    var mId = s.match(/[?&]id=([A-Za-z0-9_-]{10,})/);
    if (mId) return mId[1];
    if (/^[A-Za-z0-9_-]{10,120}$/.test(s)) return s;
    return "";
  }

  // PC makes it with secrets.token_urlsafe(24) -> 32 url-safe chars.
  function isPairCode_(s) {
    return typeof s === "string" && /^[A-Za-z0-9_-]{32,64}$/.test(s);
  }

  function stripCfChars_(str) {
    return String(str || "").replace(/[\u00ad\u0600-\u0605\u061c\u06dd\u070f\u0890\u0891\u08e2\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff\ufff9-\ufffb]/g, "");
  }

  function pathSuffixes_(name) {
    var base = String(name || "");
    if (!base || base === "." || base === "..") return [];
    var dots = base.split(".");
    if (dots.length < 2) return [];
    var out = [];
    for (var i = 1; i < dots.length; i++) {
      if (!dots[i] && i === 1 && dots.length === 2) return [];
      if (dots[i]) out.push("." + dots[i]);
    }
    return out;
  }

  function sanitizeAttachmentFilename_(filename) {
    var raw = stripCfChars_(filename);
    var slashParts = raw.replace(/\\/g, "/").split("/");
    raw = slashParts[slashParts.length - 1];
    raw = raw.replace(/[\x00-\x1f<>:"/\\|?*]+/g, "_").replace(/^[ .]+|[ .]+$/g, "");
    while (raw.indexOf("..") !== -1) raw = raw.replace(/\.\./g, ".");
    raw = raw.replace(/^[ .]+|[ .]+$/g, "");
    if (!raw || raw === "." || raw === "..") raw = "file.bin";
    var suffixes = pathSuffixes_(raw);
    var suffix = suffixes.join("");
    var stem = suffix ? raw.slice(0, raw.length - suffix.length) : raw;
    if (!stem) stem = "file";
    if (WIN_RESERVED_[stem.toUpperCase()]) stem = "_" + stem;
    if (stem.length + suffix.length > 120) stem = stem.slice(0, Math.max(1, 120 - suffix.length));
    return (stem + suffix) || "file.bin";
  }

  function isBlockedAttachment_(filename, allowCode) {
    var clean = sanitizeAttachmentFilename_(filename);
    var suffixes = pathSuffixes_(clean);
    if (!suffixes.length) return true;
    for (var i = 0; i < suffixes.length; i++) {
      var low = suffixes[i].toLowerCase();
      if (BLOCKED_ATTACH_EXTS_[low] && !(allowCode && CODE_TEXT_EXTS_[low])) return true;
    }
    var last = suffixes[suffixes.length - 1].toLowerCase();
    return !(ALLOWED_ATTACH_EXTS_[last] || (allowCode && CODE_TEXT_EXTS_[last]));
  }

  function roomId_(sender, target) {
    if (target === "all") return "legacy:all";
    if (String(target).indexOf("room:") === 0) return String(target);
    if (sender === "user" && target !== "system") return "boss-" + target;
    if (target === "user" && sender !== "system") return "boss-" + sender;
    if (sender !== "system" && target !== "system") {
      var pair = [String(sender), String(target)].sort(pyCodepointCompare_);
      return "pair:" + JSON.stringify(pair);
    }
    return "legacy:all";
  }

  function pad2_(n) {
    return (n < 10 ? "0" : "") + n;
  }

  function formatTs_(d) {
    var dt = d || new Date();
    return dt.getFullYear() + "-" + pad2_(dt.getMonth() + 1) + "-" + pad2_(dt.getDate()) + " "
      + pad2_(dt.getHours()) + ":" + pad2_(dt.getMinutes()) + ":" + pad2_(dt.getSeconds());
  }

  function formatYmd_(d, sep) {
    var dt = d || new Date();
    var s = sep === undefined ? "-" : sep;
    return dt.getFullYear() + s + pad2_(dt.getMonth() + 1) + s + pad2_(dt.getDate());
  }

  return {
    pyCodepointCompare: pyCodepointCompare_,
    pyJsonString: pyJsonString_,
    pyJsonValue: pyJsonValue_,
    canonMsg: canonMsg_,
    canonRoom: canonRoom_,
    bytesToHex: bytesToHex_,
    constTimeHexEq: constTimeHexEq_,
    extractFolderId: extractFolderId_,
    isPairCode: isPairCode_,
    sanitizeAttachmentFilename: sanitizeAttachmentFilename_,
    isBlockedAttachment: isBlockedAttachment_,
    roomId: roomId_,
    formatTs: formatTs_,
    formatYmd: formatYmd_
  };
})();

if (typeof module !== "undefined" && module.exports) {
  module.exports = TwoGCore_;
}
