import os
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch
from urllib.request import HTTPSHandler

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton

from constituent import home, network
from constituent.privacy_ui import SessionCheckBox, Workspace
from constituent.store import Store
from constituent.ui import Window
from constituent.vault import Vault


class AndroidTrustTest(unittest.TestCase):
    def test_android_opener_loads_exported_anchors_on_first_use(self):
        anchor = ssl.create_default_context().get_ca_certs(binary_form=True)[0]
        network.public_opener.cache_clear()
        self.addCleanup(network.public_opener.cache_clear)
        with TemporaryDirectory() as tmp, patch.dict(os.environ, ANDROID_PRIVATE=tmp):
            with self.assertRaisesRegex(OSError, "trusted certificate list"):
                network.public_opener()
            (Path(tmp) / "android-trust.pem").write_text(ssl.DER_cert_to_PEM_cert(anchor))
            opener = network.public_opener()
            context = next(h._context for h in opener.handlers if isinstance(h, HTTPSHandler))
            self.assertEqual(context.get_ca_certs(binary_form=True), [anchor])
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
            self.assertIs(opener, network.public_opener())


class MobileWorkspaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_home_contact_actions_and_ambiguous_zip(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root / "civic.db")
            store.set_setting("profile", {"state": "WA", "district": "07", "zip": "98101", "address": "", "name": ""})
            win = Window(store, root, automatic_refresh=False, mobile=True)
            self.addCleanup(win.deleteLater)
            win.resize(345, 700)
            win.show()
            win.open_home()
            page = win.deck.currentWidget()
            self.assertTrue(any("U.S. senator" in l.text() for l in page.findChildren(QLabel)))
            self.assertTrue(any("U.S. representative · WA, District 7" in l.text() for l in page.findChildren(QLabel)))
            phone = next(l for l in page.findChildren(QLabel) if "tel:" in l.text())
            with patch("constituent.ui.QDesktopServices.openUrl") as handoff:
                phone.linkActivated.emit("ignored")
                self.assertEqual(handoff.call_args.args[0].scheme(), "tel")
            win.open_home("State")
            page = win.deck.currentWidget()
            picker = page.findChild(QComboBox)
            self.assertEqual(picker.currentIndex(), -1)
            picker.setCurrentIndex(0)
            self.assertTrue(any("mailto:" in l.text() for l in page.findChildren(QLabel)))
            self.app.processEvents()
            self.assertLessEqual(page.minimumSizeHint().width(), win.width())
            win.open_home("Local")
            self.assertTrue(any("ward or district" in b.text() for b in win.deck.currentWidget().findChildren(QPushButton)))
            win.home_result = {"address": ["Matched address", "WA"], "data": {"matched": "Matched address", "date": "2026-01-01",
                "sections": [{"title": "District 7", "note": "State Legislative District (Upper)", "url": "",
                              "people": [{"name": "Test official", "role": "Upper · 7", "contact": ["(555) 555-0100"]}]}]}}
            win.open_home("State")
            page = win.deck.currentWidget()
            self.assertFalse(page.findChildren(QComboBox))
            self.assertTrue(any("State senator" in l.text() for l in page.findChildren(QLabel)))
            self.assertTrue(any("tel:5555550100" in l.text() for l in page.findChildren(QLabel)))
            win.hide()

    def test_contact_values(self):
        self.assertEqual(home.contact_action("(202) 555-0100 ext. 4")[1], "tel:2025550100;ext=4")
        self.assertEqual(home.contact_action("office@example.gov")[1], "mailto:office@example.gov")
        for value in ("office@example.gov?bcc=other@example.gov", "https://example.gov/", "100 Civic Center"):
            self.assertFalse(home.contact_action(value)[1])

    def test_unlock_feedback_full_row_and_screen_lock(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "vault.db"
            Store(path).quiesce()
            vault = Vault(path)
            vault.create("password", "synthetic test password")
            ws = Workspace(path, root, mobile=True, offline=True)
            self.addCleanup(ws.lease.close)
            self.addCleanup(ws.front.deleteLater)
            ws.prompt()
            check = ws.form.findChild(SessionCheckBox)
            self.app.processEvents()
            self.assertGreaterEqual(check.height(), 56)
            QTest.mouseClick(check, Qt.MouseButton.LeftButton, pos=QPoint(check.width() - 3, check.height() // 2))
            self.assertFalse(check.isChecked())
            ws.clear_form()
            proceed = Event()

            def slow_unlock():
                proceed.wait(5)
                return ws.vault.unlock("synthetic test password")

            def wait_for_job():
                deadline = time.monotonic() + 10
                while ws.job and time.monotonic() < deadline:
                    QTest.qWait(20)
                self.assertIsNone(ws.job)
                self.assertTrue(ws.busy.isHidden())

            ws.work(slow_unlock)
            self.assertFalse(ws.busy.isHidden())
            self.assertIn("credential", ws.message.text())
            self.assertFalse(ws.unlock_button.isEnabled())
            ws.signal_lock()
            proceed.set()
            wait_for_job()
            self.assertIsNone(ws.window)
            ws.work(lambda: ws.vault.unlock("wrong password"))
            wait_for_job()
            self.assertIn("try again", ws.message.text())
            ws.work(lambda: ws.vault.unlock("synthetic test password"))
            wait_for_job()
            self.assertTrue(ws.window.visible_bills)
            ws.signal_lock()
            self.app.processEvents()
            self.assertIsNone(ws.window)
            ws.front.hide()
            network.offline.clear()
