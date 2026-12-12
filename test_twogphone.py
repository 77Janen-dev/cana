"""Self-checks for 2g-phone. Run: python -m unittest -v test_twogphone"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["TWOG_FORCE_HOOK"] = "1"  # tests run under `python -m unittest`, not a background agent
import twogphone as g

_DESKTOP_TMP = None


def setUpModule():
    # keep every install test away from the real Desktop (the CANA shortcut is written there on Windows)
    global _DESKTOP_TMP
    _DESKTOP_TMP = tempfile.TemporaryDirectory()
    os.environ["TWOGPHONE_DESKTOP_DIR"] = _DESKTOP_TMP.name


def tearDownModule():
    os.environ.pop("TWOGPHONE_DESKTOP_DIR", None)
    if _DESKTOP_TMP is not None:
        _DESKTOP_TMP.cleanup()


def make_cfg(tmp, mailbox=None, machine="home", **extra):
    state = Path(tmp) / f"state-{machine}"
    state.mkdir(parents=True, exist_ok=True)
    cfgfile = state / "config.json"
    cfgfile.write_text(json.dumps(dict({"mailbox": mailbox or str(Path(tmp) / "mailbox"), "machine": machine,
                                        "aliases": {"클로드": "claude", "코덱스": "codex"}}, **extra)), encoding="utf-8")
    return g.load_config(cfgfile)


class MobileDeployTest(unittest.TestCase):
    def test_dry_run_creates_nothing_and_calls_no_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "unused" / "config.json"
            cfg = g.load_config(config)
            with patch.object(g, "_clasp_command") as clasp:
                self.assertEqual(g.deploy_mobile(cfg, dry_run=True), 0)
            clasp.assert_not_called()
            self.assertFalse(config.parent.exists())

    def test_disabled_api_opens_settings_and_explains_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mailbox = root / "Google Drive" / "Mail"
            mailbox.mkdir(parents=True)
            cfg = g.load_config(root / "state" / "config.json")
            cfg["mailbox"] = str(mailbox)
            denied = g.subprocess.CompletedProcess(["clasp", "create-script"], 1, "", g.MOBILE_APPS_SCRIPT_SETTINGS)
            errors = io.StringIO()
            with patch.object(g, "_clasp_command", return_value=["clasp"]), \
                 patch.object(g.subprocess, "check_output", return_value=g.MOBILE_CLASP_VERSION), \
                 patch.object(g.subprocess, "run", return_value=denied), \
                 patch.object(g.webbrowser, "open", return_value=False) as browser, \
                 contextlib.redirect_stderr(errors):
                self.assertEqual(g.deploy_mobile(cfg, dry_run=False), 1)
            browser.assert_called_once_with(g.MOBILE_APPS_SCRIPT_SETTINGS)
            self.assertIn("rerun mobile deploy", errors.getvalue())
            self.assertIn(g.MOBILE_APPS_SCRIPT_SETTINGS, errors.getvalue())
            self.assertFalse(Path(cfg["_config_path"]).exists())

    def test_create_and_retry_update_keep_the_same_deployment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mailbox = root / "Google Drive" / "Mail"
            mailbox.mkdir(parents=True)
            cfg = g.load_config(root / "state" / "config.json")
            cfg["mailbox"] = str(mailbox)
            url = g.MOBILE_URL_PREFIX + "deployment_test/exec"
            deploy_calls = []

            def clasp(argv, *, cwd, **kwargs):
                command, *args = argv[1:]
                stdout = ""
                if command == "create-script":
                    self.assertFalse((cwd / "Index.html").exists())
                    (cwd / ".clasp.json").write_text('{"scriptId":"standalone","rootDir":"."}', encoding="utf-8")
                elif command == "list-deployments":
                    current = {"deploymentId": "deployment_test", "versionNumber": 1,
                               "description": g.MOBILE_DEPLOY_DESCRIPTION}
                    stdout = json.dumps([current] if deploy_calls else [{"deploymentId": "HEAD"}])
                elif command == "push":
                    manifest = json.loads((cwd / "appsscript.json").read_text(encoding="utf-8"))
                    self.assertEqual(manifest["webapp"]["access"], "MYSELF")
                    self.assertTrue((cwd / "Index.html").is_file())
                    self.assertTrue((cwd / "Code.gs").is_file())
                elif command == "create-deployment":
                    deploy_calls.append(args)
                    stdout = '{"deploymentId":"deployment_test"}'
                else:
                    self.fail(f"Unexpected clasp call: {command}")
                return g.subprocess.CompletedProcess(argv, 0, stdout, "")

            with patch.object(g, "_clasp_command", return_value=["clasp"]), \
                 patch.object(g.subprocess, "check_output", return_value=g.MOBILE_CLASP_VERSION), \
                 patch.object(g.subprocess, "run", side_effect=clasp):
                # Simulate losing the local URL write after Apps Script deployed it.
                with patch.object(g, "_save_cfg_fields", side_effect=OSError("local write failed")):
                    self.assertEqual(g.deploy_mobile(cfg, dry_run=False), 1)
                self.assertEqual(g.deploy_mobile(cfg, dry_run=False), 0)
                self.assertEqual(g.deploy_mobile(cfg, dry_run=False), 0)

            self.assertNotIn("--deploymentId", deploy_calls[0])
            self.assertEqual(deploy_calls[1][-2:], ["--deploymentId", "deployment_test"])
            self.assertEqual(deploy_calls[2][-2:], deploy_calls[1][-2:])
            self.assertEqual(g.load_config(Path(cfg["_config_path"]))["mobile_web_app_url"], url)
            self.assertFalse((Path(cfg["_state"]) / "mobile_deploy" / ".deploy-lock").exists())


class HookCommandTest(unittest.TestCase):
    def test_never_starts_with_bare_quote(self):
        # a leading quoted path is a string literal in PowerShell (Codex on Windows): hook exits 1
        for host in ("codex", "claude", "agy"):
            cmd = g.hook_command("prompt", "a", host)
            self.assertFalse(cmd.startswith('"') and host == "codex" and os.name == "nt", cmd)
            self.assertIn("hook prompt --agent a --host " + host, cmd)


class InitSecretTest(unittest.TestCase):
    def test_init_generates_secret_once_and_keeps_it(self):
        tmp = Path(tempfile.mkdtemp())
        old = g.CONFIG_PATH
        g.CONFIG_PATH = tmp / "config.json"
        try:
            mb = str(tmp / "mb")
            g.main(["init", "--mailbox", mb, "--lang", "ko"])
            first = json.loads(g.CONFIG_PATH.read_text(encoding="utf-8"))["secret"]
            self.assertEqual(len(first), 48)
            g.main(["init", "--mailbox", mb, "--lang", "ko"])  # re-init keeps the existing secret
            self.assertEqual(json.loads(g.CONFIG_PATH.read_text(encoding="utf-8"))["secret"], first)
            g.main(["init", "--mailbox", mb, "--secret", "shared"])  # explicit value still wins
            self.assertEqual(json.loads(g.CONFIG_PATH.read_text(encoding="utf-8"))["secret"], "shared")
        finally:
            g.CONFIG_PATH = old


class DrySummaryTest(unittest.TestCase):
    def test_masks_values_and_names_keys(self):
        p = Path(tempfile.mkdtemp()) / "config.toml"
        p.write_text('[mcp_servers.x.env]\nAPI_KEY = "sk-live-SECRET"\n', encoding="utf-8")
        new = p.read_text(encoding="utf-8") + 'writable_roots = ["C:/state"]\n'
        out = "\n".join(g.dry_summary(p, new, "toml"))
        self.assertIn("modify", out)
        self.assertIn("+ writable_roots = ***", out)
        self.assertNotIn("sk-live-SECRET", out)
        self.assertNotIn("C:/state", out)
        self.assertIn("no change", g.dry_summary(p, p.read_text(encoding="utf-8"), "toml")[0])
        self.assertIn("new file", g.dry_summary(p.with_name("none.json"), '{"a": 1}', "x")[0])


class MailboxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = make_cfg(self.tmp)

    def test_send_read_once_and_broadcast(self):
        g.send(self.cfg, "클로드", "코덱스", "hello")
        g.send(self.cfg, "claude", "all", "to everyone")
        self.assertEqual([m["msg"] for m in g.take(self.cfg, "codex")], ["hello", "to everyone"])
        self.assertEqual(g.take(self.cfg, "codex"), [])  # delivered once
        self.assertEqual(g.inbox(self.cfg, "claude"), [])  # sender never gets its own broadcast
        receipts = [m for m in g.all_messages(self.cfg) if m["kind"] == "read"]
        self.assertEqual(len(receipts[0]["ref"]), 2)

    def test_two_pcs_write_separate_files(self):
        away = make_cfg(self.tmp, mailbox=self.cfg["mailbox"], machine="laptop")
        g.send(away, "user", "codex", "from the laptop", kind="baton")
        g.send(self.cfg, "claude", "codex", "from home")
        files = sorted(p.parent.name for p in (Path(self.cfg["mailbox"]) / "outbox").glob("*/*.jsonl"))
        self.assertEqual(files, ["claude@home", "user@laptop"])
        self.assertEqual(len(g.inbox(self.cfg, "codex")), 2)
        self.assertEqual([m["msg"] for m in g.inbox(self.cfg, "codex", urgent_only=True)], ["from the laptop"])

    def test_half_synced_line_is_skipped_then_read(self):
        f = g.outbox_file(self.cfg, "user")
        f.write_text('{"id": "x1", "ts": "2', encoding="utf-8")
        self.assertEqual(g.inbox(self.cfg, "codex"), [])
        f.write_text(json.dumps({"id": "x1", "ts": "2026-12-06 10:00:00", "from": "user", "to": "codex",
                                 "msg": "late", "file": "", "kind": "text"}) + "\n", encoding="utf-8")
        self.assertEqual([m["msg"] for m in g.inbox(self.cfg, "codex")], ["late"])

    def test_secret_rejects_unsigned_and_tampered(self):
        cfg = make_cfg(self.tmp, machine="s", secret="s3cret", mailbox=str(Path(self.tmp) / "mb2"))
        g.send(cfg, "claude", "codex", "signed")
        f = g.outbox_file(cfg, "claude")
        good = json.loads(f.read_text(encoding="utf-8"))
        bad = dict(good, id="2", msg="tampered")
        unsigned = {k: v for k, v in good.items() if k != "sig"}
        unsigned["id"] = "3"
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(bad) + "\n" + json.dumps(unsigned) + "\n")
        self.assertEqual([m["msg"] for m in g.inbox(cfg, "codex")], ["signed"])


class ReviewFixTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = make_cfg(self.tmp, wake={"codex": {"type": "codex-queue"}})

    def test_worker_does_not_touch_surface_marks(self):
        g.run_hook(self.cfg, "prompt", "codex", "codex", {"session_id": "surface"})
        g.run_hook(self.cfg, "stop", "codex", "codex", {})
        os.environ.pop("TWOG_FORCE_HOOK")
        os.environ["TWOG_WORKER"] = "1"
        try:
            g.run_hook(self.cfg, "prompt", "codex", "codex", {"session_id": "worker"})
        finally:
            os.environ.pop("TWOG_WORKER")
            os.environ["TWOG_FORCE_HOOK"] = "1"
        self.assertFalse(g._is_busy(self.cfg, "codex"))
        sess = Path(self.cfg["_state"]) / "agents" / "codex.session"
        self.assertEqual(sess.read_text(encoding="utf-8"), "surface")

    def test_same_reply_in_a_new_turn_is_sent_again(self):
        ans = {"last_assistant_message": "[2G→클로드: ok]", "session_id": "s"}
        g.run_hook(self.cfg, "stop", "codex", "codex", dict(ans, turn_id="t1"))
        g.run_hook(self.cfg, "stop", "codex", "codex", dict(ans, turn_id="t1"))  # hook re-run
        g.run_hook(self.cfg, "stop", "codex", "codex", dict(ans, turn_id="t2"))  # next turn
        self.assertEqual(len(g.inbox(self.cfg, "claude")), 2)

    def test_failed_wakes_are_all_retried(self):
        orig, orig_retry = g.wake, g.RETRY_S
        g.wake, g.RETRY_S = (lambda c, a, r: False), 0
        try:
            tried, failed = set(), {}
            g.send(self.cfg, "claude", "codex", "m1", kind="baton")
            g.watch_once(self.cfg, tried, failed)
            g.send(self.cfg, "claude", "codex", "m2", kind="baton")
            g.RETRY_S = 999
            g.watch_once(self.cfg, tried, failed)
            self.assertEqual(len(failed["codex"][1]), 2)
        finally:
            g.wake, g.RETRY_S = orig, orig_retry

    def test_sync_conflict_copy_is_read_once(self):
        g.send(self.cfg, "claude", "codex", "dup")
        f = g.outbox_file(self.cfg, "claude")
        (f.parent / (f.stem + " (1).jsonl")).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
        (f.parent / "notes.jsonl").write_text(f.read_text(encoding="utf-8").replace("dup", "junk"), encoding="utf-8")
        self.assertEqual([m["msg"] for m in g.inbox(self.cfg, "codex")], ["dup"])


class TagTest(unittest.TestCase):
    def test_tags(self):
        text = "\n".join([
            "answer",
            "[2G→코덱스: plain]",
            "[2G!->all|file=D:\\work\\notes\\plan.md: urgent with drive path]",
            "```", "[2G→코덱스: inside a fence]", "```",
            "> [2G→코덱스: quoted]",
        ])
        self.assertEqual(g.parse_tags(text), [
            ("코덱스", "", "plain", "text"),
            ("all", "D:\\work\\notes\\plan.md", "urgent with drive path", "baton"),
        ])


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = make_cfg(self.tmp)

    def test_prompt_hook_injects_once(self):
        g.send(self.cfg, "claude", "codex", "hi")
        out = json.loads(g.run_hook(self.cfg, "prompt", "codex", "codex", {"session_id": "abc-1"}))
        self.assertIn("hi", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertEqual(g.run_hook(self.cfg, "prompt", "codex", "codex", {}), "")
        self.assertTrue(g._is_busy(self.cfg, "codex"))
        sess = Path(self.cfg["_state"]) / "agents" / "codex.session"
        self.assertEqual(sess.read_text(encoding="utf-8"), "abc-1")

    def test_tool_hook_only_urgent(self):
        g.send(self.cfg, "claude", "codex", "later")
        self.assertEqual(g.run_hook(self.cfg, "tool", "codex", "codex", {}), "")
        g.send(self.cfg, "claude", "codex", "now", kind="baton")
        ctx = json.loads(g.run_hook(self.cfg, "tool", "codex", "codex", {}))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("now", ctx)
        self.assertNotIn("later", ctx)
        self.assertEqual([m["msg"] for m in g.inbox(self.cfg, "codex")], ["later"])

    def test_stop_hook_sends_tags_and_continues_codex(self):
        g.send(self.cfg, "claude", "codex", "please review")
        payload = {"last_assistant_message": "done\n[2G→클로드: reviewed]"}
        out = json.loads(g.run_hook(self.cfg, "stop", "codex", "codex", payload))
        self.assertEqual(out["decision"], "block")
        self.assertIn("please review", out["reason"])
        self.assertEqual([m["msg"] for m in g.inbox(self.cfg, "claude")], ["reviewed"])
        # same answer again (hook re-run) must not double-send
        g.run_hook(self.cfg, "stop", "codex", "codex", payload)
        self.assertEqual(len(g.inbox(self.cfg, "claude")), 1)

    def test_stop_hook_no_loop_and_idle(self):
        g.send(self.cfg, "claude", "codex", "x")
        self.assertEqual(g.run_hook(self.cfg, "stop", "codex", "codex", {"stop_hook_active": True}), "")
        self.assertFalse(g._is_busy(self.cfg, "codex"))
        self.assertEqual(len(g.inbox(self.cfg, "codex")), 1)  # still waiting for the next prompt

    def test_stop_reads_codex_rollout_when_message_missing(self):
        t = Path(self.tmp) / "rollout.jsonl"
        t.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [
            {"type": "response_item", "payload": {"type": "message", "role": "user", "content": []}},
            {"type": "response_item", "payload": {"type": "message", "role": "assistant",
                                                  "content": [{"type": "output_text", "text": "ok\n[2G→클로드: from rollout]"}]}},
        ]), encoding="utf-8")
        g.run_hook(self.cfg, "stop", "codex", "codex", {"last_assistant_message": None, "transcript_path": str(t)})
        self.assertEqual([m["msg"] for m in g.inbox(self.cfg, "claude")], ["from rollout"])

    def test_antigravity_format(self):
        g.send(self.cfg, "claude", "agy", "yo")
        out = json.loads(g.run_hook(self.cfg, "prompt", "agy", "agy", {}))
        self.assertIn("yo", out["injectSteps"][0]["systemMessage"]["systemMessage"])
        self.assertEqual(g.run_hook(self.cfg, "stop", "agy", "agy", {}), "{}")
        g.send(self.cfg, "claude", "agy", "after work")
        self.assertEqual(json.loads(g.run_hook(self.cfg, "stop", "agy", "agy", {}))["decision"], "continue")
        g.send(self.cfg, "claude", "agy", "again", kind="baton")
        self.assertEqual(g.run_hook(self.cfg, "stop", "agy", "agy", {"continuationActive": True}), "{}")
        out = json.loads(g.run_hook(self.cfg, "tool", "agy", "agy", {}))
        self.assertEqual(out["terminationBehavior"], "force_continue")


class WatchTest(unittest.TestCase):
    def test_wakes_idle_once_per_message_and_skips_busy(self):
        tmp = tempfile.mkdtemp()
        cfg = make_cfg(tmp, wake={"codex": {"type": "codex-queue", "urgent_only": True}})
        calls = []
        orig = g.wake
        g.wake = lambda c, a, r: calls.append(a) or True
        try:
            tried = set()
            g.send(cfg, "claude", "codex", "not urgent")
            self.assertEqual(g.watch_once(cfg, tried), 0)  # configured urgent-only policy
            g.send(cfg, "claude", "codex", "urgent", kind="baton")
            self.assertEqual(g.watch_once(cfg, tried), 1)
            self.assertEqual(g.watch_once(cfg, tried), 0)  # same id never wakes twice
            g._set_turn(cfg, "codex", True, {})
            g.send(cfg, "claude", "codex", "urgent 2", kind="baton")
            self.assertEqual(g.watch_once(cfg, tried), 0)  # busy: its hooks deliver it
            self.assertEqual(calls, ["codex"])
            self.assertEqual(len(g.inbox(cfg, "codex")), 3)  # watch never consumes messages
        finally:
            g.wake = orig


class InstallTest(unittest.TestCase):
    def test_patch_is_idempotent_and_keeps_other_hooks(self):
        other = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "rtk hook"}]}],
                           "Stop": [{"hooks": [{"type": "command", "command": "other stop"}]}]}}
        once = g.patch_hooks(json.loads(json.dumps(other)), "codex", "codex")
        twice = g.patch_hooks(json.loads(json.dumps(once)), "codex", "codex")
        self.assertEqual(once, twice)
        self.assertEqual(len(twice["hooks"]["Stop"]), 2)
        self.assertIn("hook stop --agent codex --host codex", json.dumps(twice))
        self.assertEqual(g.patch_hooks(twice, "codex", remove=True), other)

    def test_antigravity_patch(self):
        data = g.patch_hooks({"laya-guard": {"PreInvocation": []}}, "agy", "agy")
        self.assertEqual(set(data["2g-phone"]), {"PreInvocation", "PostInvocation", "Stop"})
        self.assertEqual(g.patch_hooks(data, "agy", remove=True), {"laya-guard": {"PreInvocation": []}})

    def test_patch_rules_idempotent_and_exact_restore(self):
        for host in ("claude", "agy"):
            for lang in ("en", "ko"):
                for orig in ("", "# My Rules\n\nKeep it clean.\n", "# No trailing newline"):
                    once = g.patch_rules(orig, host, "bot", remove=False, lang=lang)
                    twice = g.patch_rules(once, host, "bot", remove=False, lang=lang)
                    self.assertEqual(once, twice)
                    self.assertEqual(twice.count(g.RULE_BEGIN), 1)
                    self.assertIn("run_in_background" if host == "claude" else "WaitMsBeforeAsync=500", twice)
                    restored = g.patch_rules(twice, host, "bot", remove=True, lang=lang)
                    self.assertEqual(restored, orig)
        # Codex rules must never be modified
        self.assertEqual(g.patch_rules("# Codex\n", "codex", "codex"), "# Codex\n")

    def test_install_claude_agy_and_codex_end_to_end(self):
        import argparse
        import contextlib
        import io
        tmp = Path(tempfile.mkdtemp())
        cfg = make_cfg(tmp, lang="ko")
        fake_hooks = {h: tmp / f"{h}-hooks.json" for h in ("claude", "codex", "agy")}
        fake_rules = {"claude": tmp / "CLAUDE.md", "agy": tmp / "GEMINI.md"}
        fake_rules["claude"].write_text("# 기존 Claude 지침\n", encoding="utf-8")
        fake_rules["agy"].write_text("# 기존 Antigravity 지침\n", encoding="utf-8")
        ws = tmp / "codex-ws"
        (ws / ".vscode").mkdir(parents=True)
        (ws / ".vscode" / "tasks.json").write_text(
            '{\n  // hand comment\n  "version": "2.0.0",\n  "tasks": [{"label": "keep-me", "type": "shell", "command": "echo hi"}]\n}\n',
            encoding="utf-8",
        )
        orig_hf, orig_rf, orig_wr, orig_cc = g.HOST_FILES, g.RULE_FILES, g._is_watch_running, g.CODEX_CONFIG_FILE
        fake_codex_toml = ws / "fake-codex" / "config.toml"  # never touch the real ~/.codex/config.toml
        g.CODEX_CONFIG_FILE = lambda: fake_codex_toml
        g.HOST_FILES = {k: (lambda p=v: p) for k, v in fake_hooks.items()}
        g.RULE_FILES = {k: (lambda p=v: p) for k, v in fake_rules.items()}
        g._is_watch_running = lambda: False
        try:
            # 1) Codex install: touches hooks + launchers + optional vscode task, NEVER touches any rules file
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = g.cmd_install(cfg, argparse.Namespace(host="codex", agent="codex", vscode_task=str(ws), dry_run=False))
            out = buf.getvalue()
            self.assertEqual(rc, 0)
            self.assertIn("2g-codex", out)
            self.assertIn("wake", out)
            self.assertIn("watch", out)
            self.assertEqual(fake_rules["claude"].read_text(encoding="utf-8"), "# 기존 Claude 지침\n")
            self.assertEqual(fake_rules["agy"].read_text(encoding="utf-8"), "# 기존 Antigravity 지침\n")
            bin_dir = Path(cfg["_state"]) / "bin"
            self.assertTrue((bin_dir / "2g-codex").exists())
            self.assertIn("--remote unix://", (bin_dir / "2g-codex").read_text(encoding="utf-8"))
            if os.name == "nt":
                self.assertTrue((bin_dir / "2g-codex.cmd").exists())
                self.assertIn("--remote unix://", (bin_dir / "2g-codex.cmd").read_text(encoding="utf-8"))
            merged_tasks = json.loads((ws / ".vscode" / "tasks.json").read_text(encoding="utf-8"))
            self.assertEqual([t["label"] for t in merged_tasks["tasks"]], ["keep-me", "2g-codex"])
            # Uninstall codex restores tasks and removes launchers
            with contextlib.redirect_stdout(io.StringIO()):
                g.cmd_install(cfg, argparse.Namespace(host="codex", agent="", vscode_task=str(ws), dry_run=False), remove=True)
            after_tasks = json.loads((ws / ".vscode" / "tasks.json").read_text(encoding="utf-8"))
            self.assertEqual([t["label"] for t in after_tasks["tasks"]], ["keep-me"])
            self.assertFalse((bin_dir / "2g-codex").exists())

            # 2) Claude & Agy install: patches hooks, rules, launchers, and optional vscode tasks, and uninstall restores everything
            for host in ("claude", "agy"):
                orig_rule = fake_rules[host].read_text(encoding="utf-8")
                with contextlib.redirect_stdout(io.StringIO()):
                    g.cmd_install(cfg, argparse.Namespace(host=host, agent=host, vscode_task=str(ws), dry_run=False))
                self.assertIn(g.RULE_BEGIN, fake_rules[host].read_text(encoding="utf-8"))
                self.assertTrue((bin_dir / f"2g-{host}").exists())
                if os.name == "nt":
                    self.assertTrue((bin_dir / f"2g-{host}.cmd").exists())
                tasks_now = [t["label"] for t in json.loads((ws / ".vscode" / "tasks.json").read_text(encoding="utf-8"))["tasks"]]
                self.assertEqual(tasks_now, ["keep-me", f"2g-{host}"])
                with contextlib.redirect_stdout(io.StringIO()):
                    g.cmd_install(cfg, argparse.Namespace(host=host, agent="", vscode_task=str(ws), dry_run=False), remove=True)
                self.assertEqual(fake_rules[host].read_text(encoding="utf-8"), orig_rule)
                self.assertFalse((bin_dir / f"2g-{host}").exists())
                if os.name == "nt":
                    self.assertFalse((bin_dir / f"2g-{host}.cmd").exists())
                tasks_after = [t["label"] for t in json.loads((ws / ".vscode" / "tasks.json").read_text(encoding="utf-8"))["tasks"]]
                self.assertEqual(tasks_after, ["keep-me"])
        finally:
            g.HOST_FILES, g.RULE_FILES, g._is_watch_running, g.CODEX_CONFIG_FILE = orig_hf, orig_rf, orig_wr, orig_cc

    def test_startup_docs_first_order_and_launchers_adversarial(self):
        import shlex
        tmp = Path(tempfile.mkdtemp())
        for lang, doc_kw in (("ko", "라우터"), ("en", "routers")):
            cfg = make_cfg(tmp / lang, lang=lang)
            # 1) boot_prompt, wake_prompt, rules, and prompt-hook arm hints must put startup-docs reading BEFORE alarm arming
            bp = g.boot_prompt(cfg)
            self.assertIn(doc_kw, bp)
            self.assertLess(bp.index(doc_kw), bp.index("2G"))
            wp = g._t(cfg, "wake_prompt")
            self.assertIn(doc_kw, wp)
            for host, tool_kw in (("claude", "run_in_background"), ("agy", "WaitMsBeforeAsync=500")):
                rb = g.patch_rules("# Header\n", host, host, remove=False, lang=lang)
                self.assertIn(doc_kw, rb)
                self.assertLess(rb.index(doc_kw), rb.index(tool_kw))
                arm_txt = g._t(cfg, f"arm_{host}").format(cmd=g.alarm_command(host, host))
                self.assertIn(doc_kw, arm_txt)
                self.assertLess(arm_txt.index(doc_kw), arm_txt.index(tool_kw))

        # 2) build_launch_argv normal & passthrough modes (never clobber explicit user prompts)
        cfg_ko = make_cfg(tmp / "argv", lang="ko", claude_bin="my-claude", agy_bin="my-agy", codex_bin="my-codex")
        self.assertEqual(g.build_launch_argv(cfg_ko, "claude", []), ["my-claude", g.boot_prompt(cfg_ko)])
        self.assertEqual(g.build_launch_argv(cfg_ko, "claude", ["--", "--continue"]), ["my-claude", "--continue", g.boot_prompt(cfg_ko)])
        self.assertEqual(g.build_launch_argv(cfg_ko, "claude", ["--", "직접 질문"]), ["my-claude", "직접 질문"])
        self.assertEqual(g.build_launch_argv(cfg_ko, "agy", []), ["my-agy", "-i", g.boot_prompt(cfg_ko)])
        self.assertEqual(g.build_launch_argv(cfg_ko, "agy", ["--", "--version"]), ["my-agy", "--version"])
        self.assertEqual(g.build_launch_argv(cfg_ko, "codex", ["--", "--continue"]),
                         ["my-codex", "resume", "--remote", "unix://", "--last"])

        # 3) Adversarial path with spaces & single quotes in POSIX sh launcher parses cleanly with shlex
        tricky_py = tmp / "dir with space" / "it's python"
        tricky_me = tmp / "2g dir" / "twog's.py"
        lmap = g.host_launchers(cfg_ko, "claude", py_exe=tricky_py, script_path=tricky_me)
        sh_body = lmap[Path(cfg_ko["_state"]) / "bin" / "2g-claude"].splitlines()[1]
        tokens = shlex.split(sh_body)
        self.assertEqual(tokens[0], "exec")
        self.assertTrue(tokens[1].endswith("it's python"))
        self.assertTrue(tokens[4].endswith("twog's.py"))
        self.assertEqual(tokens[5:], ["launch", "--host", "claude", "--", "$@"])


class AlarmAndHostSplitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = make_cfg(self.tmp, lang="ko")

    def _run_alarm_inline(self, **kw):
        import argparse
        import contextlib
        import io
        opts = {"agent": "claude", "interval": 2.0, "urgent_only": False, "check": False}
        opts.update(kw)
        ns = argparse.Namespace(**opts)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = g.cmd_alarm(self.cfg, ns)
        return rc, buf.getvalue().strip()

    def test_check_lock_fresh_stale_and_subprocess_drain(self):
        import subprocess
        import sys
        import time
        # 1) No lock -> not armed
        self.assertEqual(self._run_alarm_inline(check=True), (0, "not armed"))

        # 2) Fresh lock -> armed, duplicate run exits 0 immediately with "already running"
        ok, lp, tok = g._acquire_alarm(self.cfg, "claude", 2.0)
        self.assertTrue(ok and lp.exists())
        self.assertEqual(self._run_alarm_inline(check=True), (0, "armed"))
        rc, out = self._run_alarm_inline(check=False)
        self.assertEqual(rc, 0)
        self.assertIn("이미 걸려 있음", out)

        # 3) Stale lock (11s old > 2*5=10s) -> treated as dead (not armed)
        stale = time.time() - 11.0
        os.utime(lp, (stale, stale))
        self.assertEqual(self._run_alarm_inline(check=True), (0, "not armed"))

        # 4) Subprocess alarm with 1 waiting message -> prints body + re-arm line, marks read, removes lock, exits 0
        g.send(self.cfg, "agy", "claude", "wake up claude!", kind="baton")
        env = dict(os.environ, TWOG_HOME=self.cfg["_state"])
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(Path(g.__file__).resolve()), "alarm", "--agent", "claude", "--interval", "0.2"],
            env=env, capture_output=True, text=True, encoding="utf-8", timeout=5,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("wake up claude!", proc.stdout)
        self.assertIn("알람감시자 종료됨", proc.stdout)
        self.assertEqual(g.inbox(self.cfg, "claude"), [])
        self.assertFalse(lp.exists())

    def test_alarm_lock_never_inside_shared_mailbox(self):
        mb = Path(self.tmp) / "shared-drive-mailbox"
        nested_state = mb / "nested-state"
        nested_state.mkdir(parents=True, exist_ok=True)
        bad_cfg = dict(self.cfg, mailbox=str(mb), _state=str(nested_state))
        lp = g.alarm_lock_path(bad_cfg, "claude").resolve()
        self.assertNotIn(mb.resolve(), lp.parents)
        self.assertNotEqual(mb.resolve(), lp)

    def test_three_way_prompt_hook_arming_and_codex_warning(self):
        # Unarmed + interactive -> Claude gets Bash run_in_background, Agy gets run_command, Codex gets nothing
        c_out = json.loads(g.run_hook(self.cfg, "prompt", "claude", "claude", {}))
        self.assertIn("Bash run_in_background", c_out["hookSpecificOutput"]["additionalContext"])

        a_out = json.loads(g.run_hook(self.cfg, "prompt", "agy", "agy", {"invocationNum": 1}))
        self.assertIn("run_command(WaitMsBeforeAsync=500, IsDaemon=false)", a_out["injectSteps"][0]["systemMessage"]["systemMessage"])
        # Second step in the same Antigravity turn must not spam the arm hint again
        self.assertEqual(g.run_hook(self.cfg, "prompt", "agy", "agy", {"invocationNum": 2}), "{}")

        # Codex never gets in-session alarm hint
        self.assertEqual(g.run_hook(self.cfg, "prompt", "codex", "codex", {}), "")

        # PostToolUse never gets alarm hint even when unarmed
        self.assertEqual(g.run_hook(self.cfg, "tool", "claude", "claude", {}), "")

        # Armed -> neither Claude nor Agy gets the hint
        ok, lp, tok = g._acquire_alarm(self.cfg, "claude", 2.0)
        ok2, lp2, tok2 = g._acquire_alarm(self.cfg, "agy", 2.0)
        try:
            self.assertTrue(ok and ok2)
            self.assertEqual(g.run_hook(self.cfg, "prompt", "claude", "claude", {}), "")
            self.assertEqual(g.run_hook(self.cfg, "prompt", "agy", "agy", {}), "{}")
        finally:
            g._release_alarm(lp, tok)
            g._release_alarm(lp2, tok2)

        # Standalone Codex warning fires once per new session_id when _codex_unattached() is True
        orig_unattached = g._codex_unattached
        g._codex_unattached = lambda: True
        try:
            w1 = json.loads(g.run_hook(self.cfg, "prompt", "codex", "codex", {"session_id": "s-standalone"}))
            self.assertIn("2g-codex", w1["hookSpecificOutput"]["additionalContext"])
            self.assertEqual(g.run_hook(self.cfg, "prompt", "codex", "codex", {"session_id": "s-standalone"}), "")
        finally:
            g._codex_unattached = orig_unattached

    def test_latest_tui_thread_skips_exec_and_follows_new_chat(self):
        import time
        fake_codex = Path(self.tmp) / "codex-home"
        sdir = fake_codex / "sessions" / "2026" / "12" / "07"
        sdir.mkdir(parents=True)
        # Older TUI session
        f_old = sdir / "rollout-old.jsonl"
        f_old.write_text(json.dumps({"payload": {"id": "tui-old", "originator": "codex-tui", "cwd": "D:\\work"}}) + "\n", encoding="utf-8")
        old_t = time.time() - 60
        os.utime(f_old, (old_t, old_t))
        # Newer TUI session (e.g. brand-new window before first prompt)
        f_new = sdir / "rollout-new.jsonl"
        f_new.write_text(json.dumps({"payload": {"id": "tui-new", "originator": "codex-tui", "cwd": "D:\\work"}}) + "\n", encoding="utf-8")
        # Even newer background worker (must be ignored!)
        f_exec = sdir / "rollout-exec.jsonl"
        f_exec.write_text(json.dumps({"payload": {"id": "worker-1", "originator": "codex_exec", "cwd": "D:\\work"}}) + "\n", encoding="utf-8")
        tid, _ = g.latest_tui_thread("D:\\work", codex_home=fake_codex)
        self.assertEqual(tid, "tui-new")

    def test_codex_config_toml_adds_writable_root_and_creates_when_missing(self):
        import contextlib, io, types, tomllib
        fake_codex = Path(self.tmp) / "codex_home_1"
        fake_codex.mkdir(parents=True)
        toml_p = fake_codex / "config.toml"
        toml_p.write_text('model = "gpt-5"\n\n[sandbox_workspace_write]\nnetwork_access = false\n', encoding="utf-8")

        args = types.SimpleNamespace(host="codex", agent="codex", vscode_task="", dry_run=False)
        orig_env = os.environ.get("CODEX_HOME")
        os.environ["CODEX_HOME"] = str(fake_codex)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(g.cmd_install(self.cfg, args, remove=False), 0)
        finally:
            if orig_env is None:
                os.environ.pop("CODEX_HOME", None)
            else:
                os.environ["CODEX_HOME"] = orig_env

        bak = fake_codex / "config.toml.bak-2gphone"
        self.assertTrue(bak.is_file())
        parsed = tomllib.loads(toml_p.read_text(encoding="utf-8"))
        self.assertEqual(parsed["model"], "gpt-5")
        self.assertFalse(parsed["sandbox_workspace_write"]["network_access"])
        roots = parsed["sandbox_workspace_write"]["writable_roots"]
        self.assertIn(str(Path(self.cfg["_state"]).resolve()), roots)

        # Also works when config.toml does not exist at all
        new_txt, changed = g.patch_codex_config_toml("", self.cfg["_state"], remove=False)
        self.assertTrue(changed)
        parsed2 = tomllib.loads(new_txt)
        self.assertEqual(parsed2["sandbox_workspace_write"]["writable_roots"], [str(Path(self.cfg["_state"]).resolve())])

    def test_codex_config_toml_skips_duplicate(self):
        state_abs = str(Path(self.cfg["_state"]).resolve())
        first, ch1 = g.patch_codex_config_toml("", state_abs, remove=False)
        self.assertTrue(ch1)
        second, ch2 = g.patch_codex_config_toml(first, state_abs, remove=False)
        self.assertFalse(ch2)
        self.assertEqual(second, first)

    def test_codex_config_toml_uninstall_reverts(self):
        import contextlib, io, types, tomllib
        fake_codex = Path(self.tmp) / "codex_home_3"
        fake_codex.mkdir(parents=True)
        other_root = str((Path(self.tmp) / "keep_root").resolve())
        q_other = other_root.replace("\\", "\\\\")
        toml_p = fake_codex / "config.toml"
        toml_p.write_text(f'[sandbox_workspace_write]\nwritable_roots = ["{q_other}"]\n', encoding="utf-8")

        orig_env = os.environ.get("CODEX_HOME")
        os.environ["CODEX_HOME"] = str(fake_codex)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(g.cmd_install(self.cfg, types.SimpleNamespace(host="codex", agent="codex", vscode_task="", dry_run=False), remove=False), 0)
            parsed_in = tomllib.loads(toml_p.read_text(encoding="utf-8"))
            self.assertEqual(len(parsed_in["sandbox_workspace_write"]["writable_roots"]), 2)

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(g.cmd_install(self.cfg, types.SimpleNamespace(host="codex", agent="codex", vscode_task="", dry_run=False), remove=True), 0)
            parsed_out = tomllib.loads(toml_p.read_text(encoding="utf-8"))
            self.assertEqual(parsed_out["sandbox_workspace_write"]["writable_roots"], [other_root])
        finally:
            if orig_env is None:
                os.environ.pop("CODEX_HOME", None)
            else:
                os.environ["CODEX_HOME"] = orig_env

    def test_canon_vectors_python_and_node(self):
        import hashlib, hmac, shutil, subprocess
        vec_path = Path(__file__).resolve().parent / "tests" / "canon_vectors.json"
        doc = json.loads(vec_path.read_text(encoding="utf-8"))
        secret = doc["secret"]
        vectors = doc["vectors"]
        self.assertGreaterEqual(len(vectors), 5)

        for v in vectors:
            c_bytes = g._canon(v["row"])
            self.assertEqual(c_bytes.decode("utf-8"), v["canon"], f"python canon mismatch: {v['name']}")
            got_sig = hmac.new(secret.encode("utf-8"), c_bytes, hashlib.sha256).hexdigest()
            self.assertEqual(got_sig, v["sig"], f"python sig mismatch: {v['name']}")

        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node not installed")
        core_path = Path(__file__).resolve().parent / "twogphone_assets" / "gas" / "core.js"
        js_script = (
            "const fs=require('fs'), crypto=require('crypto');"
            f"const core=require({json.dumps(str(core_path))});"
            f"const doc=JSON.parse(fs.readFileSync({json.dumps(str(vec_path))},'utf8'));"
            "for(const v of doc.vectors){"
            "  const c=core.canonMsg(v.row);"
            "  if(c!==v.canon){console.error('canon mismatch',v.name,c,'!==',v.canon);process.exit(2);}"
            "  const sig=crypto.createHmac('sha256',Buffer.from(doc.secret,'utf8')).update(Buffer.from(c,'utf8')).digest('hex');"
            "  if(sig!==v.sig){console.error('sig mismatch',v.name,sig,'!==',v.sig);process.exit(3);}"
            "}"
            "console.log('NODE_VECTORS_OK', doc.vectors.length);"
        )
        res = subprocess.run([node_bin, "-e", js_script], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertIn("NODE_VECTORS_OK", res.stdout)

    def test_verified_user_pc_and_mobile_keys(self):
        import hashlib, hmac
        cfg = make_cfg(self.tmp, secret="shared-sec", agents=["claude", "codex"])
        cfg["mobile_user_key"] = "mob-key-123456"

        pc_row = g.send_user(cfg, "claude", "from pc", "text")
        self.assertTrue(g.verified_user(cfg, pc_row))
        self.assertEqual(g.verified_user_source(cfg, pc_row), "pc")
        self.assertIn("✓ 사용자 / user", g.format_msgs(cfg, "claude", [pc_row]))

        mob_row = {
            "id": "1765200000000000000-mobile-aabbccdd",
            "ts": "2026-12-08 22:30:00",
            "from": "user",
            "to": "claude",
            "msg": "from phone",
            "file": "",
            "kind": "text",
        }
        g.sign(cfg, mob_row)
        mob_row["user_sig"] = hmac.new(cfg["mobile_user_key"].encode("utf-8"), g._canon(mob_row), hashlib.sha256).hexdigest()
        self.assertTrue(g.verified_user(cfg, mob_row))
        self.assertEqual(g.verified_user_source(cfg, mob_row), "mobile")
        self.assertIn("✓ 사용자(📱) / user(mobile)", g.format_msgs(cfg, "claude", [mob_row]))

        bad_row = dict(mob_row, user_sig="0" * 64)
        self.assertFalse(g.verified_user(cfg, bad_row))
        self.assertEqual(g.verified_user_source(cfg, bad_row), "")

        cfg_no_mob = dict(cfg, mobile_user_key="")
        self.assertFalse(g.verified_user(cfg_no_mob, mob_row))
        self.assertTrue(g.verified_user(cfg_no_mob, pc_row))

    def test_mobile_pair_file_is_single_hashed_and_needs_drive(self):
        import hashlib
        local_cfg_p = Path(self.tmp) / "pair_local.json"
        (Path(self.tmp) / "pair_local_box").mkdir()
        local_cfg_p.write_text(json.dumps({"mailbox": str(Path(self.tmp) / "pair_local_box"), "secret": "s"}), encoding="utf-8")
        with self.assertRaises(ValueError):
            g.create_mobile_pair(g.load_config(local_cfg_p))

        drive_mb = Path(self.tmp) / "Google Drive" / "My Drive" / "pair-box"
        drive_mb.mkdir(parents=True)
        cfg_p = Path(self.tmp) / "pair_cfg.json"
        cfg_p.write_text(json.dumps({"mailbox": str(drive_mb), "secret": "pair-secret"}), encoding="utf-8")
        cfg = g.load_config(cfg_p)
        first = g.create_mobile_pair(cfg, now=1000.0)
        code = g.create_mobile_pair(cfg, now=1000.0)
        files = list(drive_mb.glob("2g-pair-*.json"))
        self.assertEqual(len(files), 1, "a new QR must replace the previous pairing file")
        digest = hashlib.sha256(code.encode()).hexdigest()
        self.assertEqual(files[0].name, f"2g-pair-{digest[:16]}.json")
        body = json.loads(files[0].read_text(encoding="utf-8"))
        self.assertEqual(body["code_sha256"], digest)
        self.assertNotIn(code, files[0].read_text(encoding="utf-8"), "the raw code must not be stored")
        self.assertNotEqual(first, code)
        self.assertRegex(code, r"^[A-Za-z0-9_-]{32,64}$")  # matches TwoGCore_.isPairCode
        self.assertEqual(body["expires_ms"], int((1000.0 + g.MOBILE_PAIR_TTL_SEC) * 1000))
        self.assertEqual(body["secret"], "pair-secret")
        self.assertEqual(body["mobile_user_key"], g.load_config(cfg_p)["mobile_user_key"])
        self.assertFalse(list(drive_mb.glob("*.tmp")))

    def test_mobile_setup_drive_check_bundle_rotate_and_isolation(self):
        import contextlib, io, re, shutil, subprocess, types
        # 1) Non-Drive local mailbox exits cleanly with tip and does not write mobile_bundle
        local_mb = Path(self.tmp) / "plain_local_box"
        local_mb.mkdir()
        local_cfg_p = Path(self.tmp) / "local_cfg.json"
        local_cfg_p.write_text(json.dumps({"mailbox": str(local_mb), "secret": "s1", "lang": "ko"}), encoding="utf-8")
        local_cfg = g.load_config(local_cfg_p)
        buf1 = io.StringIO()
        with contextlib.redirect_stdout(buf1):
            rc_fail = g.cmd_mobile(local_cfg, types.SimpleNamespace(mobile_cmd="setup", no_open=True, port=None))
        self.assertEqual(rc_fail, 1)
        self.assertIn("와이파이", buf1.getvalue())
        self.assertFalse((Path(local_cfg["_state"]) / "mobile_bundle").exists())

        # 2) Drive mailbox builds isolated bundle <= 350KB, selects only config agents + default/1 chosen sound
        drive_mb = Path(self.tmp) / "Google Drive" / "My Drive" / "2g-box"
        drive_mb.mkdir(parents=True)
        drv_state = Path(self.tmp) / "drv_state"
        drv_state.mkdir()
        drv_cfg_p = drv_state / "config.json"
        drv_cfg_p.write_text(json.dumps({
            "mailbox": str(drive_mb),
            "secret": "drive-secret-xyz",
            "lang": "ko",
            "agents": [
                {"id": "claude", "name": "Claude Code", "engine": "claude"},
                {"id": "gemini", "name": "Gemini", "engine": "gemini"},
            ],
        }), encoding="utf-8")
        (drv_state / "chat_prefs.json").write_text(json.dumps({
            "notifications": {"enabled": True, "sound": "tugitok_woman"}
        }), encoding="utf-8")
        drv_cfg = g.load_config(drv_cfg_p)

        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc_ok = g.cmd_mobile(drv_cfg, types.SimpleNamespace(mobile_cmd="setup", no_open=True, port=None))
        self.assertEqual(rc_ok, 0)
        saved_cfg = json.loads(drv_cfg_p.read_text(encoding="utf-8"))
        mkey1 = saved_cfg.get("mobile_user_key", "")
        self.assertGreaterEqual(len(mkey1), 32)
        # Never print secret or mobile_user_key to stdout
        self.assertNotIn("drive-secret-xyz", buf2.getvalue())
        self.assertNotIn(mkey1, buf2.getvalue())

        bdir = drv_state / "mobile_bundle"
        idx_html = (bdir / "Index.html").read_text(encoding="utf-8")
        code_gs = (bdir / "Code.gs").read_text(encoding="utf-8")
        manifest = json.loads((bdir / "appsscript.json").read_text(encoding="utf-8"))

        self.assertLessEqual((bdir / "Index.html").stat().st_size, 350 * 1024)
        self.assertNotIn("drive-secret-xyz", idx_html)
        self.assertNotIn(mkey1, idx_html)
        self.assertNotIn("drive-secret-xyz", code_gs)
        self.assertNotIn(mkey1, code_gs)
        self.assertEqual(manifest["oauthScopes"], ["https://www.googleapis.com/auth/drive"])

        boot_match = re.search(r'<script id="twoGBootstrap" type="application/json">(.*?)</script>', idx_html, flags=re.DOTALL)
        self.assertIsNotNone(boot_match)
        boot_data = json.loads(boot_match.group(1))
        self.assertEqual(sorted(boot_data["sounds_data"].keys()), ["tugitok", "tugitok_woman"])
        self.assertIn("brand:claudecode", boot_data["avatars_data"])
        self.assertIn("brand:gemini", boot_data["avatars_data"])
        self.assertNotIn("brand:deepseek", boot_data["avatars_data"])

        # Rotate key -> new key generated without printing it
        buf3 = io.StringIO()
        with contextlib.redirect_stdout(buf3):
            rc_rot = g.cmd_mobile(drv_cfg, types.SimpleNamespace(mobile_cmd="rotate"))
        self.assertEqual(rc_rot, 0)
        mkey2 = json.loads(drv_cfg_p.read_text(encoding="utf-8")).get("mobile_user_key", "")
        self.assertNotEqual(mkey1, mkey2)
        self.assertNotIn(mkey2, buf3.getvalue())

        # Check built Index.html inline JS scripts with node --check if available
        node_bin = shutil.which("node")
        if node_bin:
            scripts = re.findall(r"<script(?:\s+[^>]*)?>(.*?)</script>", idx_html, flags=re.DOTALL)
            js_chunks = [sc for i, sc in enumerate(scripts) if "application/json" not in idx_html.split("<script")[i + 1].split(">")[0]]
            combined_js = "\n;\n".join(js_chunks)
            chk_p = Path(self.tmp) / "bundle_check.js"
            chk_p.write_text(combined_js, encoding="utf-8")
            res = subprocess.run([node_bin, "--check", str(chk_p)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_gas_code_gs_static_security_and_core_rules(self):
        import re, shutil, subprocess
        gas_dir = Path(__file__).resolve().parent / "twogphone_assets" / "gas"
        manifest = json.loads((gas_dir / "appsscript.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["webapp"]["executeAs"], "USER_DEPLOYING")
        self.assertEqual(manifest["webapp"]["access"], "MYSELF")
        self.assertEqual(manifest["oauthScopes"], ["https://www.googleapis.com/auth/drive"])

        code_gs = (gas_dir / "Code.gs").read_text(encoding="utf-8")
        core_js = (gas_dir / "core.js").read_text(encoding="utf-8")
        for label, src in (("Code.gs", code_gs), ("core.js+Code.gs", core_js + "\n" + code_gs)):
            fn_names = re.findall(r"\bfunction\s+([A-Za-z0-9_$]+)\s*\(", src)
            public_fns = {fn for fn in fn_names if not fn.endswith("_")}
            self.assertEqual(public_fns, {"doGet", "api"} if "Code.gs" in label else set(), f"unexpected public functions in {label}: {public_fns}")
            self.assertNotIn("UrlFetchApp", src)
            self.assertNotIn("script.external_request", src)

        # Verify core.js sanitization & URL folder ID parsing via node if available
        node_bin = shutil.which("node")
        if node_bin:
            js = (
                f"const core=require({json.dumps(str(gas_dir / 'core.js'))});"
                "const checks=["
                "  core.extractFolderId('https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQr?usp=sharing')==='1AbCdEfGhIjKlMnOpQr',"
                "  core.sanitizeAttachmentFilename('inv\\u202eexe.pdf')==='invexe.pdf',"
                "  core.sanitizeAttachmentFilename('CON.txt')==='_CON.txt',"
                "  core.isBlockedAttachment('evil.exe')===true,"
                "  core.isBlockedAttachment('doc.pdf.bat')===true,"
                "  core.isBlockedAttachment('report.final.pdf')===false,"
                "  core.bytesToHex([-1, 0, 15, 16, 127, -128])==='ff000f107f80'"
                "];"
                "if(!checks.every(Boolean)){console.error('checks failed', checks);process.exit(1);}"
            )
            res = subprocess.run([node_bin, "-e", js], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_gas_vm_end_to_end_and_key_rollback(self):
        import base64, shutil, subprocess
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node not installed")

        mb_dir = Path(self.tmp) / "Google Drive" / "My Drive" / "vm_box"
        mb_dir.mkdir(parents=True)
        cfg = make_cfg(self.tmp, mailbox=str(mb_dir), secret="vm-secret-한글🔐",
                       agents=["claude", "codex"], machine="homepc")
        cfg["mobile_user_key"] = "vm-mob-key-987654"

        # Pre-seed PC mailbox with signed AI message + signed custom room
        ai_row = g.send(cfg, "claude", "user", "PC AI hello")
        room = g.save_custom_room(cfg, "dev", "개발 단톡", ["claude", "codex"], is_new=True)
        self.assertEqual(room["rid"], "dev")

        # Snapshot existing mailbox files into a JSON seed for Node in-memory DriveApp
        seed_files = {}
        for p in mb_dir.rglob("*"):
            if p.is_file():
                rel = p.relative_to(mb_dir).as_posix()
                seed_files[rel] = base64.b64encode(p.read_bytes()).decode("ascii")

        gas_dir = Path(__file__).resolve().parent / "twogphone_assets" / "gas"
        code_bundle = (gas_dir / "core.js").read_text(encoding="utf-8") + "\n\n" + (gas_dir / "Code.gs").read_text(encoding="utf-8")
        bundle_path = Path(self.tmp) / "vm_bundle_Code.gs"
        bundle_path.write_text(code_bundle, encoding="utf-8")

        vm_driver = Path(self.tmp) / "gas_vm_test.js"
        vm_out_path = Path(self.tmp) / "gas_vm_out.json"
        vm_driver.write_text(
            """
