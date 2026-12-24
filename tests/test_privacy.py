from contextlib import closing
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.request import HTTPRedirectHandler, Request

from constituent import diary_sync, home, network, sources
from constituent.advocacy import ensure_templates
from constituent.store import Store
from constituent.vault import Vault


class PrivacyTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "workspace.db"
        self.store = Store(self.path)
        self.vault = Vault(self.path)
        self.password = "synthetic example for testing"

    def test_migration_wal_session_and_cold_unlock(self):
        marker = "synthetic-private-diary-1221"
        self.store.log("H.R. 1", marker, "support", "Copied")
        self.store.set_setting("profile", {"address":marker})
        self.store.quiesce()
        key = self.vault.create("password", self.password)
        encrypted = Store(self.path, key)
        self.assertEqual(encrypted.diary()[0]["official"], marker)
        self.assertEqual(encrypted.get_setting("profile")["address"], marker)
        directory = ensure_templates(self.path.parent)
        (directory/"support.txt").write_text(marker)
        self.assertEqual(ensure_templates(self.path.parent, encrypted)["support"], marker)
        self.assertFalse((directory/"support.txt").exists())
        self.assertEqual(encrypted.get_setting("template:support"),marker)
        self.assertTrue(encrypted.bills("surveillance"))
        with encrypted.connect() as writer:
            writer.execute("INSERT INTO watched VALUES (?)",(marker,))
            writer.commit()
            for file in self.path.parent.iterdir():
                if file.is_file():
                    self.assertNotIn(marker.encode(), file.read_bytes())
        with self.assertRaises(sqlite3.DatabaseError), closing(sqlite3.connect(self.path)) as plain:
            plain.execute("SELECT * FROM diary").fetchall()
        self.vault.remember(key, "0007")
        self.assertEqual(self.vault.resume("0007"), key)
        for _ in range(5):
            with self.assertRaises(ValueError):
                self.vault.resume("9999")
        self.assertIsNone(self.vault.session)
        cold = Vault(self.path)
        with self.assertRaises(ValueError):
            cold.unlock("0007")
        self.assertEqual(cold.unlock(self.password), key)
        encrypted.lock()
        with self.assertRaises(PermissionError):
            encrypted.diary()

    def test_interrupted_migration_can_resume(self):
        self.store.set_setting("profile", {"name":"Example"})
        self.store.quiesce()
        with patch.object(self.vault, "migrate", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.vault.create("password", self.password)
        with self.assertRaises(PermissionError):
            Store(self.path)
        key = Vault(self.path).unlock(self.password)
        self.assertEqual(Store(self.path,key).get_setting("profile"), {"name":"Example"})

    def test_deletion_survives_stale_peer(self):
        pk = self.store.log("Bill","Office","oppose","Copied")
        stale = diary_sync.snapshot(self.store)
        self.store.delete_entry(pk)
        diary_sync.merge(self.store, stale["entries"], stale["deleted"])
        self.assertFalse(self.store.diary())
        self.assertEqual(diary_sync.snapshot(self.store)["deleted"], [stale["entries"][0]["sync_id"]])

    def test_zip_is_local_and_constrained_to_state(self):
        with patch.object(sources, "public_opener", side_effect=AssertionError):
            self.assertEqual(home.district_candidates("NY","10003"), ["10","12"])
            self.assertFalse(home.district_candidates("AK","10003"))
            self.assertTrue(list(home.nearby_offices("NY","10003")))
            self.assertFalse(list(home.nearby_offices("AK","10003")))

    def test_redirect_keeps_validators_on_original_host(self):
        handler = network.SecureRedirect()
        request = Request("https://www.house.gov/old", headers={"If-None-Match": "private-tag"})
        with patch.object(HTTPRedirectHandler, "redirect_request") as forward:
            with self.assertRaises(ValueError):
                handler.redirect_request(request, None, 302, "", {}, "https://other.example/new")
            forward.assert_not_called()
        redirected = handler.redirect_request(request, None, 302, "", {}, "https://WWW.house.gov/new")
        self.assertEqual(redirected.get_header("If-none-match"), "private-tag")

    def test_offline_and_https(self):
        for url in ("http://house.gov", "file:///local", "https://a@house.gov", "https://example.org:1234"):
            with self.assertRaises(ValueError):
                network.check_request(url)
        network.offline.set()
        try:
            with patch.object(sources,"public_opener",side_effect=AssertionError):
                with self.assertRaises(OSError):
                    sources.fetch("https://www.house.gov/")
        finally:
            network.offline.clear()
