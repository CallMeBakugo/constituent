from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue
import tempfile
from threading import Event
import unittest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from constituent import diary_sync
from constituent.home import local_district
from constituent.mobile import BillList
from constituent.store import Store


class HomeAndDiaryTest(unittest.TestCase):
    def test_place_boundary(self):
        # Intersect Seattle City Hall with the city and county layers independently.
        point = {"x": -122.3303, "y": 47.6039}
        self.assertEqual(local_district("5363000", point)["number"], "7")
        self.assertIsNotNone(local_district("53033", point))
        self.assertIsNone(local_district("5363000", {"x": -86.78, "y": 36.16}))

    def test_two_way_pairing_retries_and_sent_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            desktop, phone = (Store(Path(tmp) / (name + ".db")) for name in ("desktop","phone"))
            a = desktop.log("H.R. 1", "Office A", "support", "Copied")
            phone.log("S. 2", "Office B", "oppose", "Copied")
            def exchange(bad_first=False):
                ready = Queue()
                stopped = Event()
                with ThreadPoolExecutor() as pool:
                    server = pool.submit(diary_sync.host, desktop, "127.0.0.1",
                                         lambda *args: ready.put(args), stopped)
                    try:
                        addr, code = ready.get(timeout=10)
                        if bad_first:
                            with self.assertRaises(ValueError):
                                diary_sync.join(phone, addr, ("0" if code[0] != "0" else "1") + code[1:])
                            self.assertEqual(len(desktop.diary()), 1)
                        diary_sync.join(phone, addr, code)
                        self.assertTrue(server.result(timeout=10))
                    finally:
                        stopped.set()
            exchange(True)
            desktop.mark_sent(a)
            exchange()
            self.assertEqual(len(phone.diary()), 2)
            self.assertEqual(diary_sync.entries(phone), diary_sync.entries(desktop))
            self.assertTrue(any(r["status"] == "Marked sent" for r in phone.diary()))


class TouchTest(unittest.TestCase):
    def test_swipe_then_explicit_tap(self):
        app = QApplication.instance() or QApplication([])
        bills = BillList()
        bills.resize(320, 200)
        bills.addItems([str(i) for i in range(60)])
        bills.show()
        app.processEvents()
        opened = []
        bills.chosen.connect(lambda item: opened.append(item.text()))
        device = QTest.createTouchDevice()
        view = bills.viewport()
        gesture = QTest.touchEvent(view, device)
        gesture.press(0, QPoint(80,160), view).commit()
        for y in range(150, 44, -15):
            gesture.move(0,QPoint(80,y),view).commit()
            QTest.qWait(12)
        gesture.release(0,QPoint(80,40),view).commit()
        QTest.qWait(70)
        self.assertEqual(opened, [])
        self.assertGreater(bills.verticalScrollBar().value(), 0)
        bills.scroller.stop()
        pos = QPoint(60,60)
        expected = bills.itemAt(pos).text()
        gesture.press(0,pos,view).commit()
        gesture.release(0,pos,view).commit()
        app.processEvents()
        self.assertEqual(opened, [expected])
        bills.close()
