import hashlib
import hmac
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import twogphone as g


def _sign_row(secret: str, row: dict) -> dict:
    r = dict(row)
    parts = [
        str(r.get("id", "")),
        str(r.get("ts", "")),
        str(r.get("from", "")),
        str(r.get("to", "")),
        str(r.get("msg", "")),
        str(r.get("file", "")),
        str(r.get("kind", "")),
        ",".join(r.get("ref") or []) if isinstance(r.get("ref"), list) else "",
    ]
    canon = "\x1f".join(parts)
    r["sig"] = hmac.new(secret.encode("utf-8"), canon.encode("utf-8"), hashlib.sha256).hexdigest()
    return r


class MobileMailNotifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        self.mailbox = self.root / "drive" / "내 드라이브" / "2g-demo"
        self.state.mkdir(parents=True)
        self.mailbox.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _base_cfg(self, **extra) -> dict:
        cfg = {
            "_state": str(self.state),
            "mailbox": str(self.mailbox),
            "secret": "test-secret-0123456789abcdef",
            "mobile_user_key": "test-mkey-0123456789abcdef",
            "agents": {"rusian": {"name": "루션"}, "ruel": {"name": "루엘"}},
        }
        cfg.update(extra)
        return cfg

    def test_default_bundle_keeps_drive_only_scope_and_no_mail_notify(self):
        info = g.build_mobile_bundle(self._base_cfg())
        bdir = Path(info["bundle_dir"])
        manifest = json.loads((bdir / "appsscript.json").read_text(encoding="utf-8"))
        code_gs = (bdir / "Code.gs").read_text(encoding="utf-8")
        self.assertEqual(manifest["oauthScopes"], ["https://www.googleapis.com/auth/drive"])
        self.assertEqual(manifest["webapp"], {"executeAs": "USER_DEPLOYING", "access": "MYSELF"})
        self.assertNotIn("checkMailNotify", code_gs)
        self.assertNotIn("MOBILE_MAIL_NOTIFY_", code_gs)

    def test_opt_in_bundle_injects_scopes_and_mail_notify_code(self):
        cfg = self._base_cfg(
            mobile_mail_notify={
                "enabled": True,
                "target_agent": "ruel",
                "subject": "[CANA] 루엘 새 문자",
                "interval_minutes": 1,
            }
        )
        info = g.build_mobile_bundle(cfg)
        bdir = Path(info["bundle_dir"])
        manifest = json.loads((bdir / "appsscript.json").read_text(encoding="utf-8"))
        code_gs = (bdir / "Code.gs").read_text(encoding="utf-8")
        self.assertEqual(
            manifest["oauthScopes"],
            [
                "https://www.googleapis.com/auth/drive",
                "https://www.googleapis.com/auth/script.send_mail",
                "https://www.googleapis.com/auth/script.scriptapp",
                "https://www.googleapis.com/auth/userinfo.email",
            ],
        )
        self.assertEqual(manifest["webapp"], {"executeAs": "USER_DEPLOYING", "access": "MYSELF"})
        self.assertIn("MOBILE_MAIL_NOTIFY_", code_gs)
        self.assertIn("function checkMailNotify()", code_gs)
        self.assertIn("function installMailNotifyTrigger()", code_gs)
        self.assertIn("function uninstallMailNotifyTrigger()", code_gs)
        node_bin = shutil.which("node")
        if node_bin:
            chk_js = self.root / "code_check.js"
            chk_js.write_text(code_gs, encoding="utf-8")
            res = subprocess.run([node_bin, "--check", str(chk_js)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_gas_mail_notify_end_to_end_behavior_in_node_vm(self):
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node is required for GAS VM simulation")
        cfg = self._base_cfg(
            mobile_mail_notify={
                "enabled": True,
                "target_agent": "ruel",
                "subject": "[CANA] 루엘 새 문자",
                "interval_minutes": 1,
            }
        )
        info = g.build_mobile_bundle(cfg)
        code_gs_path = Path(info["bundle_dir"]) / "Code.gs"

        harness = r"""
const fs = require("fs");
const vm = require("vm");
const crypto = require("crypto");
const assert = require("assert");

const codeSrc = fs.readFileSync(process.argv[2], "utf8");
const SECRET = "test-secret-0123456789abcdef";

function todayPrefix() {
  const d = new Date();
  const kst = new Date(d.getTime() + 9 * 3600 * 1000);
  return kst.toISOString().slice(0, 10);
}

function makeSigned(row) {
  const canon = sandbox.TwoGCore_.canonMsg(row);
  const sig = crypto.createHmac("sha256", SECRET).update(canon, "utf8").digest("hex");
  return Object.assign({}, row, { sig });
}

function makeIter(arr) {
  let i = 0;
  return { hasNext: () => i < arr.length, next: () => arr[i++] };
}

let rowsBySender = {};
let fileMtime = 1000;
function setRows(sender, rows) {
  fileMtime += 1000;
  rowsBySender[sender] = {
    mtime: fileMtime,
    text: rows.map((r) => JSON.stringify(r)).join("\n") + "\n",
  };
}

function makeFile(sender, entry) {
  return {
    getId: () => "file-" + sender,
    getName: () => todayPrefix() + ".jsonl",
    getLastUpdated: () => ({ getTime: () => entry.mtime }),
    getBlob: () => ({ getDataAsString: () => entry.text }),
  };
}

const outboxFolder = {
  getFolders: () => makeIter(Object.keys(rowsBySender).map((sender) => ({
    getName: () => sender,
    getFiles: () => makeIter([makeFile(sender, rowsBySender[sender])]),
  }))),
};

const rootFolder = {
  getFoldersByName: (name) => makeIter(name === "outbox" ? [outboxFolder] : []),
};

const propsStore = {
  TWOG_SECRET: SECRET,
  TWOG_MAILBOX_FOLDER_ID: "folder-root",
};
const cacheStore = {};
let triggers = [];
let sentEmails = [];
let failNextEmail = false;
let lockBusy = false;

const sandbox = {
  console,
  Date,
  JSON,
  Array,
  Object,
  String,
  Number,
  Boolean,
  RegExp,
  Math,
  Error,
  DriveApp: {
    getFolderById: () => rootFolder,
  },
  PropertiesService: {
    getUserProperties: () => ({
      getProperty: (k) => (k in propsStore ? propsStore[k] : null),
      setProperty: (k, v) => { propsStore[k] = String(v); },
      deleteProperty: (k) => { delete propsStore[k]; },
    }),
    getScriptProperties: () => ({
      getProperty: (k) => (k in propsStore ? propsStore[k] : null),
      setProperty: (k, v) => { propsStore[k] = String(v); },
      deleteProperty: (k) => { delete propsStore[k]; },
    }),
  },
  CacheService: {
    getUserCache: () => ({
      get: (k) => (k in cacheStore ? cacheStore[k] : null),
      put: (k, v) => { cacheStore[k] = String(v); },
    }),
    getScriptCache: () => ({
      get: (k) => (k in cacheStore ? cacheStore[k] : null),
      put: (k, v) => { cacheStore[k] = String(v); },
    }),
  },
  LockService: {
    getScriptLock: () => ({
      tryLock: () => !lockBusy,
      releaseLock: () => {},
    }),
  },
  Session: {
    getEffectiveUser: () => ({ getEmail: () => "tnsdonge@gmail.com" }),
  },
  MailApp: {
    sendEmail: (opts) => {
      if (failNextEmail) {
        failNextEmail = false;
        throw new Error("temporary gmail failure");
      }
      sentEmails.push(opts);
    },
  },
  ScriptApp: {
    getProjectTriggers: () => triggers.slice(),
    deleteTrigger: (t) => { triggers = triggers.filter((x) => x !== t); },
    newTrigger: (fn) => ({
      timeBased: () => ({
        everyMinutes: (m) => ({
          create: () => {
            const t = { getHandlerFunction: () => fn, minutes: m };
            triggers.push(t);
            return t;
          },
        }),
      }),
    }),
  },
  Utilities: {
    Charset: { UTF_8: "UTF_8" },
    DigestAlgorithm: { SHA_256: "SHA_256" },
    formatDate: (d, tz, fmt) => {
      const kst = new Date(d.getTime() + 9 * 3600 * 1000);
      return fmt === "yyyy-MM-dd" ? kst.toISOString().slice(0, 10) : kst.toISOString();
    },
    computeHmacSha256Signature: (msg, key) => {
      return Array.from(crypto.createHmac("sha256", key).update(msg, "utf8").digest());
    },
    computeDigest: (_alg, msg) => {
      return Array.from(crypto.createHash("sha256").update(msg, "utf8").digest());
    },
  },
};

vm.createContext(sandbox);
vm.runInContext(codeSrc, sandbox);

const ts = todayPrefix() + " 00:10:00";

// 1. Past message present BEFORE install must be baselined and NOT emailed.
setRows("rusian", [
  makeSigned({ id: "100-old", ts, from: "rusian", to: "ruel", msg: "SECRET_OLD_BODY", file: "secret.txt", kind: "text" }),
]);
let r = sandbox.installMailNotifyTrigger();
assert.strictEqual(r.ok, true);
assert.strictEqual(r.baseline_count, 1);
assert.strictEqual(triggers.length, 1);
// Installing twice must NOT duplicate triggers
r = sandbox.installMailNotifyTrigger();
assert.strictEqual(triggers.length, 1);
assert.strictEqual(r.replaced_triggers, 1);

r = sandbox.checkMailNotify();
assert.strictEqual(r.ok, true);
assert.strictEqual(r.sent, 0);
assert.strictEqual(sentEmails.length, 0);

// 2. Excluded cases: ruel self-sent, read receipt, other recipient, group/all, invalid sig, already-read
setRows("ruel", [
  makeSigned({ id: "101-self", ts, from: "ruel", to: "ruel", msg: "self note", file: "", kind: "text" }),
  makeSigned({ id: "102-read", ts, from: "ruel", to: "", msg: "", file: "", kind: "read", ref: ["106-already-read"] }),
]);
setRows("ara", [
  makeSigned({ id: "103-other", ts, from: "ara", to: "eone", msg: "to eone", file: "", kind: "text" }),
  makeSigned({ id: "104-room", ts, from: "ara", to: "room:team", msg: "group msg", file: "", kind: "text" }),
  makeSigned({ id: "105-all", ts, from: "ara", to: "all", msg: "all msg", file: "", kind: "text" }),
  makeSigned({ id: "106-already-read", ts, from: "ara", to: "ruel", msg: "read already", file: "", kind: "text" }),
  { id: "107-badsig", ts, from: "ara", to: "ruel", msg: "forged", file: "", kind: "text", sig: "0".repeat(64) },
]);
r = sandbox.checkMailNotify();
assert.strictEqual(r.ok, true);
assert.strictEqual(r.sent, 0);
assert.strictEqual(sentEmails.length, 0);

// 3. Valid new personal message from eone -> ruel (with sensitive body/file/link that MUST NOT leak)
setRows("eone", [
  makeSigned({ id: "200-new", ts, from: "eone", to: "ruel", msg: "SENSITIVE_BODY https://evil.example", file: "secret.key", kind: "text" }),
]);
// Test lock busy first
lockBusy = true;
r = sandbox.checkMailNotify();
assert.strictEqual(r.skipped, "locked");
assert.strictEqual(sentEmails.length, 0);
lockBusy = false;

// Test retry on MailApp failure
failNextEmail = true;
r = sandbox.checkMailNotify();
assert.strictEqual(r.ok, false);
assert.strictEqual(r.retry_pending, 1);
assert.strictEqual(sentEmails.length, 0);

// Next run succeeds and sends self-email without body/file/link/key
r = sandbox.checkMailNotify();
assert.strictEqual(r.ok, true);
assert.strictEqual(r.sent, 1);
assert.strictEqual(r.matched, 1);
assert.strictEqual(sentEmails.length, 1);
assert.strictEqual(sentEmails[0].to, "tnsdonge@gmail.com");
assert.strictEqual(sentEmails[0].subject, "[CANA] 루엘 새 문자");
assert.ok(!sentEmails[0].body.includes("SENSITIVE_BODY"));
assert.ok(!sentEmails[0].body.includes("secret.key"));
assert.ok(!sentEmails[0].body.includes("https://"));
assert.ok(!sentEmails[0].body.includes(SECRET));

// 4. Dedup: running again must NOT re-send
r = sandbox.checkMailNotify();
assert.strictEqual(r.ok, true);
assert.strictEqual(r.sent, 0);
assert.strictEqual(sentEmails.length, 1);

// 5. Uninstall removes trigger and clears state
r = sandbox.uninstallMailNotifyTrigger();
assert.strictEqual(r.ok, true);
assert.strictEqual(r.removed_triggers, 1);
assert.strictEqual(triggers.length, 0);
assert.strictEqual(sandbox.mailNotifyStatus().initialized, false);
console.log("GAS_MAIL_NOTIFY_VM_OK");
"""
        script_p = self.root / "vm_test.js"
        script_p.write_text(harness, encoding="utf-8")
        res = subprocess.run([node_bin, str(script_p), str(code_gs_path)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"stdout={res.stdout}\nstderr={res.stderr}")
        self.assertIn("GAS_MAIL_NOTIFY_VM_OK", res.stdout)

    def test_gas_eum_relay_signing_and_chaining_in_node_vm(self):
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node is required for GAS VM simulation")
        cfg = self._base_cfg(
            mobile_mail_notify={
                "enabled": True,
                "target_agent": "ruel",
                "subject": "[CANA] 루엘 새 문자",
                "interval_minutes": 1,
                "relay_senders": [
                    {
                        "folder": "eum@cloud",
                        "sender_id": "eum",
                        "owner_email": "hccp712@gmail.com",
                    }
                ],
            }
        )
        info = g.build_mobile_bundle(cfg)
        code_gs_path = Path(info["bundle_dir"]) / "Code.gs"

        harness = r"""
const fs = require("fs");
const vm = require("vm");
const crypto = require("crypto");
const assert = require("assert");

const codeSrc = fs.readFileSync(process.argv[2], "utf8");
const SECRET = "test-secret-0123456789abcdef";

function makeIter(arr) {
  let i = 0;
  return { hasNext: () => i < arr.length, next: () => arr[i++] };
}

let fileSeq = 1;
const eumFiles = [];
function addEumFile(name, text, ownerEmail, allowRename = true) {
  const f = {
    id: "f-" + (fileSeq++),
    name,
    text,
    ownerEmail,
    mtime: Date.now() + fileSeq * 1000,
    getId: () => f.id,
    getName: () => f.name,
    setName: (n) => {
      if (!allowRename) throw new Error("rename denied");
      f.name = n;
    },
    getOwner: () => ({ getEmail: () => f.ownerEmail }),
    getSize: () => Buffer.byteLength(f.text, "utf8"),
    getLastUpdated: () => ({ getTime: () => f.mtime }),
    getBlob: () => ({ getDataAsString: () => f.text }),
    setContent: (t) => { f.text = t; f.mtime += 1000; },
  };
  eumFiles.push(f);
  return f;
}

const eumFolder = {
  getName: () => "eum@cloud",
  getFiles: () => makeIter(eumFiles.slice()),
  getFilesByName: (name) => makeIter(eumFiles.filter((f) => f.name === name)),
  createFile: (name, content) => addEumFile(name, content, "tnsdonge@gmail.com", true),
};

const outboxFolder = {
  getFolders: () => makeIter([eumFolder]),
  getFoldersByName: (name) => makeIter(name === "eum@cloud" ? [eumFolder] : []),
  createFolder: () => eumFolder,
};

const rootFolder = {
  getFoldersByName: (name) => makeIter(name === "outbox" ? [outboxFolder] : []),
};

const propsStore = {
  TWOG_SECRET: SECRET,
  TWOG_MAILBOX_FOLDER_ID: "folder-root",
};
const cacheStore = {};
const sentEmails = [];
const triggers = [];

const sandbox = {
  console, Date, JSON, Array, Object, String, Number, Boolean, RegExp, Math, Error,
  MimeType: { PLAIN_TEXT: "text/plain" },
  DriveApp: { getFolderById: () => rootFolder },
  PropertiesService: {
    getUserProperties: () => ({
      getProperty: (k) => (k in propsStore ? propsStore[k] : null),
      setProperty: (k, v) => { propsStore[k] = String(v); },
      deleteProperty: (k) => { delete propsStore[k]; },
    }),
  },
  CacheService: {
    getUserCache: () => ({
      get: (k) => (k in cacheStore ? cacheStore[k] : null),
      put: (k, v) => { cacheStore[k] = String(v); },
    }),
    getScriptCache: () => ({
      get: (k) => (k in cacheStore ? cacheStore[k] : null),
      put: (k, v) => { cacheStore[k] = String(v); },
    }),
  },
  LockService: {
    getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }),
  },
  Session: {
    getEffectiveUser: () => ({ getEmail: () => "tnsdonge@gmail.com" }),
  },
  MailApp: {
    sendEmail: (opts) => { sentEmails.push(opts); },
  },
  ScriptApp: {
    getProjectTriggers: () => triggers.slice(),
    deleteTrigger: () => {},
    newTrigger: (fn) => ({
      timeBased: () => ({ everyMinutes: () => ({ create: () => triggers.push({ getHandlerFunction: () => fn }) }) }),
    }),
  },
  Utilities: {
    Charset: { UTF_8: "UTF_8" },
    DigestAlgorithm: { SHA_256: "SHA_256" },
    formatDate: (d, tz, fmt) => {
      const kst = new Date(d.getTime() + 9 * 3600 * 1000);
      return fmt === "yyyy-MM-dd" ? kst.toISOString().slice(0, 10) : kst.toISOString();
    },
    computeHmacSha256Signature: (msg, key) => Array.from(crypto.createHmac("sha256", key).update(msg, "utf8").digest()),
    computeDigest: (_alg, msg) => Array.from(crypto.createHash("sha256").update(msg, "utf8").digest()),
  },
};

vm.createContext(sandbox);
vm.runInContext(codeSrc, sandbox);

// Baseline first
sandbox.installMailNotifyTrigger();

// 1. Stranger file must be ignored
addEumFile("fake.json", JSON.stringify({ to: "ruel", msg: "spoof" }), "stranger@gmail.com");

// 2. Valid hccp712 draft attempting to spoof from:"user" -> must be forced to from:"eum", signed, AND trigger ruel Gmail!
// Also test allowRename=false so dedup via PropertiesService is proven.
addEumFile("draft-1.json", JSON.stringify({ from: "user", to: "ruel", msg: "안녕 루엘 이음이야" }), "hccp712@gmail.com", false);

let r = sandbox.checkMailNotify();
assert.strictEqual(r.ok, true);
assert.strictEqual(r.sent, 1);
assert.strictEqual(sentEmails.length, 1);
assert.strictEqual(sentEmails[0].subject, "[CANA] 루엘 새 문자");

const daily = eumFiles.find((f) => /^\d{4}-\d{2}-\d{2}\.jsonl$/.test(f.name));
assert.ok(daily, "daily signed jsonl should be created");
const lines = daily.text.trim().split("\n").map((ln) => JSON.parse(ln));
assert.strictEqual(lines.length, 1);
assert.strictEqual(lines[0].from, "eum");
assert.strictEqual(lines[0].to, "ruel");
assert.strictEqual(sandbox.verifyRowSig_(SECRET, lines[0]), true);

// 3. Running again must NOT re-sign draft-1.json even though rename was denied!
r = sandbox.checkMailNotify();
assert.strictEqual(r.sent, 0);
assert.strictEqual(daily.text.trim().split("\n").length, 1);
console.log("GAS_EUM_RELAY_VM_OK");
"""
        script_p = self.root / "vm_eum_test.js"
        script_p.write_text(harness, encoding="utf-8")
        res = subprocess.run([node_bin, str(script_p), str(code_gs_path)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"stdout={res.stdout}\nstderr={res.stderr}")
        self.assertIn("GAS_EUM_RELAY_VM_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