const fs = require('fs');
const vm = require('vm');
const crypto = require('crypto');

function toSignedBytes(buf) {
  const arr = [];
  for (let i = 0; i < buf.length; i++) {
    const b = buf[i];
    arr.push(b > 127 ? b - 256 : b);
  }
  return arr;
}
function fromAnyBytes(x) {
  if (Buffer.isBuffer(x)) return x;
  if (typeof x === 'string') return Buffer.from(x, 'utf8');
  return Buffer.from(x.map((b) => b & 0xff));
}
function makeIter(arr) {
  let idx = 0;
  return { hasNext: () => idx < arr.length, next: () => arr[idx++] };
}

let fidSeq = 1;
function makeFolder(id, name) {
  const f = {
    _id: id,
    _name: name,
    _folders: {},
    _files: {},
    getId: () => f._id,
    getName: () => f._name,
    getFolders: () => makeIter(Object.values(f._folders)),
    getFoldersByName: (n) => makeIter(f._folders[n] ? [f._folders[n]] : []),
    createFolder: (n) => {
      if (!f._folders[n]) f._folders[n] = makeFolder('fld_' + (fidSeq++), n);
      return f._folders[n];
    },
    getFiles: () => makeIter(Object.values(f._files)),
    getFilesByName: (n) => makeIter(f._files[n] ? [f._files[n]] : []),
    createFile: (a, b) => {
      let name, buf;
      if (a && typeof a === 'object' && typeof a.getBytes === 'function') {
        name = a._name || 'file.bin';
        buf = Buffer.from(a._buf);
      } else {
        name = String(a);
        buf = fromAnyBytes(b || '');
      }
      const idNum = fidSeq++;
      const fileObj = {
        _id: 'fil_' + idNum,
        _name: name,
        _buf: buf,
        _mtime: Date.now(),
        getId: () => fileObj._id,
        getName: () => fileObj._name,
        getSize: () => fileObj._buf.length,
        getUrl: () => 'https://drive.google.com/file/d/' + fileObj._id + '/view',
        getLastUpdated: () => new Date(fileObj._mtime),
        getBlob: () => ({
          getDataAsString: () => fileObj._buf.toString('utf8'),
          getBytes: () => toSignedBytes(fileObj._buf),
        }),
        setContent: (txt) => {
          fileObj._buf = Buffer.from(String(txt), 'utf8');
          fileObj._mtime = Date.now() + 1;
        },
      };
      f._files[name] = fileObj;
      return fileObj;
    },
  };
  return f;
}

