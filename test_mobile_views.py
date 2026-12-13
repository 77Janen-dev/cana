"""Check the page that is actually shipped to Apps Script."""
import json
import re
import tempfile
import unittest
from pathlib import Path

import twogphone


class MobileViewsTest(unittest.TestCase):
    def test_first_connection_is_separate_from_reopening_chat(self):
        static = Path(twogphone.__file__).parent / "twogphone_assets" / "static"
        about = (static / "index.html").read_text(encoding="utf-8").split('data-tab-pane="about"', 1)[1]
        self.assertLess(about.index('href="/mobile-setup"'), about.index('<details id="setMobileQrWrap" hidden>'))
        self.assertIn('id="setMobileQrCanvas"', about.split("</details>", 1)[0])
        setup = (static / "mobile_setup.html").read_text(encoding="utf-8")
        main, advanced = setup.split("<details", 1)
        self.assertIn('id="pairQrCanvas"', main)
        self.assertIn('id="msQrCanvas"', advanced)
        self.assertIn("아래 QR은 입력한 주소를 열기만 합니다", advanced)

    def test_built_settings_and_pairing(self):
        with tempfile.TemporaryDirectory() as home:
            bundle = twogphone.build_mobile_bundle({"_state": home, "agents": ["codex"]})
            page = (Path(bundle["bundle_dir"]) / "Index.html").read_text(encoding="utf-8")
            code = (Path(bundle["bundle_dir"]) / "Code.gs").read_text(encoding="utf-8")
        icons = json.loads(code.split("var MOBILE_ICONS_ = ", 1)[1].strip().rstrip(";"))
        self.assertGreaterEqual(len(icons), 50)
        self.assertEqual(icons["mascot:cat"]["name"], "고양이")
        self.assertTrue(icons["brand:deepseek"]["src"].startswith("data:image/svg+xml;base64,"))
        self.assertIn('<select name="preset"', page)
        self.assertIn('<select name="role">', page)
        self.assertIn('<option value="리뷰어">', page)
        self.assertNotIn("<!-- GAS_ROLE_OPTIONS -->", page)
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
