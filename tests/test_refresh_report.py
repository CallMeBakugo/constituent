"""Phone refresh history survives retries and an application restart."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from constituent.mobile import refresh_summary
from constituent.store import Store
from constituent.sync import HOUSE_SITES, HOUSE_XML, SENATE_XML, refresh


class RefreshReportTest(TestCase):
    def test_full_partial_failed_and_reopened(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "records.db"
            store = Store(path)
            failures = set()

            def fetch(url, *args):
                if url in failures:
                    raise TimeoutError("timed out")
                # Conditional requests report unchanged. The House directory
                # always fetches the XML and website even on a repeat check.
                if url in (HOUSE_XML, HOUSE_SITES):
                    return b"", {}
                return None, {}

            with patch("constituent.sync.fetch", fetch), patch("constituent.sync.house_members", return_value=[]):
                refresh(store)
                last_full = store.get_setting("last_sync")
                self.assertTrue(last_full)
                self.assertEqual(store.get_setting("refresh_report")["failed"], [])
                failures.add(SENATE_XML)
                samples = []
                refresh(store, completion=lambda done, total: samples.append((done, total)))
                total = samples[0][1]
                self.assertEqual(samples, [(done, total) for done in range(total+1)])
                report = Store(path).get_setting("refresh_report")
                self.assertIn("House bills", report["ok"])
                self.assertEqual(report["failed"], ["Senate directory — timed out"])
                self.assertTrue(refresh_summary(report, last_full).startswith("Partly refreshed"))
            with patch("constituent.sync.fetch", side_effect=OSError("offline")):
                refresh(store)
            report = Store(path).get_setting("refresh_report")
            self.assertEqual(report["ok"], [])
            self.assertTrue(refresh_summary(report, last_full).startswith("Refresh failed"))
            self.assertEqual(last_full, store.get_setting("last_sync"))

    def test_legacy_and_interrupted_refresh(self):
        self.assertIn("No refresh yet", refresh_summary(None, None))
        stamp = "2026-11-18T10:30:00+00:00"
        self.assertIn("Last refreshed", refresh_summary(None, stamp))
        self.assertIn("interrupted", refresh_summary({"state": "started", "time": stamp}, None))