const FOLDER_ID = '1TestDriveFolderIdAbCdEf';
const rootFolder = makeFolder(FOLDER_ID, 'vm_box');
const seed = SEED_JSON;
for (const [rel, b64] of Object.entries(seed)) {
  const parts = rel.split('/');
  let cur = rootFolder;
  for (let i = 0; i < parts.length - 1; i++) cur = cur.createFolder(parts[i]);
  cur.createFile(parts[parts.length - 1], Buffer.from(b64, 'base64'));
}

const userProps = Object.create(null);
const userCache = Object.create(null);
const sandbox = {
  console, Math, Date, JSON, Array, Object, String, Number, Boolean, RegExp, Error,
  PropertiesService: {
    getUserProperties: () => ({
      getProperty: (k) => (Object.prototype.hasOwnProperty.call(userProps, k) ? userProps[k] : null),
      setProperty: (k, v) => { userProps[k] = String(v); },
      deleteProperty: (k) => { delete userProps[k]; },
    }),
  },
  CacheService: {
    getUserCache: () => ({
      get: (k) => (Object.prototype.hasOwnProperty.call(userCache, k) ? userCache[k] : null),
      put: (k, v) => { userCache[k] = String(v); },
    }),
  },
  LockService: {
    getUserLock: () => ({ waitLock: () => {}, releaseLock: () => {} }),
  },
  HtmlService: {
    XFrameOptionsMode: { DEFAULT: 'DEFAULT' },
    createHtmlOutputFromFile: (name) => {
      const out = { _name: name, _title: '', setTitle: (t) => { out._title = t; return out; }, setXFrameOptionsMode: () => out, addMetaTag: () => out };
      return out;
    },
  },
  MimeType: { PLAIN_TEXT: 'text/plain' },
  Utilities: {
    Charset: { UTF_8: 'UTF-8' },
    DigestAlgorithm: { SHA_256: 'SHA_256' },
    computeHmacSha256Signature: (val, key) => toSignedBytes(crypto.createHmac('sha256', fromAnyBytes(key)).update(fromAnyBytes(val)).digest()),
    computeDigest: (_alg, val) => toSignedBytes(crypto.createHash('sha256').update(fromAnyBytes(val)).digest()),
    base64Decode: (b64) => toSignedBytes(Buffer.from(String(b64), 'base64')),
    newBlob: (data, _ct, name) => {
      const buf = fromAnyBytes(data);
      return { _name: name || 'blob', _buf: buf, getDataAsString: () => buf.toString('utf8'), getBytes: () => toSignedBytes(buf) };
    },
  },
  DriveApp: {
    getFolderById: (id) => {
      if (id !== FOLDER_ID) throw new Error('Folder not found');
      return rootFolder;
    },
  },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(BUNDLE_PATH, 'utf8'), sandbox);

