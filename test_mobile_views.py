"""Check the page that is actually shipped to Apps Script."""
import re
import tempfile
import unittest
from pathlib import Path

import twogphone


class MobileViewsTest(unittest.TestCase):
    def test_built_settings_and_pairing(self):
        with tempfile.TemporaryDirectory() as home:
            bundle = twogphone.build_mobile_bundle({"_state": home, "agents": ["codex"]})
            page = (Path(bundle["bundle_dir"]) / "Index.html").read_text(encoding="utf-8")
        self.assertTrue(bundle["within_limit"])
        self.assertEqual(set(re.findall(r'data-pane="([a-z]+)"', page)), {
            "profile", "agents", "notifications", "attachments",
            "mailbox", "display", "security", "about",
        })
        for control in ("openSettingsBtn", "gasSettingsView", "gasBack", "gasExit", "gasRecheckBtn"):
            self.assertEqual(page.count('id="' + control + '"'), 1, control)
        for obsolete in ("gasSetupForm", "gasSecretInput", "gasMobileKeyInput", "gasFolderInput",
                         "gasResetKeysBtn", "gasSettingsBackdrop"):
            self.assertNotIn(obsolete, page)
        self.assertIn('form="composerForm" id="sendBtn"', page)
        self.assertIn('apiCall("state")', page)
        self.assertIn("pair_status", page)
        self.assertIn("pair_message", page)
        self.assertNotIn("twog:pair", page)
        self.assertIn('addEventListener("popstate"', page)
