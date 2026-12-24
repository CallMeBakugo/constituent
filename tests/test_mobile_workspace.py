import os
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import HTTPSHandler

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QContextMenuEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QTextEdit,
)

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

    def letter_window(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        store = Store(root / "civic.db")
        store.set_setting("profile", {"state": "WA", "district": "07", "zip": "98101",
                                      "address": "123 Synthetic Lane\nUnit 4", "name": "Example"})
        win = Window(store, root, automatic_refresh=False, mobile=True)
        self.addCleanup(win.deleteLater)
        win.privacy = SimpleNamespace(vault=Vault(store.path))
        return win

    def test_draft_selection_uses_private_clipboard(self):
        win = self.letter_window()
        address = win.profile["address"]

        def interact(dialog):
            editor = dialog.findChild(QTextEdit)
            body = editor.toPlainText()
            self.assertTrue(body.endswith(address))
            next(b for b in dialog.findChildren(QPushButton) if b.text() == "Copy letter").click()
            bridge.assert_called_once_with("copy", body.encode())
            for action, key in (("edit-copy", Qt.Key.Key_C), ("edit-cut", Qt.Key.Key_X)):
                for shortcut in (True, False):
                    bridge.reset_mock()
                    editor.setPlainText(body)
                    cursor = editor.textCursor()
                    cursor.movePosition(QTextCursor.MoveOperation.End)
                    cursor.setPosition(cursor.position() - len(address), QTextCursor.MoveMode.KeepAnchor)
                    editor.setTextCursor(cursor)
                    if shortcut:
                        QTest.keyClick(editor, key, Qt.KeyboardModifier.ControlModifier)
                    else:
                        menus = []
                        with patch.object(QMenu, "popup", lambda menu, pos: menus.append(menu)):
                            event = QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, QPoint(), QPoint())
                            editor.contextMenuEvent(event)
                        next(a for a in menus[0].actions() if a.objectName() == action).trigger()
                    bridge.assert_called_once_with("copy", address.encode())
                    self.assertEqual(editor.toPlainText(), body if action == "edit-copy" else body[:-len(address)])
            return QDialog.DialogCode.Rejected

        with (patch("constituent.clipboard.ANDROID", True), patch("constituent.android.request") as bridge,
              patch.object(QDialog, "exec", interact)):
            win.advocate(win.visible_bills[0], "support")

    def test_closed_editors_clear_before_erase_and_are_disposed(self):
        win = self.letter_window()
        dialogs = []

        def interact(dialog):
            dialogs.append(dialog)
            self.assertIn(win.profile["address"], dialog.findChild(QTextEdit).toPlainText())
            if len(dialogs) == 1:
                next(b for b in dialog.findChildren(QPushButton) if b.text() == "Save profile").click()
            else:
                dialog.reject()
            return dialog.result()

        with patch.object(QDialog, "exec", interact):
            self.assertTrue(win.edit_profile())
            self.assertIsNone(win.edit_profile())
            win.advocate(win.visible_bills[0], "support")
        self.assertEqual(len(dialogs), 3)
        for dialog in dialogs:
            self.assertFalse(dialog.findChild(QTextEdit).toPlainText())
            self.assertFalse(any(field.text() for field in dialog.findChildren(QLineEdit)))

        def erase(dialog):
            next(b for b in dialog.findChildren(QPushButton) if b.text() == "Erase personal records").click()
            return dialog.result()

        with (patch.object(QDialog, "exec", erase),
              patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes)):
            win.privacy_settings()
        self.assertFalse(win.store.get_setting("profile"))
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertFalse(win.findChildren(QDialog))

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