function assert(cond, msg) {
  if (!cond) throw new Error('ASSERT FAIL: ' + msg);
}

const page = sandbox.doGet({});
assert(page && page._name === 'Index', 'doGet returns Index');

const st0 = sandbox.api('state', {});
assert(st0.ok === true && st0.connected === false, 'initial disconnected');

// Valid connect
const cOk = sandbox.api('connect', {
  folder_url: 'https://drive.google.com/drive/folders/' + FOLDER_ID + '?usp=sharing',
  secret: SECRET_JSON,
  mobile_user_key: MOBKEY_JSON,
});
assert(cOk.ok === true && cOk.status === 'connected' && cOk.self_verified === true && cOk.pc_matched >= 1, 'valid connect: ' + JSON.stringify(cOk));
assert(userProps.TWOG_SECRET === SECRET_JSON, 'secret saved after valid connect');
assert(userProps.TWOG_MOBILE_USER_KEY === MOBKEY_JSON, 'mobile key saved after valid connect');
assert(userProps.TWOG_MAILBOX_FOLDER_ID === FOLDER_ID, 'folder id saved after valid connect');

// Key mismatch connect must NOT overwrite previous valid keys!
const cBad = sandbox.api('connect', {
  folder_url: FOLDER_ID,
  secret: 'WRONG-SECRET-VALUE',
  mobile_user_key: 'WRONG-MOB-KEY',
});
assert(cBad.ok === false && cBad.status === 'key_mismatch', 'wrong key rejected: ' + JSON.stringify(cBad));
assert(userProps.TWOG_SECRET === SECRET_JSON, 'previous secret preserved on key mismatch');
assert(userProps.TWOG_MOBILE_USER_KEY === MOBKEY_JSON, 'previous mobile key preserved on key mismatch');
assert(userProps.TWOG_MAILBOX_FOLDER_ID === FOLDER_ID, 'previous folder preserved on key mismatch');

