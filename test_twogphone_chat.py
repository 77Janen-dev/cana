"""Distribution chat checks. Every server has a temporary signed mailbox."""
import hashlib
import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import twogphone as g
import twogphone_chat as chat
from test_twogphone import make_cfg


class DistributionChatTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = make_cfg(temp.name, secret="fixture-key", agents=["하늘", "nova", "ember"],
                            wake={"nova": {}, "ember": {}})
        self.srv = chat.TwoGTalkServer(("127.0.0.1", 0), self.cfg, boss_pin="", auth_required=False)
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.srv.shutdown)
        quiet = patch.dict(os.environ, {"TWOGTALK_QUIET": "1"})
        quiet.start()
        self.addCleanup(quiet.stop)

    def request(self, path, data=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=4)
        try:
            base = {"X-2G-Token": self.srv.csrf_token, "Content-Type": "application/json"}
            base.update(headers or {})
            conn.request("GET" if data is None else "POST", path,
                         json.dumps(data).encode() if data is not None else None, base)
            response = conn.getresponse()
            body = response.read()
            if body and "application/json" in response.getheader("Content-Type", ""):
                body = json.loads(body)
            return response.status, body, dict(response.getheaders())
        finally:
            conn.close()

    def test_bind_health_and_packaged_assets(self):
        with self.assertRaises(ValueError):
            chat.TwoGTalkServer(("0.0.0.0", 0), self.cfg)
        self.assertEqual(self.request("/api/health")[0], 200)
        self.assertIn(self.srv.csrf_token.encode(), self.request("/")[1])
        for name in ("app.js", "style.css"):
            self.assertEqual(self.request("/static/" + name)[0], 200)

    def test_merge_receipts_group_duplicates_and_legacy(self):
        row = g.send(self.cfg, "하늘", "all", "group")
        original = g.outbox_file(self.cfg, "하늘")
        original.with_name(original.stem + " (1).jsonl").write_bytes(original.read_bytes())
        g.mark_read(self.cfg, "ember", [row])
        g.send(self.cfg, "nova", "ember", "old path", file="notes.txt")
        status, snap, headers = self.request("/api/messages")
        self.assertEqual(status, 200)
        self.assertEqual(len(snap["messages"]), 2)
        self.assertTrue(snap["has_legacy_all"])
        self.assertEqual(snap["messages"][0]["room"], "legacy:all")
        self.assertEqual(snap["messages"][0]["unread_count"], 2)
        self.assertEqual(snap["messages"][1]["file"], "notes.txt")
        self.assertEqual(self.request("/api/messages", headers={"If-None-Match": headers["ETag"]})[0], 304)
        self.assertTrue(self.request("/api/messages?since=" + snap["cursor"])[1]["unchanged"])

    def test_disappearing_and_partially_synced_outbox(self):
        row = g.send(self.cfg, "nova", "user", "delayed")
        p = g.outbox_file(self.cfg, "nova")
        good = p.read_bytes()
        p.write_bytes(good[:len(good)//2])
        self.assertEqual(self.request("/api/messages")[1]["messages"], [])
        p.write_bytes(good)
        self.assertEqual(self.request("/api/messages")[1]["messages"][0]["id"], row["id"])
        p.unlink()
        self.assertEqual(self.request("/api/messages")[1]["messages"], [])

    def test_only_user_receipts_written_for_open_room(self):
        for sender in ("nova", "ember"):
            g.send(self.cfg, sender, "user", sender)
        g.send(self.cfg, "nova", "ember", "peer-only")
        path = g.outbox_file(self.cfg, "nova")
        digest = hashlib.sha256(path.read_bytes()).digest()
        self.request("/api/messages")
        self.request("/api/agents")
        self.assertEqual(self.request("/api/read", {"room": "boss-nova"})[1]["read_count"], 1)
        self.assertEqual([row["msg"] for row in g.inbox(self.cfg, "user")], ["ember"])
        self.assertEqual(len(g.inbox(self.cfg, "ember")), 1)
        self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), digest)

    def test_send_boundary_and_independent_user_signature(self):
        # Raw "group"/"all" UI sends are rejected; custom room:<rid> must be created first
        self.assertEqual(self.request("/api/send", {"to": "group", "msg": "hi"})[0], 403)
        st_c, rm_res, _ = self.request("/api/rooms/create", {"name": "회의방", "members": ["nova", "ember"]})
        self.assertEqual(st_c, 200)
        room_target = "room:" + rm_res["room"]["rid"]
        body = {"to": room_target, "msg": "hello", "urgent": True}
        for headers in ({"Host": "outside.invalid"}, {"Origin": "https://outside.invalid"},
                        {"Sec-Fetch-Site": "cross-site"}, {"X-2G-Token": ""}, {"Content-Type": "text/plain"}):
            self.assertEqual(self.request("/api/send", body, headers)[0], 403)
        self.assertEqual(self.request("/api/send", dict(body, to="unknown"))[0], 403)
        self.assertEqual(self.request("/api/send", dict(body, msg="a"*5000))[0], 413)
        self.assertEqual(self.request("/api/send", body)[0], 200)
        row, = g.inbox(self.cfg, "nova")
        self.assertTrue(g.verified_user(self.cfg, row))
        self.assertEqual(row["kind"], "urgent")
        self.assertEqual(g.inbox(self.cfg, "하늘"), [])  # non-member must not receive room message
        g.send(self.cfg, "user", "nova", "peer signature only")
        path = g.outbox_file(self.cfg, "user")
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(row, id="modified", msg="changed")) + "\n")
        self.assertEqual([r["msg"] for r in self.request("/api/messages")[1]["messages"]], ["hello"])
        self.assertNotIn("user_sig", str(self.request("/api/messages")[1]))

    def test_agent_status_dynamic_names_local_heartbeat(self):
        p = g.alarm_lock_path(self.cfg, "하늘")
        p.write_text("{}", encoding="utf-8")
        rows = self.request("/api/agents")[1]
        self.assertTrue(next(r for r in rows if r["name"] == "하늘")["alive"])
        self.assertNotIn(self.cfg["secret"], str(rows))
        self.assertEqual(len(rows), 3)

    def test_bilingual_guides_signed_and_unsigned(self):
        for lang in ("ko", "en"):
            cfg = dict(self.cfg, lang=lang)
            row = g.send(cfg, "nova", "ember", "hello")
            self.assertIn(g.GROUP_GUIDE[lang], g.format_msgs(cfg, "ember", [row]))
            self.assertIn(g.GROUP_GUIDE[lang], g.patch_rules("", "agy", "ember", lang=lang))
            unsigned = dict(cfg, secret="")
            self.assertIn(g.TEXT[lang]["not_user"], g.format_msgs(unsigned, "ember", [row]))
            self.assertNotIn(g.GROUP_GUIDE[lang], g.format_msgs(unsigned, "ember", [row]))

    def test_pin_and_secret(self):
        self.srv.boss_pin = "123456"
        body = {"to": "nova", "msg": "private"}
        self.assertEqual(self.request("/api/send", body)[0], 403)
        self.assertEqual(self.request("/api/send", body, {"X-2G-Pin": "123456"})[0], 200)
        self.srv.cfg = dict(self.cfg, secret="")
        self.assertEqual(self.request("/api/messages")[1]["messages"], [])
        self.assertEqual(self.request("/api/send", body, {"X-2G-Pin": "123456"})[0], 409)

    def test_default_wakes_direct_and_each_group_recipient_once(self):
        with patch.object(g, "_safe_wake", return_value=True) as wake:
            tried = set()
            g.send(self.cfg, "하늘", "all", "noted")
            self.assertEqual(g.watch_once(self.cfg, tried), 0)
            g.send(self.cfg, "하늘", "nova", "direct")
            self.assertEqual(g.watch_once(self.cfg, tried), 1)
            g.send_user(self.cfg, "all", "please check", "text")
            self.assertEqual(g.watch_once(self.cfg, tried), 2)
            self.assertEqual(g.watch_once(self.cfg, tried), 0)
            self.assertEqual(wake.call_count, 3)
            self.assertEqual(len(g.inbox(self.cfg, "ember")), 2)

    def test_group_burst_pauses_batons_and_notifies_user_once(self):
        for i in range(3):
            g.send(self.cfg, "하늘", "all", str(i), kind="baton")
        with patch.object(g, "_safe_wake", return_value=True):
            for _ in range(2):
                self.assertEqual(g.watch_once(self.cfg, set()), 0)
        notes = [m for m in g.inbox(self.cfg, "user") if m["from"] == "system"]
        self.assertEqual(len(notes), 1)
        self.assertIn(notes[0]["id"], {m["id"] for m in self.request("/api/messages")[1]["messages"]})

    def test_middle_tags_transcript_fallback_and_hook_retry(self):
        events = [{"type": "USER_INPUT", "content": "old"},
                  {"type": "PLANNER_RESPONSE", "content": "[2G→nova: old]"},
                  {"type": "USER_INPUT", "content": "new"},
                  {"type": "PLANNER_RESPONSE", "content": "before\n[2G→nova: one]\nafter"},
                  {"type": "PLANNER_RESPONSE", "content": "done"}]
        log = self.root / "transcript.jsonl"
        full = log.with_name("transcript_full.jsonl")
        full.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
        events[3].update(content="...", truncated_fields=["content"])
        log.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
        payload = {"transcript_path": str(log), "last_assistant_message": "done"}
        g.run_hook(self.cfg, "stop", "ember", "agy", payload)
        with log.open("a", encoding="utf-8") as f:
            f.write("\n" + json.dumps({"type": "PLANNER_RESPONSE", "content": "background done"}))
        g.run_hook(self.cfg, "stop", "ember", "agy", payload)
        self.assertEqual([m["msg"] for m in g.inbox(self.cfg, "nova")], ["one"])

    def test_watch_owns_one_local_server(self):
        cfg = dict(self.cfg, chat_port=0)
        srv = chat.start_in_watch(cfg)
        try:
            self.assertIsNone(chat.start_in_watch(dict(cfg, chat_port=srv.server_port)))
            conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=2)
            conn.request("GET", "/api/health")
            self.assertEqual(conn.getresponse().status, 200)
            conn.close()
        finally:
            srv.shutdown()
            srv.server_close()


class DistributionAuthAndWizardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = make_cfg(temp.name, secret="fixture-key", agents=["하늘", "nova", "ember"],
                            wake={"nova": {}, "ember": {}})
        self.cfg["_config_path"] = str(self.root / "config.json")
        self.srv = chat.TwoGTalkServer(("127.0.0.1", 0), self.cfg, boss_pin="")
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.srv.shutdown)
        quiet = patch.dict(os.environ, {"TWOGTALK_QUIET": "1"})
        quiet.start()
        self.addCleanup(quiet.stop)

    def request(self, path, data=None, headers=None, method=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=4)
        try:
            base = {"X-2G-Token": self.srv.csrf_token, "Content-Type": "application/json"}
            base.update(headers or {})
            m = method or ("GET" if data is None else "POST")
            conn.request(m, path, json.dumps(data).encode() if data is not None else None, base)
            response = conn.getresponse()
            body = response.read()
            if body and "application/json" in response.getheader("Content-Type", ""):
                body = json.loads(body)
            return response.status, body, dict(response.getheaders())
        finally:
            conn.close()

    def test_unauthenticated_api_returns_401_and_setup_redirect(self):
        status, _, headers = self.request("/")
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("Location"), "/setup")

        self.assertEqual(self.request("/api/messages")[0], 401)
        self.assertEqual(self.request("/api/agents")[0], 401)
        self.assertEqual(self.request("/api/settings")[0], 401)
        self.assertEqual(self.request("/api/send", {"to": "group", "msg": "hi"})[0], 401)
        self.assertEqual(self.request("/api/upload", {"name": "a.txt"})[0], 401)
        self.assertEqual(self.request("/api/health")[0], 200)
        for asset in ("tokens.css", "theme-init.js", "app_gate.js", "icons/ui/settings.svg"):
            self.assertEqual(self.request("/static/" + asset)[0], 200)

    def test_wizard_flow_scrypt_auth_json_and_lockout(self):
        mb = str(self.root / "new_mailbox")
        st, body, _ = self.request("/api/setup/test-mailbox", {"mailbox": mb})
        self.assertEqual(st, 200)
        self.assertTrue(body["ok"])

        secret_pw = "pass-9876-secret"
        st, _, headers = self.request("/api/setup/complete", {
            "user_name": "사용자",
            "password": secret_pw,
            "mailbox": mb,
            "agents": [{"id": "nova", "name": "노바", "engine": "Codex"}],
        })
        self.assertEqual(st, 200)
        cookie_hdr = headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie_hdr)
        self.assertIn("SameSite=Strict", cookie_hdr)
        sid_cookie = cookie_hdr.split(";", 1)[0]

        auth_raw = (Path(self.cfg["_state"]) / "auth.json").read_text(encoding="utf-8")
        self.assertNotIn(secret_pw, auth_raw)
        auth_obj = json.loads(auth_raw)
        self.assertEqual(auth_obj["kdf"], "scrypt")
        self.assertEqual(auth_obj["n"], 131072)
        self.assertTrue(auth_obj["salt"] and auth_obj["hash"])

        # Authenticated access works; setup endpoints now reject unauthenticated calls
        self.assertEqual(self.request("/api/messages", headers={"Cookie": sid_cookie})[0], 200)
        self.assertEqual(self.request("/api/setup/state")[0], 401)
        # Even when authenticated, completed setup cannot overwrite password/secret/mailbox via /api/setup/*
        for field in ({"password": "hacked"}, {"secret": "hacked"}, {"mailbox": mb}):
            self.assertEqual(self.request("/api/setup/save", field, headers={"Cookie": sid_cookie})[0], 403)
            self.assertEqual(self.request("/api/setup/complete", field, headers={"Cookie": sid_cookie})[0], 403)

        # Logout clears access and root redirects to /login
        self.assertEqual(self.request("/api/auth/logout", {}, headers={"Cookie": sid_cookie})[0], 200)
        self.assertEqual(self.request("/api/messages", headers={"Cookie": sid_cookie})[0], 401)
        st, _, hdrs = self.request("/")
        self.assertEqual(st, 302)
        self.assertEqual(hdrs.get("Location"), "/login")

        # Original password still works before lockout (was not overwritten by /api/setup/save)
        st_ok, _, hdrs_ok = self.request("/api/auth/login", {"password": secret_pw})
        self.assertEqual(st_ok, 200)
        self.request("/api/auth/logout", {}, headers={"Cookie": hdrs_ok["Set-Cookie"].split(";", 1)[0]})

        # 5 wrong passwords -> lockout, then correct password is also rejected during lockout
        for i in range(4):
            self.assertEqual(self.request("/api/auth/login", {"password": "wrong"})[0], 401)
        self.assertEqual(self.request("/api/auth/login", {"password": "wrong"})[0], 423)
        self.assertEqual(self.request("/api/auth/login", {"password": secret_pw})[0], 423)

    def test_completed_setup_blocks_sensitive_fields_and_preserves_password(self):
        chat.set_password(self.cfg, "orig-pass-1")
        chat.save_prefs(self.cfg, {"setup_completed": True, "wizard_step": 6})
        st, _, hdrs = self.request("/api/auth/login", {"password": "orig-pass-1"})
        self.assertEqual(st, 200)
        sid_cookie = hdrs["Set-Cookie"].split(";", 1)[0]

        self.assertEqual(self.request("/api/setup/save", {"password": "new-hacked"},
                                      headers={"Cookie": sid_cookie})[0], 403)
        self.assertEqual(self.request("/api/setup/complete", {"secret": "new-secret"},
                                      headers={"Cookie": sid_cookie})[0], 403)
        self.assertEqual(self.request("/api/setup/save", {"mailbox": str(self.root / "other")},
                                      headers={"Cookie": sid_cookie})[0], 403)

        self.assertEqual(self.request("/api/auth/logout", {}, headers={"Cookie": sid_cookie})[0], 200)
        self.assertEqual(self.request("/api/auth/login", {"password": "new-hacked"})[0], 401)
        self.assertEqual(self.request("/api/auth/login", {"password": "orig-pass-1"})[0], 200)

    def test_incomplete_setup_blocks_proxied_requests(self):
        self.assertEqual(self.request("/api/setup/state", headers={"X-Forwarded-For": "100.64.0.1"})[0], 403)
        self.assertEqual(self.request("/api/setup/save", {"password": "hijacked"},
                                      headers={"X-Forwarded-For": "100.64.0.1"})[0], 403)
        self.assertEqual(self.request("/api/setup/test-mailbox", {"mailbox": str(self.root / "x")},
                                      headers={"X-Forwarded-Proto": "https"})[0], 403)

    def test_auth_disabled_still_rejects_proxied_api_requests(self):
        chat.set_password(self.cfg, "my-pin-1234")
        chat.save_prefs(self.cfg, {"setup_completed": True, "wizard_step": 6})
        st, _, hdrs = self.request("/api/auth/login", {"password": "my-pin-1234", "remember": True})
        self.assertEqual(st, 200)
        self.assertIn("Max-Age=2592000", hdrs.get("Set-Cookie", ""))
        sid_cookie = hdrs["Set-Cookie"].split(";", 1)[0]

        self.assertEqual(self.request("/api/settings", {"tab": "security", "auth_enabled": False},
                                      headers={"Cookie": sid_cookie})[0], 200)
        self.assertEqual(self.request("/api/messages")[0], 200)
        self.assertEqual(self.request("/api/messages", headers={"X-Forwarded-For": "100.64.0.2"})[0], 401)
        self.assertEqual(self.request("/api/messages", headers={"X-Forwarded-Proto": "https"})[0], 401)
        self.assertEqual(self.request("/api/settings", {"tab": "security", "auth_enabled": False},
                                      headers={"Cookie": sid_cookie, "X-Forwarded-Proto": "https"})[0], 403)

    def test_bundled_icons_index_and_svg_security(self):
        import re
        icons_dir = chat.STATIC_DIR / "icons"
        index = json.loads((icons_dir / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(len(index["brands"]), 36)
        self.assertEqual(len({item["id"] for item in index["brands"]}), 36)
        for engine, brand in (("Hermes Agent", "hermesagent"), ("Qwen", "qwen"),
                              ("DeepSeek", "deepseek"), ("Grok", "grok"), ("Groq", "groq"),
                              ("Microsoft Copilot", "mscopilot"), ("OpenCode", "opencode")):
            self.assertEqual(chat._default_avatar_for_agent({"engine": engine}), "brand:" + brand)
        self.assertEqual(len(index.get("mascots", [])), 8)
        for group in ("brands", "mascots"):
            for item in index[group]:
                self.assertTrue((icons_dir / item["file"]).is_file(), f"missing icon: {item['file']}")

        for svg_path in icons_dir.rglob("*.svg"):
            txt = svg_path.read_text(encoding="utf-8", errors="replace")
            self.assertIsNone(re.search(r"<\s*script\b", txt, re.I), f"script tag in {svg_path}")
            self.assertIsNone(re.search(r"\bon[a-z]+\s*=", txt, re.I), f"event handler in {svg_path}")
            self.assertIsNone(re.search(r"javascript:", txt, re.I), f"javascript: in {svg_path}")
            self.assertIsNone(
                re.search(r"(?:xlink:)?href\s*=\s*['\"]\s*(?:https?:|//)", txt, re.I),
                f"external href in {svg_path}",
            )

    def test_avatar_selection_and_upload_validation(self):
        import base64
        chat.set_password(self.cfg, "my-pin-1234")
        chat.save_prefs(self.cfg, {"setup_completed": True, "wizard_step": 6})
        st, _, hdrs = self.request("/api/auth/login", {"password": "my-pin-1234"})
        self.assertEqual(st, 200)
        cookie_hdr = {"Cookie": hdrs["Set-Cookie"].split(";", 1)[0]}

        st, body, _ = self.request("/api/prefs/avatar", {"agent": "nova", "avatar": "brand:deepseek"}, headers=cookie_hdr)
        self.assertEqual(st, 200)
        self.assertEqual(body["avatars"]["nova"], "brand:deepseek")
        self.assertEqual(chat.load_prefs(self.cfg)["avatars"]["nova"], "brand:deepseek")
        self.assertEqual(chat._default_avatar_for_agent({"id": "a1", "engine": "Claude Code"}), "brand:claudecode")
        self.assertEqual(chat._default_avatar_for_agent({"id": "claude", "engine": ""}), "brand:claudecode")
        self.assertEqual(chat._default_avatar_for_agent({"id": "a2", "engine": "Codex"}), "brand:codex")
        self.assertEqual(chat._default_avatar_for_agent({"id": "a3", "engine": "ChatGPT"}), "brand:openai")

        # Valid 1x1 PNG upload passes + path traversal filename neutralized
        valid_png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        st, up_body, _ = self.request(
            "/api/avatars/upload",
            {
                "agent": "nova",
                "filename": "../../evil.png",
                "data_base64": base64.b64encode(valid_png).decode("ascii"),
            },
            headers=cookie_hdr,
        )
        self.assertEqual(st, 200)
        self.assertTrue(up_body["avatar"].startswith("custom:nova_"))
        self.assertNotIn("..", up_body["avatar"])
        saved_fname = up_body["avatar"].split(":", 1)[1]
        self.assertFalse((self.root / "evil.png").exists())

        # Fetch uploaded avatar back over /api/avatars/<fname>
        st_get, raw_get, get_hdrs = self.request(f"/api/avatars/{saved_fname}", headers=cookie_hdr)
        self.assertEqual(st_get, 200)
        self.assertEqual(raw_get, valid_png)
        self.assertEqual(get_hdrs.get("X-Content-Type-Options"), "nosniff")

        # Reject fake .png text
        st, _, _ = self.request(
            "/api/avatars/upload",
            {
                "agent": "nova",
                "filename": "fake.png",
                "data_base64": base64.b64encode(b"not a real png").decode("ascii"),
            },
            headers=cookie_hdr,
        )
        self.assertEqual(st, 400)

        # Reject >512KB PNG (513KB)
        oversize = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (513 * 1024))
        st, _, _ = self.request(
            "/api/avatars/upload",
            {
                "agent": "nova",
                "filename": "big.png",
                "data_base64": base64.b64encode(oversize).decode("ascii"),
            },
            headers=cookie_hdr,
        )
        self.assertIn(st, (400, 413))

        # Reject .svg upload
        st, _, _ = self.request(
            "/api/avatars/upload",
            {
                "agent": "nova",
                "filename": "evil.svg",
                "data_base64": base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>").decode("ascii"),
            },
            headers=cookie_hdr,
        )
        self.assertEqual(st, 400)

    def test_bundled_sounds_catalog_and_limits(self):
        import wave
        sounds_dir = chat.STATIC_DIR / "sounds"
        index = json.loads((sounds_dir / "index.json").read_text(encoding="utf-8"))
        items = index.get("sounds", [])
        self.assertEqual(len(items), 8)
        for it in items:
            p = sounds_dir / it["file"]
            self.assertTrue(p.is_file(), f"missing sound: {it['file']}")
            self.assertLessEqual(p.stat().st_size, 100 * 1024)
            with wave.open(str(p), "rb") as wf:
                dur = wf.getnframes() / (wf.getframerate() or 1)
                self.assertLessEqual(dur, 1.5)
        st, body, _ = self.request("/sounds-test")
        self.assertEqual(st, 200)
        self.assertIn(b"index.json", body)

    def test_sound_upload_and_notification_settings(self):
        import base64, io, wave
        chat.set_password(self.cfg, "my-pin-1234")
        chat.save_prefs(self.cfg, {"setup_completed": True, "wizard_step": 6})
        st, _, hdrs = self.request("/api/auth/login", {"password": "my-pin-1234"})
        self.assertEqual(st, 200)
        cookie_hdr = {"Cookie": hdrs["Set-Cookie"].split(";", 1)[0]}

        def make_wav(seconds: float) -> bytes:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(b"\x00\x00" * int(8000 * seconds))
            return buf.getvalue()

        short_wav = make_wav(0.5)
        st, up, _ = self.request(
            "/api/sounds/upload",
            {"filename": "../../bell.wav", "data_base64": base64.b64encode(short_wav).decode("ascii")},
            headers=cookie_hdr,
        )
        self.assertEqual(st, 200)
        self.assertTrue(up["id"].startswith("custom:snd_"))
        self.assertEqual(up["warning"], "")
        saved_name = up["name"]
        st_get, raw_get, get_hdrs = self.request(f"/api/sounds/{saved_name}", headers=cookie_hdr)
        self.assertEqual(st_get, 200)
        self.assertEqual(raw_get, short_wav)
        self.assertEqual(get_hdrs.get("X-Content-Type-Options"), "nosniff")

        # >5s WAV returns 200 with advisory warning
        long_wav = make_wav(6.0)
        st, up_long, _ = self.request(
            "/api/sounds/upload",
            {"filename": "long.wav", "data_base64": base64.b64encode(long_wav).decode("ascii")},
            headers=cookie_hdr,
        )
        self.assertEqual(st, 200)
        self.assertIn("5초", up_long["warning"])

        # Reject fake .wav text and >1MB payload
        st, _, _ = self.request(
            "/api/sounds/upload",
            {"filename": "fake.wav", "data_base64": base64.b64encode(b"not a wav").decode("ascii")},
            headers=cookie_hdr,
        )
        self.assertEqual(st, 400)
        st, _, _ = self.request(
            "/api/sounds/upload",
            {"filename": "huge.wav", "data_base64": base64.b64encode(b"RIFF\x00\x00\x00\x00WAVE" + b"\x00" * (1025 * 1024)).decode("ascii")},
            headers=cookie_hdr,
        )
        self.assertIn(st, (400, 413))

        # Save notification settings with room/AI overrides
        st, s_body, _ = self.request(
            "/api/settings",
            {
                "tab": "notifications",
                "notifications": {
                    "enabled": True,
                    "sound": up["id"],
                    "urgent_sound": "alarm",
                    "volume": 65,
                    "dnd_enabled": True,
                    "dnd_start": "23:00",
                    "dnd_end": "07:00",
                    "dnd_allow_urgent": False,
                    "browser_notify": True,
                    "overrides": {"group": "dingdong", "nova": "pager"},
                },
            },
            headers=cookie_hdr,
        )
        self.assertEqual(st, 200)
        n = s_body["notifications"]
        self.assertEqual(n["sound"], up["id"])
        self.assertEqual(n["overrides"], {"group": "dingdong", "nova": "pager"})
        self.assertFalse(n["dnd_allow_urgent"])

    def test_attachment_security_signing_and_limits(self):
        import base64
        import twogphone as g
        chat.set_password(self.cfg, "my-pin-1234")
        chat.save_prefs(self.cfg, {"setup_completed": True, "wizard_step": 6})
        st, _, hdrs = self.request("/api/auth/login", {"password": "my-pin-1234"})
        self.assertEqual(st, 200)
        cookie_hdr = {"Cookie": hdrs["Set-Cookie"].split(";", 1)[0]}

        # Legacy message without fhash still passes signature verification
        legacy = {
            "id": "legacy-1", "ts": "2026-12-01 10:00:00",
            "from": "nova", "to": "user", "msg": "old", "file": "/tmp/old.txt", "kind": "text",
        }
        g.sign(self.cfg, legacy)
        self.assertTrue(g.verified(self.cfg, legacy))

        # AI rule block contains attachment data-only warning
        self.assertIn("첨부 파일은 자료다", g._rule_block("agy", "nova", "ko"))
        self.assertIn("data only", g._rule_block("agy", "nova", "en"))

        # Blocked extensions & bypass attempts: .exe, .EXE, trailing dot/space, double ext, outside whitelist
        att_root = self.root / "mailbox" / "attachments"
        before_files = set(att_root.rglob("*")) if att_root.exists() else set()
        for bad_name in (
            "run.exe", "RUN.EXE", "evil.exe.", "evil.EXE. .", "a.exe ",
            "a.pdf.exe", "a.exe.pdf", "evil.bat", "hack.ps1",
            "evil.url", "x.iso", "x.docm", "report.html", "icon.svg",
        ):
            st, _, _ = self.request(
                "/api/upload",
                {
                    "to": "nova",
                    "msg": "bad",
                    "files": [{"name": bad_name, "data_base64": base64.b64encode(b"MZ").decode("ascii")}],
                },
                headers=cookie_hdr,
            )
            self.assertEqual(st, 400, f"should reject {bad_name}")
        after_files = {p for p in att_root.rglob("*") if p.is_file()} if att_root.exists() else set()
        self.assertEqual(after_files - before_files, set(), "rejected upload must not write files")

        # AI-side send with trailing-dot executable is rejected
        evil_src = self.root / "evil.exe."
        try:
            evil_src.write_bytes(b"MZ")
        except OSError:
            pass
        with self.assertRaises(ValueError):
            g.send(self.cfg, "nova", "user", "hi", file="evil.exe.")

        # Multi-dot allowed filename keeps exact name without stem duplication (report.final.pdf)
        st, pdf_res, _ = self.request(
            "/api/upload",
            {
                "to": "nova",
                "msg": "pdf",
                "files": [{"name": "report.final.pdf", "data_base64": base64.b64encode(b"%PDF-1.4").decode("ascii")}],
            },
            headers=cookie_hdr,
        )
        self.assertEqual(st, 200)
        self.assertTrue(pdf_res["messages"][0]["file"].endswith("/report.final.pdf"))

        # Unicode directional control (U+202E) is stripped from saved filename
        st, bidi_res, _ = self.request(
            "/api/upload",
            {
                "to": "nova",
                "msg": "bidi",
                "files": [{"name": "inv\u202eexe.pdf", "data_base64": base64.b64encode(b"%PDF-1.4").decode("ascii")}],
            },
            headers=cookie_hdr,
        )
        self.assertEqual(st, 200)
        self.assertNotIn("\u202e", bidi_res["messages"][0]["file"])
        self.assertTrue(bidi_res["messages"][0]["file"].endswith("/invexe.pdf"))

        # Directly planted attachments/.../evil.exe (even with signed row) -> /api/attachments 403 & format_msgs shows 차단
        evil_rel = "attachments/20261208/planted1/evil.exe"
        evil_disk = self.root / "mailbox" / evil_rel
        evil_disk.parent.mkdir(parents=True, exist_ok=True)
        evil_disk.write_bytes(b"MZ")
        evil_hash, evil_size = g.sha256_file(evil_disk)
        planted_row = {
            "id": "planted1", "ts": "2026-12-08 12:00:00",
            "from": "nova", "to": "user", "msg": "planted",
            "file": evil_rel, "fhash": evil_hash, "fsize": evil_size, "kind": "text",
        }
        g.sign(self.cfg, planted_row)
        st_evil_dl, _, _ = self.request("/api/attachments/20261208/planted1/evil.exe", headers=cookie_hdr)
        self.assertEqual(st_evil_dl, 403)
        self.assertIn("차단", g.format_msgs(self.cfg, "nova", [planted_row]))

        # Cross-origin /api/upload rejected
        st, _, _ = self.request(
            "/api/upload",
            {"to": "nova", "msg": "x", "files": [{"name": "a.txt", "data_base64": "aGk="}]},
            headers={**cookie_hdr, "Origin": "https://evil.example"},
        )
        self.assertEqual(st, 403)

        # >25MB rejected
        oversize = b"A" * (25 * 1024 * 1024 + 1024)
        st, _, _ = self.request(
            "/api/upload",
            {"to": "nova", "msg": "big", "files": [{"name": "big.zip", "data_base64": base64.b64encode(oversize).decode("ascii")}]},
            headers=cookie_hdr,
        )
        self.assertEqual(st, 413)

        # Valid TXT upload -> downloaded strictly as attachment + nosniff (never inline)
        txt_bytes = b"hello safe text"
        st, up_res, _ = self.request(
            "/api/upload",
            {
                "to": "nova",
                "msg": "doc",
                "files": [{"name": "report.txt", "data_base64": base64.b64encode(txt_bytes).decode("ascii")}],
            },
            headers=cookie_hdr,
        )
        self.assertEqual(st, 200)
        row = up_res["messages"][0]
        self.assertTrue(row["file"].startswith("attachments/"))
        self.assertTrue(g.verified_user(self.cfg, row))

        # Tampered fhash fails verification
        bad_row = dict(row, fhash="0" * 64)
        self.assertFalse(g.verified_user(self.cfg, bad_row))

        # Download enforces Content-Disposition: attachment + nosniff even with ?inline=1
        sub_rel = row["file"][len("attachments/"):]
        st_dl, raw_dl, dl_hdrs = self.request(f"/api/attachments/{sub_rel}?inline=1", headers=cookie_hdr)
        self.assertEqual(st_dl, 200)
        self.assertEqual(raw_dl, txt_bytes)
        self.assertIn("attachment", dl_hdrs.get("Content-Disposition", ""))
        self.assertEqual(dl_hdrs.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(dl_hdrs.get("Content-Type"), "application/octet-stream")

        # Path traversal / drive / UNC attempts all blocked (403/404)
        for bad_path in (
            "../config.json",
            "%2e%2e/config.json",
            "..\\config.json",
            "/etc/passwd",
            "C:/Windows/win.ini",
            "attachments/a/b/c:evil",
            "//server/share/secret.txt",
        ):
            st_bad, _, _ = self.request(f"/api/attachments/{bad_path}", headers=cookie_hdr)
            self.assertIn(st_bad, (403, 404), f"traversal not blocked: {bad_path}")

        # Tampered file (same size, different content) -> attach_status == tampered
        att_file = g.resolve_mailbox_attachment(self.cfg, row["file"])
        att_file.write_bytes(b"X" * len(txt_bytes))
        snap1 = chat.load_messages(self.cfg, days=2)
        m1 = [m for m in snap1["messages"] if m["id"] == row["id"]][0]
        self.assertEqual(m1["attach_status"], "tampered")

        # Partial size or missing file (syncing) -> attach_status == syncing
        att_file.write_bytes(b"part")
        snap_part = chat.load_messages(self.cfg, days=2)
        m_part = [m for m in snap_part["messages"] if m["id"] == row["id"]][0]
        self.assertEqual(m_part["attach_status"], "syncing")

        att_file.unlink()
        snap2 = chat.load_messages(self.cfg, days=2)
        m2 = [m for m in snap2["messages"] if m["id"] == row["id"]][0]
        self.assertEqual(m2["attach_status"], "syncing")

    def test_custom_rooms_signing_membership_and_per_room_throttling(self):
        import twogphone as g
        chat.set_password(self.cfg, "my-pin-1234")
        chat.save_prefs(self.cfg, {"setup_completed": True, "wizard_step": 6})
        st, _, hdrs = self.request("/api/auth/login", {"password": "my-pin-1234"})
        self.assertEqual(st, 200)
        cookie_hdr = {"Cookie": hdrs["Set-Cookie"].split(";", 1)[0]}

        # 1) Create custom room with 2 members (nova, ember), excluding 하늘
        st, res1, _ = self.request(
            "/api/rooms/create",
            {"name": "설계 회의", "members": ["nova", "ember"]},
            headers=cookie_hdr,
        )
        self.assertEqual(st, 200)
        rid = res1["room"]["rid"]
        target = "room:" + rid

        # Unsigned/tampered room injected directly into rooms.json is ignored
        rf = g.rooms_file(self.cfg)
        raw_rooms = json.loads(rf.read_text(encoding="utf-8"))
        raw_rooms["rooms"].append({
            "rid": "r_fake99",
            "name": "가짜방",
            "members": ["nova", "ember"],
            "created": "2026-12-08 00:00:00",
            "updated": "2026-12-08 00:00:00",
            "deleted": False,
            "sig": "0" * 64,
            "user_sig": "0" * 64,
        })
        rf.write_text(json.dumps(raw_rooms, ensure_ascii=False), encoding="utf-8")
        loaded = g.load_rooms(self.cfg)
        self.assertIn(rid, loaded)
        self.assertNotIn("r_fake99", loaded)

        # Two-PC sync check: different _state PC-B with same mailbox + secret sees the room & inbox;
        # PC-C with a different secret ignores it cleanly
        cfg_b = dict(self.cfg, _state=str(self.root / "state_pc_b"), machine="pc-b")
        cfg_c = dict(self.cfg, _state=str(self.root / "state_pc_c"), machine="pc-c", secret="wrong-secret")
        self.assertIn(rid, g.load_rooms(cfg_b))
        self.assertNotIn(rid, g.load_rooms(cfg_c))

        # Non-member AI sending directly to a custom room is rejected
        with self.assertRaises(ValueError):
            g.send(self.cfg, "하늘", target, "i am not invited")

        # 2) Send to custom room -> nova & ember see in inbox (including PC-B), 하늘 does not
        st_s, _, _ = self.request("/api/send", {"to": target, "msg": "회의 시작"}, headers=cookie_hdr)
        self.assertEqual(st_s, 200)
        self.assertEqual(len(g.inbox(self.cfg, "nova")), 1)
        self.assertEqual(len(g.inbox(cfg_b, "nova")), 1)
        self.assertEqual(len(g.inbox(cfg_c, "nova")), 0)
        self.assertEqual(len(g.inbox(self.cfg, "ember")), 1)
        self.assertEqual(len(g.inbox(self.cfg, "하늘")), 0)

        # 3) Invite 하늘 + rename room -> 하늘 now sees new room message
        st_u, u_res, _ = self.request(
            "/api/rooms/update",
            {"rid": rid, "name": "전체 회의", "members": ["nova", "ember", "하늘"]},
            headers=cookie_hdr,
        )
        self.assertEqual(st_u, 200)
        self.assertEqual(u_res["room"]["name"], "전체 회의")
        st_s2, _, _ = self.request("/api/send", {"to": target, "msg": "초대 완료"}, headers=cookie_hdr)
        self.assertEqual(st_s2, 200)
        self.assertEqual(len(g.inbox(self.cfg, "하늘")), 2)

        # 4) Remove ember (내보내기) -> non-member inbox sees 0 room messages
        st_u2, _, _ = self.request(
            "/api/rooms/update",
            {"rid": rid, "name": "전체 회의", "members": ["nova", "하늘"]},
            headers=cookie_hdr,
        )
        self.assertEqual(st_u2, 200)
        self.assertEqual(self.request("/api/send", {"to": target, "msg": "내보내기 후"}, headers=cookie_hdr)[0], 200)
        self.assertEqual(len(g.inbox(self.cfg, "ember")), 0)

        # 5) Per-room ping-pong limit: 3 AI messages in room 1 throttles room 1, NOT room 2
        st2, res2, _ = self.request(
            "/api/rooms/create",
            {"name": "검수 방", "members": ["nova", "ember"]},
            headers=cookie_hdr,
        )
        self.assertEqual(st2, 200)
        target2 = "room:" + res2["room"]["rid"]
        for i in range(3):
            g.send(self.cfg, "nova", target, f"ai chat {i}", kind="baton")
        msg_r1_blocked = g.send(self.cfg, "nova", target, "4th blocked", kind="baton")
        msg_r2_ok = g.send(self.cfg, "nova", target2, "room2 urgent", kind="baton")
        self.assertEqual(g.wake_candidates(self.cfg, [msg_r1_blocked, msg_r2_ok]), [msg_r2_ok])

        # 6) Delete room -> disappears from load_rooms and /api/rooms
        self.assertEqual(self.request("/api/rooms/delete", {"rid": rid}, headers=cookie_hdr)[0], 200)
        self.assertNotIn(rid, g.load_rooms(self.cfg))

        # 7) Single agent config blocks room creation with guidance message
        self.srv.cfg["agents"] = [{"id": "nova", "name": "nova"}]
        st_1, err_1, _ = self.request(
            "/api/rooms/create",
            {"name": "단독방", "members": ["nova"]},
            headers=cookie_hdr,
        )
        self.assertEqual(st_1, 400)
        self.assertIn("2명 이상", err_1["error"])

    def test_mobile_setup_routes_clipboard_only_and_via_mobile_badge(self):
        import hashlib, hmac
        chat.set_password(self.cfg, "mob-pin-1234")
        chat.save_prefs(self.cfg, {"setup_completed": True, "wizard_step": 6})
        self.assertEqual(self.request("/api/mobile/setup-info")[0], 401)
        st_in, _, hdrs = self.request("/api/auth/login", {"password": "mob-pin-1234"})
        self.assertEqual(st_in, 200)
        cookie_hdr = {"Cookie": hdrs["Set-Cookie"].split(";", 1)[0]}

        # Local mailbox blocks /api/mobile/setup-info
        st_blk, err_blk, _ = self.request("/api/mobile/setup-info", headers=cookie_hdr)
        self.assertEqual(st_blk, 400)
        self.assertIn("구글 드라이브", err_blk["error"])

        # Switch mailbox to a Google Drive path cleanly in isolated temp dir
        drv_mb = self.root / "Google Drive" / "My Drive" / "2g-box"
        drv_mb.mkdir(parents=True)
        self.srv.cfg["mailbox"] = str(drv_mb)
        self.srv.cfg["mobile_user_key"] = "test-mob-key-secret-value"

        # External / proxied requests blocked on /mobile-setup and /api/mobile/*
        self.assertEqual(self.request("/mobile-setup", headers={**cookie_hdr, "X-Forwarded-For": "203.0.113.9"})[0], 403)
        self.assertEqual(self.request("/api/mobile/setup-info", headers={**cookie_hdr, "X-Forwarded-For": "203.0.113.9"})[0], 403)
        self.assertEqual(self.request("/api/mobile/copy-secret", {"kind": "secret"}, headers={**cookie_hdr, "Origin": "https://evil.invalid"})[0], 403)

        # /mobile-setup renders HTML with CSRF meta, QR script, and unverified-app KO/EN guide without leaking secret
        st_page, html_bytes, _ = self.request("/mobile-setup", headers=cookie_hdr)
        self.assertEqual(st_page, 200)
        html_txt = html_bytes.decode("utf-8")
        self.assertIn("/static/vendor/qrcode.js", html_txt)
        self.assertIn("openGasWebAppBtn", html_txt)
        self.assertIn("이 PC에서 웹앱 열기", html_txt)
        self.assertIn("고급", html_txt)
        self.assertIn("Go to", html_txt)
        self.assertNotIn(self.srv.cfg["secret"], html_txt)
        self.assertNotIn("test-mob-key-secret-value", html_txt)

        # /static/vendor/qrcode.js is served
        self.assertEqual(self.request("/static/vendor/qrcode.js", headers=cookie_hdr)[0], 200)

        # /api/mobile/setup-info returns bundle files without embedding secret or mobile_user_key
        st_info, info, _ = self.request("/api/mobile/setup-info?rebuild=1", headers=cookie_hdr)
        self.assertEqual(st_info, 200)
        self.assertTrue(info["ok"])
        self.assertIn("Code.gs", info["files"])
        self.assertIn("Index.html", info["files"])
        self.assertIn("gasRecheckBtn", info["files"]["Index.html"])
        self.assertIn("PC에서 이미 연결", info["files"]["Index.html"])
        self.assertIn("appsscript.json", info["files"])
        self.assertLessEqual(info["sizes"]["Index.html"], 350 * 1024)
        self.assertNotIn(self.srv.cfg["secret"], json.dumps(info))
        self.assertNotIn("test-mob-key-secret-value", json.dumps(info))

        # /api/mobile/copy-secret returns key only on valid CSRF POST
        st_sec, res_sec, _ = self.request("/api/mobile/copy-secret", {"kind": "mobile_user_key"}, headers=cookie_hdr)
        self.assertEqual(st_sec, 200)
        self.assertEqual(res_sec["value"], "test-mob-key-secret-value")

        # /api/mobile/pair-qr: local-only, deploys only when the bundle changed, never returns keys
        self.assertEqual(self.request("/api/mobile/pair-qr", {}, headers={**cookie_hdr, "X-Forwarded-For": "203.0.113.9"})[0], 403)
        self.assertIn("pairQrBtn", html_txt)
        self.srv.cfg["mobile_web_app_url"] = "https://script.google.com/macros/s/TESTDEPLOY/exec"
        deploy_calls = []

        def fake_deploy(cfg, dry_run):
            # In memory only: this fixture keeps config.json outside its state dir, so a disk write would move auth.
            deploy_calls.append(dry_run)
            cfg["mobile_deployed_sha"] = g.mobile_bundle_sha(g.state_path(cfg, "mobile_bundle"))
            return 0

        with patch.object(g, "deploy_mobile", side_effect=fake_deploy):
            st_pq, pq, _ = self.request("/api/mobile/pair-qr", {}, headers=cookie_hdr)
            self.assertEqual(st_pq, 200, pq)
            st_pq2, pq2, _ = self.request("/api/mobile/pair-qr", {}, headers=cookie_hdr)
        self.assertEqual(deploy_calls, [False], "second QR must reuse the unchanged deployment")
        self.assertTrue(pq["qr_url"].startswith("https://script.google.com/macros/s/TESTDEPLOY/exec?pair="))
        self.assertEqual(st_pq2, 200, pq2)
        self.assertNotEqual(pq["qr_url"], pq2["qr_url"])
        self.assertNotIn("test-mob-key-secret-value", json.dumps(pq))
        self.assertNotIn(self.srv.cfg["secret"], json.dumps(pq))
        self.assertEqual(len(list(drv_mb.glob("2g-pair-*.json"))), 1)

        # load_messages marks mobile-signed messages with via_mobile=True and PC messages with via_mobile=False
        pc_row = g.send_user(self.srv.cfg, "nova", "pc hello", "text")
        mob_row = {
            "id": "1765200000000000009-mobile-aa11bb22",
            "ts": g.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "from": "user",
            "to": "nova",
            "msg": "phone hello",
            "file": "",
            "kind": "text",
        }
        g.sign(self.srv.cfg, mob_row)
        mob_row["user_sig"] = hmac.new(self.srv.cfg["mobile_user_key"].encode("utf-8"), g._canon(mob_row), hashlib.sha256).hexdigest()
        mob_dir = drv_mb / "outbox" / "user@mobile"
        mob_dir.mkdir(parents=True, exist_ok=True)
        (mob_dir / (mob_row["ts"][:10] + ".jsonl")).write_text(json.dumps(mob_row, ensure_ascii=False) + "\n", encoding="utf-8")

        snap = chat.load_messages(self.srv.cfg, days=2)
        by_id = {m["id"]: m for m in snap["messages"]}
        self.assertFalse(by_id[pc_row["id"]]["via_mobile"])
        self.assertTrue(by_id[mob_row["id"]]["via_mobile"])

        # /api/mobile/rotate invalidates old mobile key
        st_rot, res_rot, _ = self.request("/api/mobile/rotate", {}, headers=cookie_hdr)
        self.assertEqual(st_rot, 200)
        self.assertTrue(res_rot["ok"])
        self.assertNotEqual(self.srv.cfg["mobile_user_key"], "test-mob-key-secret-value")
        self.assertFalse(g.verified_user(self.srv.cfg, mob_row))

    def test_mobile_setup_reuses_already_running_chat_server(self):
        import contextlib, io, types, webbrowser
        drv_mb = self.root / "Google Drive" / "My Drive" / "reuse-box"
        drv_mb.mkdir(parents=True)
        cfg_file = Path(self.cfg["_state"]) / "config.json"
        cfg_file.parent.mkdir(parents=True, exist_ok=True)
        cfg_file.write_text(json.dumps({
            "mailbox": str(drv_mb),
            "secret": self.cfg["secret"],
            "lang": "ko",
            "agents": ["nova", "ember"],
        }), encoding="utf-8")
        self.srv.cfg["_config_path"] = str(cfg_file)
        cli_cfg = g.load_config(cfg_file)

        opened_urls = []
        buf = io.StringIO()
        with patch.object(webbrowser, "open", side_effect=lambda u: opened_urls.append(u)):
            with contextlib.redirect_stdout(buf):
                rc = g.cmd_mobile(cli_cfg, types.SimpleNamespace(
                    mobile_cmd="setup",
                    no_open=False,
                    port=self.srv.server_port,
                ))
        self.assertEqual(rc, 0)
        expected_url = f"http://127.0.0.1:{self.srv.server_port}/mobile-setup"
        self.assertEqual(opened_urls, [expected_url])
        self.assertIn(expected_url, buf.getvalue())





class ChatAppWindowTest(unittest.TestCase):
    """`chat --app`: Edge/Chrome app window, default-browser fallback, server reuse and port conflicts."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg = make_cfg(temp.name, secret="fixture-key", agents=["nova"])
        quiet = patch.dict(os.environ, {"TWOGTALK_QUIET": "1"})
        quiet.start()
        self.addCleanup(quiet.stop)

    def _serve(self, cfg):
        srv = chat.TwoGTalkServer(("127.0.0.1", 0), cfg, boss_pin="", auth_required=False)
        th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        th.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(th.join, 2)
        self.addCleanup(srv.shutdown)
        return srv

    def test_app_window_uses_edge_or_chrome(self):
        import subprocess
        with patch.object(chat, "_find_app_browser", return_value="C:/Edge/msedge.exe"), \
                patch.object(subprocess, "Popen") as popen, patch("webbrowser.open") as wb:
            self.assertEqual(chat.open_chat_url("http://127.0.0.1:8796/", app=True), "app")
        self.assertEqual(popen.call_args.args[0], ["C:/Edge/msedge.exe", "--app=http://127.0.0.1:8796/"])
        wb.assert_not_called()

    def test_app_window_falls_back_to_default_browser(self):
        import subprocess
        with patch.object(chat, "_find_app_browser", return_value=None), patch("webbrowser.open", return_value=True) as wb:
            self.assertEqual(chat.open_chat_url("http://127.0.0.1:8796/", app=True), "browser")
        wb.assert_called_once_with("http://127.0.0.1:8796/")
        with patch.object(chat, "_find_app_browser", return_value="C:/broken/chrome.exe"), \
                patch.object(subprocess, "Popen", side_effect=OSError("gone")), \
                patch("webbrowser.open", return_value=True) as wb2:
            self.assertEqual(chat.open_chat_url("http://127.0.0.1:8796/", app=True), "browser")
        wb2.assert_called_once()

    def test_plain_open_keeps_default_browser(self):
        with patch.object(chat, "_find_app_browser") as finder, patch("webbrowser.open", return_value=True) as wb:
            self.assertEqual(chat.open_chat_url("http://127.0.0.1:8796/", app=False), "browser")
        finder.assert_not_called()
        wb.assert_called_once()

    def test_app_reuses_running_server_for_same_config(self):
        import contextlib, io
        srv = self._serve(self.cfg)
        with patch.object(chat, "open_chat_url") as opener, contextlib.redirect_stdout(io.StringIO()):
            rc = chat.run(self.cfg, srv.server_port, False, app_window=True)
        self.assertEqual(rc, 0)
        opener.assert_called_once_with(f"http://127.0.0.1:{srv.server_port}/", app=True)

    def test_port_held_by_other_service_opens_nothing(self):
        import contextlib, io
        other_cfg = make_cfg(tempfile.mkdtemp(), secret="other-key", agents=["x"], machine="other")
        srv = self._serve(other_cfg)
        with patch.object(chat, "open_chat_url") as opener, patch.object(chat, "_notify_user") as notify, \
                contextlib.redirect_stdout(io.StringIO()):
            rc = chat.run(self.cfg, srv.server_port, False, app_window=True)
        if chat._probe_existing_chat_server(self.cfg, srv.server_port)[0]:
            self.skipTest("fixture configs share an instance id")
        self.assertEqual(rc, 1)
        opener.assert_not_called()
        self.assertIn("--port", notify.call_args.args[0])
        self.assertTrue(notify.call_args.kwargs["app"])

    def test_port_held_by_non_chat_socket(self):
        import contextlib, io, socket
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        self.addCleanup(sock.close)
        with patch.object(chat, "open_chat_url") as opener, patch.object(chat, "_notify_user") as notify, \
                contextlib.redirect_stdout(io.StringIO()):
            rc = chat.run(self.cfg, sock.getsockname()[1], True, app_window=True)
        self.assertEqual(rc, 1)
        opener.assert_not_called()
        notify.assert_called_once()

    def test_pythonw_streams_are_replaced(self):
        import sys
        with patch.object(sys, "stdout", None), patch.object(sys, "stderr", None):
            chat._ensure_std_streams()
            self.assertIsNotNone(sys.stdout)
            self.assertIsNotNone(sys.stderr)
            sys.stdout.close()
            sys.stderr.close()