// 1:1 send + room send + attachment send + blocked target/ext
const s1 = sandbox.api('send', { to: 'claude', msg: '폰 1:1 안녕📱' });
assert(s1.ok === true && s1.id, '1:1 send ok: ' + JSON.stringify(s1));

const s2 = sandbox.api('send', { to: 'room:dev', msg: '폰 단톡 긴급🚀', urgent: true });
assert(s2.ok === true && s2.id, 'room send ok: ' + JSON.stringify(s2));

const sAtt = sandbox.api('send', {
  to: 'claude',
  msg: '첨부 확인',
  attachment: { name: 'note.txt', data_base64: Buffer.from('hello from gas', 'utf8').toString('base64') },
});
assert(sAtt.ok === true && sAtt.id, 'attach send ok: ' + JSON.stringify(sAtt));

assert(sandbox.api('send', { to: 'all', msg: 'nope' }).ok === false, 'raw all rejected');
assert(sandbox.api('send', { to: 'claude', msg: 'bad', attachment: { name: 'evil.exe', data_base64: 'TVo=' } }).ok === false, 'blocked ext rejected');

const msgsRes = sandbox.api('messages', { days: 2, agent_ids: ['claude', 'codex'] });
assert(msgsRes.ok === true && msgsRes.messages.length >= 4, 'messages loaded: ' + JSON.stringify(msgsRes));
assert(!JSON.stringify(msgsRes).includes(SECRET_JSON) && !JSON.stringify(msgsRes).includes(MOBKEY_JSON), 'no secret in messages response');

const readRes = sandbox.api('read', { room: 'boss-claude' });
assert(readRes.ok === true && readRes.read_count === 1, 'read receipt written: ' + JSON.stringify(readRes));

assert(sandbox.api('agents', {}).ok === true, 'agents ok');
assert(sandbox.api('rooms', {}).rooms.length === 1, 'rooms ok');
assert(sandbox.api('prefs', { theme: 'dark' }).ok === true, 'prefs ok');

// Export all DriveApp files back to JSON
const exported = {};
function walk(fld, prefix) {
  for (const [fn, fo] of Object.entries(fld._files)) {
    exported[prefix + fn] = fo._buf.toString('base64');
  }
  for (const [dn, df] of Object.entries(fld._folders)) {
    walk(df, prefix + dn + '/');
  }
}
walk(rootFolder, '');
fs.writeFileSync(OUT_JSON, JSON.stringify({ exported, msg_ids: [s1.id, s2.id, sAtt.id] }), 'utf8');
console.log('GAS_VM_OK');
"""
            .replace("SEED_JSON", json.dumps(seed_files))
            .replace("BUNDLE_PATH", json.dumps(str(bundle_path)))
            .replace("SECRET_JSON", json.dumps(cfg["secret"]))
            .replace("MOBKEY_JSON", json.dumps(cfg["mobile_user_key"]))
            .replace("OUT_JSON", json.dumps(str(vm_out_path))),
            encoding="utf-8",
        )

        res = subprocess.run([node_bin, str(vm_driver)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertIn("GAS_VM_OK", res.stdout)

        # Write DriveApp-generated files into temporary Python mailbox and verify end-to-end
        vm_out = json.loads(vm_out_path.read_text(encoding="utf-8"))
        for rel, b64 in vm_out["exported"].items():
            dst = mb_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(base64.b64decode(b64))

        all_rows = g.all_messages(cfg)
        by_id = {m["id"]: m for m in all_rows}
        for mid in vm_out["msg_ids"]:
            self.assertIn(mid, by_id)
            row = by_id[mid]
            self.assertTrue(g.verified(cfg, row), f"sig verify failed: {mid}")
            self.assertTrue(g.verified_user(cfg, row), f"user_sig verify failed: {mid}")
            self.assertEqual(g.verified_user_source(cfg, row), "mobile")

        # Claude receives 1:1 + room + attachment, Codex receives only room:dev
        c_inbox = g.inbox(cfg, "claude")
        self.assertEqual([m["msg"] for m in c_inbox], ["폰 1:1 안녕📱", "폰 단톡 긴급🚀", "첨부 확인"])
        c_fmt = g.format_msgs(cfg, "claude", c_inbox)
        self.assertIn("✓ 사용자(📱) / user(mobile)", c_fmt)
        self.assertIn("해시 확인됨", c_fmt)

        x_inbox = g.inbox(cfg, "codex")
        self.assertEqual([m["msg"] for m in x_inbox], ["폰 단톡 긴급🚀"])

        # GAS read receipt is verified in all_rows and clears unread status in chat.load_messages
        self.assertTrue(any(m.get("kind") == "read" and ai_row["id"] in (m.get("ref") or []) for m in all_rows))
        import twogphone_chat as chat
        snap = chat.load_messages(cfg, days=2)
        ai_ui = [m for m in snap["messages"] if m["id"] == ai_row["id"]][0]
        self.assertEqual(ai_ui["unread_count"], 0)
        self.assertEqual(len([m for m in snap["messages"] if m.get("via_mobile")]), 3)


if __name__ == "__main__":
    unittest.main()


class DesktopShortcutTest(unittest.TestCase):
    """CANA.lnk is created after a successful install; the .lnk writer itself is faked (no PowerShell)."""

    def setUp(self):
        import types
        self.types = types
        self.tmp = tempfile.mkdtemp()
        self.desktop = Path(self.tmp) / "바탕 화면"
        self.desktop.mkdir()
        env = patch.dict(os.environ, {"TWOGPHONE_DESKTOP_DIR": str(self.desktop), "CODEX_HOME": str(Path(self.tmp) / "codex")})
        env.start()
        self.addCleanup(env.stop)
        self.cfg = make_cfg(self.tmp)
        self.writes = []
        patches = [
            patch.object(g, "_is_windows", return_value=True),
            patch.object(g, "_write_lnk", side_effect=self._fake_write),
            patch.object(g, "_read_lnk", side_effect=self._fake_read),
        ]
        for pt in patches:
            pt.start()
            self.addCleanup(pt.stop)

    def _fake_write(self, plan):
        self.writes.append(plan)
        Path(plan["path"]).write_text(json.dumps({"target": plan["target"], "arguments": plan["arguments"],
                                                  "description": plan["description"]}), encoding="utf-8")
        return True

    def _fake_read(self, path):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except ValueError:
            return None

    def _install(self, dry_run=False, remove=False):
        args = self.types.SimpleNamespace(host="codex", agent="codex", vscode_task="", dry_run=dry_run)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = g.cmd_install(self.cfg, args, remove=remove)
        return rc, buf.getvalue()

    @property
    def lnk(self):
        return self.desktop / g.SHORTCUT_NAME

    def test_install_creates_shortcut_with_app_mode(self):
        rc, out = self._install()
        self.assertEqual(rc, 0)
        self.assertTrue(self.lnk.is_file())
        self.assertIn("chat --app", self.writes[-1]["arguments"])
        self.assertTrue(self.writes[-1]["icon"].endswith("cana.ico"))
        self.assertTrue(Path(self.writes[-1]["icon"]).is_file())
        self.assertIn("created", out)

    def test_duplicate_install_updates_single_shortcut(self):
        self._install()
        rc, out = self._install()
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.writes), 2)
        self.assertEqual([p.name for p in self.desktop.iterdir()], [g.SHORTCUT_NAME])
        self.assertIn("updated", out)

    def test_dry_run_prints_plan_and_writes_nothing(self):
        rc, out = self._install(dry_run=True)
        self.assertEqual(rc, 0)
        self.assertFalse(self.lnk.exists())
        self.assertEqual(self.writes, [])
        self.assertIn("Desktop shortcut (planned)", out)
        self.assertIn("chat --app", out)

    def test_uninstall_keeps_shared_shortcut(self):
        self._install()
        rc, _ = self._install(remove=True)
        self.assertEqual(rc, 0)
        self.assertTrue(self.lnk.is_file())
        self.assertEqual(len(self.writes), 1)

    def test_repair_command_recreates_and_dry_run_writes_nothing(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(g.main(["shortcut", "--dry-run"]), 0)
        self.assertFalse(self.lnk.exists())
        self.assertIn("planned", out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(g.main(["shortcut"]), 0)
        self.assertTrue(self.lnk.is_file())

    def test_foreign_shortcut_is_left_alone(self):
        foreign = json.dumps({"target": "C:/Other/cana.exe", "arguments": "", "description": "Other CANA app"})
        self.lnk.write_text(foreign, encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(g.ensure_desktop_shortcut(), 2)
        self.assertEqual(self.lnk.read_text(encoding="utf-8"), foreign)
        self.assertEqual(self.writes, [])
        self.assertIn("another program", err.getvalue())
        rc, _ = self._install()  # install itself still succeeds
        self.assertEqual(rc, 0)
        self.assertEqual(self.lnk.read_text(encoding="utf-8"), foreign)

    def test_failed_write_reports_repair_command(self):
        with patch.object(g, "_write_lnk", return_value=False), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(g.ensure_desktop_shortcut(), 1)
        self.assertIn("python twogphone.py shortcut", err.getvalue())

    def test_plan_for_source_install_and_frozen_exe(self):
        script = Path(self.tmp) / "한글 폴더" / "twogphone.py"
        script.parent.mkdir()
        script.write_text("", encoding="utf-8")
        exe = Path(self.tmp) / "Python 3" / "python.exe"
        exe.parent.mkdir()
        exe.write_text("", encoding="utf-8")
        plan = g.shortcut_plan(script_path=script, exe=exe, frozen=False)
        self.assertEqual(plan["arguments"], f'-X utf8 "{script.resolve()}" chat --app')
        self.assertEqual(plan["workdir"], str(script.resolve().parent))
        self.assertEqual(plan["path"], self.desktop / "CANA.lnk")
        frozen = g.shortcut_plan(exe=Path(self.tmp) / "dist" / "2g-phone.exe", frozen=True)
        self.assertEqual(frozen["arguments"], "chat --app")
        self.assertTrue(frozen["target"].endswith("2g-phone.exe"))

    def test_is_our_shortcut(self):
        self.assertTrue(g._is_our_shortcut({"description": g.SHORTCUT_DESCRIPTION}))
        self.assertTrue(g._is_our_shortcut({"arguments": '-X utf8 "D:/x/twogphone.py" chat --app', "target": "pythonw.exe"}))
        self.assertFalse(g._is_our_shortcut({"arguments": "", "target": "C:/Other/cana.exe"}))
        self.assertFalse(g._is_our_shortcut(None))

    def test_non_windows_skips(self):
        with patch.object(g, "_is_windows", return_value=False), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(g.ensure_desktop_shortcut(), 0)
        self.assertFalse(self.lnk.exists())
        self.assertIn("Windows only", out.getvalue())

    def test_chat_app_flag_reaches_run(self):
        import twogphone_chat
        with patch.object(twogphone_chat, "run", return_value=0) as run, patch.object(g, "load_config", return_value=self.cfg):
            self.assertEqual(g.main(["chat", "--app", "--port", "8899"]), 0)
        self.assertEqual(run.call_args.args[1], 8899)
        self.assertTrue(run.call_args.kwargs["app_window"])
