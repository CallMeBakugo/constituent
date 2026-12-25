"""Native Qt desktop interface for the local civic workspace."""

from html import escape
import json
import sqlite3
from datetime import date

from PySide6.QtCore import QEvent, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton,
    QProgressBar, QScrollArea, QSizePolicy, QStackedWidget, QSystemTrayIcon, QTabWidget, QTextEdit,
    QVBoxLayout, QWidget,
)

from .advocacy import ensure_templates, letter, mailto
from .agency import AGENCY_OPINIONS, RULEMAKING, comment_window
from .legislation import EVENT_LABELS, action_kind, bill_stage
from .mobile import BillList, NavigationDrawer, explain_failure, local_time, phone_dialog, refresh_summary, touch_scroll
from . import home, network
from .pairing_ui import Task, sync_dialog
from .office_data import bill_votes, official_contact
from .sources import FISC_OPINIONS, GPO, HOUSE_LOOKUP
from .store import STATUSES, STATES, now
from .sync import current_congress, refresh
from .theme import apply_theme, cache_phone_theme, phone_theme



class DraftEdit(QTextEdit):
    """Use the same private clipboard as Copy letter for selected text."""

    def __init__(self, copy_private):
        super().__init__()
        self.copy_private = copy_private
        self.setAcceptRichText(False)

    def copy(self):
        cursor = self.textCursor()
        if cursor.hasSelection():
            self.copy_private(cursor.selection().toPlainText())

    def cut(self):
        if not self.isReadOnly():
            self.copy()
            self.textCursor().removeSelectedText()

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy()
        elif event.matches(QKeySequence.StandardKey.Cut):
            self.cut()
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu(event.pos())
        # Qt wires these actions directly to its internal text control.
        for action in menu.actions():
            if action.objectName() in ("edit-copy", "edit-cut"):
                action.triggered.disconnect()
                action.triggered.connect(self.copy if action.objectName() == "edit-copy" else self.cut)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(event.globalPos())


def label(text="", name="", wrap=False):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setObjectName(name)
    item.setWordWrap(wrap)
    return item


def button(text, callback, role=""):
    item = QPushButton(text)
    item.setObjectName(role)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    item.clicked.connect(callback)
    return item


def box(widget=None, margins=(0, 0, 0, 0), gap=10, horizontal=False):
    layout = (QHBoxLayout if horizontal else QVBoxLayout)(widget)
    layout.setContentsMargins(*margins)
    layout.setSpacing(gap)
    return layout


def frame(name, margins=(18, 18, 18, 18), gap=10):
    widget = QFrame()
    widget.setObjectName(name)
    return widget, box(widget, margins, gap)


def rule():
    item = QFrame()
    item.setObjectName("rule")
    return item


def scroll(layout_widget):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(layout_widget)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return area


def plain_scroll(margins=(0, 0, 0, 0), gap=12):
    widget = QWidget()
    return scroll(widget), box(widget, margins, gap)


def office_link(title, url, layout):
    parsed = QUrl(url or "")
    if network.https_host(url):
        layout.addWidget(button(f"{title} · {parsed.host()}", lambda: QDesktopServices.openUrl(parsed), "link"))


def badge(status):
    item = label(status)
    item.setProperty("stage", status)
    return item


def display_date(iso):
    try:
        return date.fromisoformat(iso[:10]).strftime("%b %d, %Y").replace(" 0", " ")
    except ValueError:
        return "Date unavailable"


def safe_open(url):
    if not network.https_host(url).endswith(".gov"):
        return False
    return QDesktopServices.openUrl(QUrl(url))


class RefreshThread(QThread):
    progress = Signal(str)
    completion = Signal(int, int)
    result = Signal(int, list)

    def __init__(self, store):
        super().__init__()
        self.store = store

    def run(self):
        try:
            count, errors = refresh(self.store, self.progress.emit, self.completion.emit)
        except Exception as error:
            count, errors = 0, [str(error)]
            try:
                self.store.set_setting("refresh_report", {"state": "error", "time": now(),
                                       "ok": [], "failed": errors})
            except (sqlite3.Error, PermissionError):
                pass  # The result signal must still release the refresh controls.
        self.result.emit(count, errors)


class Window(QMainWindow):
    def __init__(self, store, config, *, automatic_refresh=True, mobile=False, force_offline=False, first_hub=None):
        super().__init__()
        self.store = store
        self.mobile = mobile
        self.force_offline = force_offline
        if force_offline or store.get_setting("offline", False):
            network.offline.set()
        else:
            network.offline.clear()
        self.config = config
        if mobile:
            self.theme, self.green_mode = phone_theme(config, store)
        else:
            self.theme, self.green_mode = "green", store.get_setting("theme", "dark")
        self.apply_appearance()
        self.templates = ensure_templates(config, store if store.key is not None else None)
        self.profile = store.get_setting("profile")
        self.hub_id = 1
        self.view = "hub"
        self.active_bill = None
        self.worker = None
        self.office_workers = set()
        self.home_result = None
        self.home_level = "Federal"
        self.home_pending = False
        self.retired = False
        self.quitting = False
        self.sync_errors = []
        self.setWindowTitle("Constituent")
        if self.mobile:
            self.resize(390, 780)
        else:
            self.resize(1350, 860)
            self.setMinimumSize(1060, 690)

        shell = QWidget()
        root = box(shell, gap=0, horizontal=True)
        self.setCentralWidget(shell)
        self.sidebar, self.navigation = frame("sidebar", (16, 22, 16, 18), 10)
        self.sidebar.setFixedWidth(228)
        root.addWidget(self.sidebar)
        self.sidebar.setVisible(not self.mobile)

        main = QWidget()
        main_layout = box(main, gap=0)
        root.addWidget(main, 1)
        top = QFrame()
        top.setObjectName("topbar")
        top.setFixedHeight(61)
        margins = (8, 0, 8, 0) if self.mobile else (24, 0, 24, 0)
        top_layout = box(top, margins, 9, horizontal=True)
        main_layout.addWidget(top)
        self.breadcrumb = label("", "strong")
        if self.mobile:
            self.drawer = NavigationDrawer(self)
            self.menu_button = button("Menu", self.drawer.present)
            self.menu_button.setAccessibleName("Open navigation menu")
            self.menu_button.setMinimumWidth(60)
            top_layout.addWidget(self.menu_button)
            top_layout.addWidget(label("Constituent", "appTitle"))
        else:
            top_layout.addWidget(self.breadcrumb)
        top_layout.addStretch()
        self.feed_status = button("", self.sync_info, "link")
        self.feed_status.setToolTip("View data sources and the last refresh result")
        if not self.mobile:
            top_layout.addWidget(self.feed_status)
        self.refresh_button = button("Refresh" if self.mobile else "↻  Refresh", self.start_refresh)
        top_layout.addWidget(self.refresh_button)
        if self.mobile:
            self.feed_status.setObjectName("refreshStatus")
            self.feed_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            main_layout.addWidget(self.feed_status)
        self.refresh_bar = QProgressBar()
        self.refresh_bar.setAccessibleName("Refresh progress by source")
        self.refresh_bar.setFixedHeight(7)
        self.refresh_bar.setTextVisible(False)
        self.refresh_bar.hide()
        main_layout.addWidget(self.refresh_bar)
        self.deck = QStackedWidget()
        main_layout.addWidget(self.deck, 1)

        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("Constituent")
        self.tray.activated.connect(self.activate_tray)
        self.tray.messageClicked.connect(self.restore_window)
        tray_menu = QMenu(self)
        tray_menu.addAction("Show Constituent", self.restore_window)
        tray_menu.addSeparator()
        tray_menu.addAction("Quit Constituent", self.request_quit)
        self.tray.setContextMenu(tray_menu)
        if not self.mobile:
            self.tray.show()
        self.poll = QTimer(self)
        self.poll.setInterval(4 * 60 * 60 * 1000)
        self.poll.timeout.connect(self.start_refresh)
        if automatic_refresh:
            self.poll.start()
            QTimer.singleShot(2500, self.start_refresh)
        self.update_feed_status()
        self.open_hub(first_hub[0]["id"] if first_hub else 1, initial=first_hub)

    def nav(self):
        if self.mobile:
            return
        while self.navigation.count():
            item = self.navigation.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        brand = QWidget()
        row = box(brand, (3, 0, 0, 0), 9, horizontal=True)
        icon = label("C", "brandIcon")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setFixedSize(34, 34)
        row.addWidget(icon)
        row.addWidget(label("Constituent", "wordmark"))
        row.addStretch()
        self.navigation.addWidget(brand)
        self.navigation.addSpacing(22)
        self.navigation.addWidget(label("LEGISLATION HUBS", "navLabel"))
        hub_widget = QWidget()
        hub_layout = box(hub_widget, gap=4)
        for hub in self.store.hubs():
            item = button(hub["name"], lambda checked=False, key=hub["id"]: self.open_hub(key))
            item.setCheckable(True)
            item.setChecked(self.view in {"hub", "filings"} and hub["id"] == self.hub_id)
            hub_layout.addWidget(item)
        area = scroll(hub_widget)
        area.setMaximumHeight(255)
        area.setFixedHeight(min(hub_layout.sizeHint().height(), 255))
        self.navigation.addWidget(area)
        self.navigation.addWidget(button("＋  New hub", self.new_hub, "navNew"))
        self.navigation.addSpacing(17)
        self.navigation.addWidget(label("CIVIC TOOLS", "navLabel"))
        for name, key, handler in (
            ("Home", "home", self.open_home),
            ("Government directory", "directory", self.open_directory),
            ("What changed", "activity", self.open_activity),
            ("Civic diary", "diary", self.open_diary),
            ("My profile", "profile", self.edit_profile),
            ("Privacy", "privacy", self.privacy_settings),
        ):
            if key == "home" and not self.profile:
                continue
            item = button(name, handler)
            item.setCheckable(True)
            item.setChecked(self.view == key)
            self.navigation.addWidget(item)
        self.navigation.addStretch()
        self.theme_switch = button(self.theme_switch_label(), self.toggle_theme, "themeSwitch")
        self.navigation.addWidget(self.theme_switch)
        region = self.profile and self.profile["state"]
        district = self.profile and self.profile["district"]
        district_label = f"{region} · At large" if district == "00" else f"{region}-{district}"
        self.navigation.addWidget(label(district_label if region else "Set up your district in My profile", "navMeta", True))
        self.navigation.addWidget(label("Local workspace", "navMeta"))

    def privacy_settings(self):
        from .privacy_ui import settings
        settings(self)

    def apply_appearance(self):
        colors = apply_theme(QApplication.instance(), self.theme, self.green_mode, mobile=self.mobile)
        logo = QPixmap(64, 64)
        logo.fill(Qt.GlobalColor.transparent)
        painter = QPainter(logo)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(colors["brand_bg"]))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(0, 0, 64, 64, 16, 16)
        painter.setPen(QColor(colors["brand_mark"]))
        painter.setFont(QFont("Noto Serif", 29, QFont.Weight.Bold))
        painter.drawText(logo.rect(), Qt.AlignmentFlag.AlignCenter, "C")
        painter.end()
        self.setWindowIcon(QIcon(logo))

    def select_theme(self, theme):
        with self.store.connect() as db:
            self.store.set_setting("theme", theme, db)
            self.store.set_setting("green_mode", self.green_mode, db)
        self.theme = theme
        cache_phone_theme(self.config, theme, self.green_mode)
        self.apply_appearance()

    def theme_switch_label(self):
        return "Switch to light mode" if self.green_mode == "dark" else "Switch to dark mode"

    def toggle_theme(self):
        self.green_mode = "light" if self.green_mode == "dark" else "dark"
        if self.mobile:
            self.select_theme("green")
        else:
            self.store.set_setting("theme", self.green_mode)
            self.apply_appearance()
            self.theme_switch.setText(self.theme_switch_label())

    def update_feed_status(self):
        last = self.store.get_setting("last_sync")
        if self.mobile:
            report = self.store.get_setting("refresh_report")
            self.feed_status.setText(refresh_summary(report, last) + "  ›")
            self.feed_status.setAccessibleName(self.feed_status.text() + ", view refresh details")
            return
        if self.sync_errors:
            state = "●  Refresh incomplete"
        elif last:
            state = f"●  Synced {display_date(last)}"
        else:
            state = f"●  Snapshot · {display_date(self.store.get_setting('snapshot'))}"
        self.feed_status.setText(state)

    def sync_info(self):
        if self.mobile:
            self.phone_refresh_info()
            return
        info = QMessageBox(self)
        info.setWindowTitle("Official data")
        info.setTextFormat(Qt.TextFormat.PlainText)
        info.setText(f"Bundled snapshot: {display_date(self.store.get_setting('snapshot'))}")
        last = self.store.get_setting("last_sync")
        message = f"Last complete refresh: {display_date(last) if last else 'None yet'}\n\n"
        message += "Bills: GovInfo Bill Status and official bill text • Directory: House Clerk, House.gov, and Senate.gov. Court filings: Foreign Intelligence Surveillance Court."
        if self.sync_errors:
            message += "\n\n" + "\n".join(self.sync_errors)
        info.setInformativeText(message)
        source = info.addButton("Open GovInfo", QMessageBox.ButtonRole.ActionRole)
        info.addButton(QMessageBox.StandardButton.Close)
        info.exec()
        if info.clickedButton() == source:
            safe_open(GPO)

    def phone_refresh_info(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Refresh details")
        dialog.resize(self.size())
        content = box(dialog, (16, 12, 16, 12), 8)
        content.addWidget(label("Refresh details", "heroTitle"))
        status = label("", "strong", True)
        content.addWidget(status)
        details = QTextEdit()
        details.setReadOnly(True)
        details.setAccessibleName("Refresh results by source")
        touch_scroll(details)
        content.addWidget(details, 1)
        actions = QHBoxLayout()
        actions.addWidget(button("Close", dialog.reject))
        def retry_refresh():
            dialog.accept()
            self.start_refresh()
        retry = button("Refresh now", retry_refresh, "primary")
        actions.addWidget(retry)
        content.addLayout(actions)

        def populate():
            report = self.store.get_setting("refresh_report", {})
            last = self.store.get_setting("last_sync")
            status.setText(self.feed_status.text().removesuffix("  ›"))
            lines = [f"Last full refresh: {local_time(last)}",
                     f"Bundled records: {display_date(self.store.get_setting('snapshot'))}"]
            if report.get("failed"):
                lines.append("\nPreviously saved records are still available to read.")
                reasons = {}
                for issue in report["failed"]:
                    source, separator, reason = issue.partition(" — ")
                    reason = explain_failure(reason if separator else issue)
                    reasons.setdefault(reason, []).append(source if separator else "Refresh")
                for reason, sources in reasons.items():
                    lines.extend(["", reason, *sources])
            if report.get("ok"):
                lines.append("\nChecked successfully")
                lines.extend(report["ok"])
                lines.append(f"New legislative actions: {report['new_actions']}")
            message = "\n".join(lines)
            if details.toPlainText() != message:
                details.setPlainText(message)
            retry.setEnabled(self.worker is None)

        populate()
        timer = QTimer(dialog)
        if self.worker:
            timer.timeout.connect(populate)
            timer.start(1000)
        dialog.exec()
        dialog.deleteLater()

    def mobile_back(self):
        if self.drawer.isVisible():
            self.drawer.dismiss()
        elif self.view == "hub" and self.hub_stack.currentIndex() == 1:
            self.hub_stack.setCurrentIndex(0)
        elif self.view == "activity_bill":
            self.open_activity()
        elif self.view != "hub":
            self.open_hub(self.hub_id)
        else:
            return False
        return True

    def keyPressEvent(self, event):
        if self.mobile and event.key() in (Qt.Key.Key_Back, Qt.Key.Key_Escape) and self.mobile_back():
            event.accept()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.mobile and hasattr(self, "drawer") and self.drawer.isVisible():
            self.drawer.fit()

    def start_refresh(self):
        if network.offline.is_set():
            self.feed_status.setText("Offline mode · cached records")
            return
        if self.quitting or self.worker:
            return
        self.worker = RefreshThread(self.store)
        if self.mobile:
            self.refresh_button.setText("Refreshing…")
            self.feed_status.setText("Starting refresh…")
            self.feed_status.setAccessibleName("Starting refresh")
        self.refresh_percent = 0
        self.refresh_bar.setValue(0)
        self.refresh_bar.show()
        self.worker.completion.connect(self.refresh_progress)
        self.worker.progress.connect(self.refresh_message)
        self.worker.result.connect(self.refresh_done)
        self.worker.finished.connect(self.release_worker)
        self.refresh_button.setEnabled(False)
        self.worker.start()

    def refresh_progress(self, done, total):
        self.refresh_percent = done * 100 // total
        self.refresh_bar.setValue(self.refresh_percent)
        self.refresh_bar.setToolTip(f"{done} of {total} sources checked")

    def refresh_message(self, message):
        self.feed_status.setText(f"{self.refresh_percent}% · {message}")
        if self.mobile:
            self.feed_status.setAccessibleName(self.feed_status.text())

    def release_worker(self):
        self.worker.deleteLater()
        self.worker = None
        if self.quitting and not self.office_workers:
            self.finish_quit()

    def refresh_done(self, count, errors):
        if self.quitting:
            return
        self.refresh_bar.hide()
        self.sync_errors = errors
        if self.mobile:
            self.refresh_button.setText("Refresh")
        self.refresh_button.setEnabled(True)
        self.update_feed_status()
        if self.view == "hub":
            self.fill_bills(self.active_bill and self.active_bill["key"])
        elif self.view == "directory":
            self.fill_directory()
        elif self.view == "filings":
            self.open_filings()
        elif self.view == "activity":
            self.open_activity()
        if self.mobile:
            return
        if count:
            message = f"{count} new legislative {'action' if count == 1 else 'actions'}."
            self.statusBar().showMessage(message, 10000)
            if QSystemTrayIcon.supportsMessages():
                self.tray.showMessage("Constituent", message, QSystemTrayIcon.MessageIcon.Information)
            else:
                from shutil import which
                from subprocess import Popen
                if which("notify-send"):
                    Popen(["notify-send", "Constituent", message])
        elif errors:
            self.statusBar().showMessage("Refresh incomplete. The cached records are still available.", 9000)
        else:
            self.statusBar().showMessage("Official records are up to date.", 6500)

    def activate_tray(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore_window()

    def restore_window(self):
        if self.quitting:
            return
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized():
            QTimer.singleShot(0, self.hide_minimized_window)

    def hide_minimized_window(self):
        if not self.mobile and self.isMinimized() and QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()

    def closeEvent(self, event):
        if self.mobile and not self.quitting and self.mobile_back():
            event.ignore()
            return
        if not self.mobile and not self.quitting and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self.hide()
            return
        if self.worker or self.office_workers:
            event.ignore()
            self.request_quit()
            return
        super().closeEvent(event)

    def request_quit(self):
        self.quitting = True
        self.poll.stop()
        if self.worker or self.office_workers:
            self.tray.setToolTip("Constituent is finishing its refresh before quitting")
            self.statusBar().showMessage("Finishing the current refresh before quitting.")
        else:
            self.finish_quit()

    def finish_quit(self):
        self.tray.hide()
        if self.retired:
            if self in self.privacy.retired:
                self.privacy.retired.remove(self)
            self.deleteLater()
        else:
            QApplication.instance().quit()

    def replace_page(self, page, breadcrumb):
        previous = self.deck.currentWidget()
        self.deck.addWidget(page)
        self.deck.setCurrentWidget(page)
        if previous:
            self.deck.removeWidget(previous)
            previous.deleteLater()
        if self.mobile:
            page.layout().setContentsMargins(12, 8, 12, 8)
            page.layout().setSpacing(6)
            for area in page.findChildren(QScrollArea) + page.findChildren(QListWidget):
                touch_scroll(area)
        self.breadcrumb.setText(breadcrumb)
        self.nav()

    def page_header(self, layout, title, subtitle, action=None):
        if self.mobile:
            title_row = QHBoxLayout()
            title_row.addWidget(label(title, "heroTitle", True), 1)
            if action:
                title_row.addWidget(action)
            layout.addLayout(title_row)
            layout.addWidget(label(subtitle, "muted", True))
            return
        hero, content = frame("hero", (22, 15, 22, 15), 4)
        content.addWidget(label(title, "heroTitle", True))
        line = QHBoxLayout()
        line.addWidget(label(subtitle, "muted", True), 1)
        if action and not self.mobile:
            line.addWidget(action)
        content.addLayout(line)
        layout.addWidget(hero)

    def open_hub(self, key, *, initial=None):
        self.hub_id = key
        self.view = "hub"
        self.active_bill = None
        self.hub = initial[0] if initial is not None else next(hub for hub in self.store.hubs() if hub["id"] == key)
        page = QWidget()
        outer = box(page, (21, 17, 21, 19), 14)
        heading = outer
        if self.mobile:
            toolbar = QWidget()
            heading = box(toolbar, gap=10)
            outer.addWidget(toolbar)
        action = None
        if self.hub["id"] == 3:
            action = button("Court filings", self.open_filings)
        elif self.hub["id"] == 2:
            action = button("Public comments", self.open_comments)
        self.page_header(heading, self.hub["name"], self.hub["description"], action)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search titles, summaries, and bill text")
        if self.mobile:
            self.search.setPlaceholderText("Search bills")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda: self.fill_bills())
        bar.addWidget(self.search, 1)
        self.status_filter = QComboBox()
        self.status_filter.addItems(["All statuses", *STATUSES])
        self.status_filter.setMinimumWidth(150)
        self.status_filter.currentIndexChanged.connect(lambda: self.fill_bills())
        if not self.mobile:
            bar.addWidget(self.status_filter)
            bar.addWidget(button("Status guide", self.status_guide, "link"))
        heading.addLayout(bar)
        if self.mobile:
            filters = QWidget()
            filter_layout = box(filters, gap=2)
            filter_layout.addWidget(self.status_filter)
            filter_layout.addWidget(button("Bill status guide", self.status_guide, "link"))
            toggle = QPushButton("Filters")
            toggle.setCheckable(True)
            toggle.toggled.connect(filters.setVisible)
            bar.addWidget(toggle)
            heading.addWidget(filters)
            filters.hide()
        options = QHBoxLayout()
        self.latest_text = QCheckBox("Latest published text only")
        self.latest_text.toggled.connect(lambda: self.fill_bills())
        options.addWidget(self.latest_text)
        options.addStretch()
        options.addWidget(button("Edit hub", lambda: self.hub_dialog(self.hub), "link"))
        if self.mobile:
            filter_layout.addLayout(options)
        else:
            heading.addLayout(options)
        left, left_layout = frame("panel", (9, 13, 9, 8), 9)
        if not self.mobile:
            left.setMinimumWidth(300)
            left.setMaximumWidth(359)
        row = QHBoxLayout()
        row.setContentsMargins(5, 0, 5, 0)
        row.addWidget(label("BILLS", "eyebrow"))
        row.addStretch()
        self.count_label = label("", "smallMuted")
        row.addWidget(self.count_label)
        left_layout.addLayout(row)
        self.results = BillList() if self.mobile else QListWidget()
        self.results.setSpacing(3)
        if self.mobile:
            self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.results.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.results.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        if self.mobile:
            self.results.chosen.connect(self.select_bill)
        else:
            self.results.currentItemChanged.connect(self.select_bill)
        left_layout.addWidget(self.results, 1)
        right, self.detail = frame("panel", (0, 0, 0, 0), 0)
        if self.mobile:
            self.hub_stack = QStackedWidget()
            self.hub_stack.addWidget(left)
            self.hub_stack.addWidget(right)
            self.hub_stack.currentChanged.connect(lambda index: toolbar.setVisible(index == 0))
            outer.addWidget(self.hub_stack, 1)
        else:
            body = QHBoxLayout()
            body.setSpacing(12)
            body.addWidget(left, 3)
            body.addWidget(right, 6)
            outer.addLayout(body, 1)
        self.replace_page(page, f"Legislation hubs  /  {self.hub['name']}")
        self.fill_bills(preloaded=initial[1] if initial is not None else None)

    def fill_bills(self, keep=None, *, preloaded=None):
        status = self.status_filter.currentText() if self.status_filter.currentIndex() else ""
        self.visible_bills = preloaded if preloaded is not None else self.store.bills(self.hub["phrases"], self.search.text(), status,
                                              latest_only=self.latest_text.isChecked())
        congress = current_congress()
        self.visible_bills.sort(key=lambda bill: bill["congress"] != congress)
        self.results.blockSignals(True)
        self.results.clear()
        self.count_label.setText(f"{len(self.visible_bills)} {'match' if len(self.visible_bills) == 1 else 'matches'}")
        index = 0
        for row, bill in enumerate(self.visible_bills):
            if bill["key"] == keep:
                index = row
            card = self.bill_card(bill)
            item = QListWidgetItem()
            size = card.sizeHint()
            if self.mobile:
                size.setWidth(0)  # Let the viewport control every card’s width.
            item.setSizeHint(size)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{bill['bill_id']} {bill['title']} {bill['status']}")
            self.results.addItem(item)
            self.results.setItemWidget(item, card)
        self.results.blockSignals(False)
        if self.mobile and not self.visible_bills:
            item = QListWidgetItem("No matching bills. Try another search or filter.")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.results.addItem(item)
            self.hub_stack.setCurrentIndex(0)
        if self.visible_bills:
            if not self.mobile or (keep and self.hub_stack.currentIndex() == 1):
                self.results.setCurrentRow(index)
                if self.mobile:
                    self.select_bill(self.results.currentItem())
        else:
            self.active_bill = None
            self.clear_detail()
            area, layout = plain_scroll((24, 25, 24, 24))
            layout.addWidget(label("No matching bills", "sectionTitle"))
            layout.addWidget(label("Try a different search or status filter.", "muted", True))
            layout.addStretch()
            self.detail.addWidget(area)

    def bill_card(self, bill):
        card = QWidget()
        if self.mobile:
            card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        content = box(card, (10, 8, 10, 8), 6)
        row = QHBoxLayout()
        row.addWidget(label(bill["bill_id"] + ("   •  New" if bill["unread"] else ""), "eyebrow"))
        row.addStretch()
        row.addWidget(badge(bill["status"]))
        content.addLayout(row)
        name = bill["title"]
        if len(name) > 98:
            name = name[:95].rstrip() + "…"
        title = label(name, "strong", True)
        title.setMinimumHeight(36)
        title.setMaximumHeight(42)
        content.addWidget(title)
        if bill["sponsors"]:
            sponsor = bill["sponsors"][0]["name"]
            sponsor = label(sponsor, "smallMuted", self.mobile)
            sponsor.setToolTip(" · ".join(bill["committees"]))
            content.addWidget(sponsor)
        row = QHBoxLayout()
        row.addWidget(label(display_date(bill["date"]), "smallMuted"))
        row.addStretch()
        row.addWidget(label(f"{bill['congress']}th Congress", "smallMuted"))
        content.addLayout(row)
        return card

    def clear_detail(self):
        while self.detail.count():
            widget = self.detail.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()

    def select_bill(self, current, previous=None):
        if current is None or not self.visible_bills:
            return
        bill = self.visible_bills[self.results.row(current)]
        if bill["unread"]:
            self.store.mark_read(bill["key"])
            bill["unread"] = False
            self.results.setItemWidget(current, self.bill_card(bill))
        self.render_bill(bill, self.hub["phrases"], self.search.text(), self.latest_text.isChecked())
        if self.mobile:
            self.hub_stack.setCurrentIndex(1)

    def render_bill(self, bill, phrases="", search="", latest_only=False):
        self.active_bill = bill
        self.clear_detail()
        area, layout = plain_scroll((21, 16, 21, 20), 11)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.detail.addWidget(area)
        if self.mobile:
            touch_scroll(area)
            layout.setContentsMargins(12, 8, 12, 12)
        if self.mobile and self.view == "hub":
            layout.addWidget(button("← Back to bills", lambda: self.hub_stack.setCurrentIndex(0), "link"))
        header = QHBoxLayout()
        congress_label = "Congress" if self.mobile else "CONGRESS"
        header.addWidget(label(f"{bill['bill_id']}   /   {bill['congress']}th {congress_label}", "eyebrow", self.mobile))
        header.addStretch()
        header.addWidget(badge(bill["status"]))
        layout.addLayout(header)
        layout.addWidget(label(bill["title"], "billTitle", True))
        stage = bill_stage(bill["actions"], bill["kind"], bill["status"] == "Enacted")
        layout.addWidget(label(stage.label, "strong", True))
        layout.addWidget(button("What does this status mean?", self.status_guide, "link"))
        substitutes = bill.get("substitutes", [])
        if substitutes:
            layout.addWidget(label("Chamber amendment · " + " / ".join(substitutes), "eyebrow", True))
        if bill["sponsors"]:
            layout.addWidget(label(bill["sponsors"][0]["name"], "muted", True))
        if bill["committees"]:
            layout.addWidget(label(" · ".join(bill["committees"]), "smallMuted", True))
        layout.addSpacing(4)
        row = QHBoxLayout()
        row.addWidget(button("Oppose", lambda: self.advocate(bill, "oppose"), "primary"))
        row.addWidget(button("Support", lambda: self.advocate(bill, "support")))
        watched = self.store.is_watched(bill["key"])
        watch = QPushButton("Watching" if watched else "Watch bill")
        watch.setCheckable(True)
        watch.setChecked(watched)
        def set_watch(checked):
            self.store.set_watched(bill["key"], checked)
            watch.setText("Watching" if checked else "Watch bill")
        watch.toggled.connect(set_watch)
        if not self.mobile:
            row.addWidget(watch)
            row.addStretch()
        official = button("Congress.gov ↗", lambda: safe_open(bill["source"]), "link") if bill["source"] else None
        if official and not self.mobile:
            row.addWidget(official)
        layout.addLayout(row)
        if self.mobile:
            links = QHBoxLayout()
            links.addWidget(watch)
            if official:
                links.addWidget(official)
            layout.addLayout(links)
        latest, latest_layout = frame("hero", (12, 10, 12, 10), 3)
        latest_layout.addWidget(label(f"LATEST ACTION   ·   {display_date(bill['date'])}", "eyebrow"))
        latest_layout.addWidget(label(bill["latest"] or "No action published.", "", True))
        layout.addWidget(latest)

        tabs = QTabWidget()
        if self.mobile:
            tabs.tabBar().setUsesScrollButtons(True)
            tabs.tabBar().setExpanding(False)
        layout.addWidget(tabs, 1)
        summary = QWidget()
        summary_layout = box(summary, (0, 11, 0, 0), 8)
        summary_layout.addWidget(label("Official summary", "sectionTitle"))
        summary_layout.addWidget(label(bill["summary"] or "Congress has yet to publish a summary for this measure.", "", True))
        match = self.store.text_match(bill["key"], phrases, search, latest_only=latest_only)
        if match:
            package, passage, source, published, is_latest = match
            summary_layout.addWidget(rule())
            heading = "Matching bill text" if is_latest else "Match in earlier bill text"
            summary_layout.addWidget(label(heading, "sectionTitle"))
            if published:
                summary_layout.addWidget(label(display_date(published), "eyebrow"))
            quote = label(passage, "", True)
            quote.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            summary_layout.addWidget(quote)
            summary_layout.addWidget(
                button(f"GovInfo · {package} ↗", lambda: safe_open(source), "link"),
                alignment=Qt.AlignmentFlag.AlignLeft,
            )
        summary_layout.addStretch()
        tabs.addTab(summary, "Summary")

        timeline = QWidget()
        timeline_layout = box(timeline, (0, 10, 0, 0), 10)
        if not bill["actions"]:
            timeline_layout.addWidget(label("No actions published.", "muted"))
        for action in bill["actions"]:
            heading = display_date(action["date"])
            event = EVENT_LABELS.get(action_kind(action))
            if event:
                heading += " · " + event
            timeline_layout.addWidget(label(heading, "eyebrow"))
            timeline_layout.addWidget(label(action["text"], "", True))
            for name, url in action["links"]:
                if url:
                    timeline_layout.addWidget(button(f"{name or 'Official record'} ↗", lambda _, target=url: safe_open(target), "link"),
                                              alignment=Qt.AlignmentFlag.AlignLeft)
            timeline_layout.addWidget(rule())
        timeline_layout.addStretch()
        tabs.addTab(timeline, f"Actions ({len(bill['actions'])})")

        people = QWidget()
        people_layout = box(people, (0, 10, 0, 0), 7)
        for heading, records in (("Sponsors", bill["sponsors"]), ("Cosponsors", bill["cosponsors"])):
            people_layout.addWidget(label(f"{heading} ({len(records)})", "sectionTitle"))
            if not records:
                people_layout.addWidget(label("None listed.", "muted"))
            for person in records:
                withdrawn = person.get("withdrawn")
                people_layout.addWidget(label(person["name"] + (" · Withdrawn" if withdrawn else ""), "", True))
        people_layout.addStretch()
        tabs.addTab(people, "Sponsors")
        stack = tabs.findChild(QStackedWidget)
        def fit_tab():
            current = tabs.currentWidget()
            if current and stack:
                for index in range(stack.count()):
                    child = stack.widget(index)
                    child.setSizePolicy(child.sizePolicy().horizontalPolicy(),
                                        QSizePolicy.Policy.Ignored if child is not current
                                        else QSizePolicy.Policy.Preferred)
                tabs.updateGeometry()
        tabs.currentChanged.connect(lambda _: fit_tab())
        fit_tab()

    def status_guide(self):
        from .legislation import STATUS_GUIDE
        dialog = QDialog(self)
        dialog.setWindowTitle("Bill status guide")
        if self.mobile:
            dialog.resize(self.size())
        else:
            dialog.resize(500, 500)
        outer = box(dialog, (16, 12, 16, 12))
        outer.addWidget(label("Bill status guide", "heroTitle"))
        area, content = plain_scroll(gap=8)
        for term, meaning in STATUS_GUIDE.items():
            content.addWidget(label(term, "strong"))
            content.addWidget(label(meaning, "muted", True))
        outer.addWidget(touch_scroll(area) if self.mobile else area)
        outer.addWidget(button("Close", dialog.accept))
        dialog.exec()

    def open_filings(self):
        self.view = "filings"
        page = QWidget()
        layout = box(page, (21, 17, 21, 19), 14)
        self.page_header(layout, "FISA Court filings", "Recent public filings from the court’s official index",
                         button("Back to bills", lambda: self.open_hub(self.hub_id)))
        panel, content = frame("panel", (16, 12, 16, 12))
        area, filings = plain_scroll((0, 3, 10, 3), 8)
        content.addWidget(area, 1)
        filings.addWidget(button("Open court index ↗", lambda: safe_open(FISC_OPINIONS), "link"),
                          alignment=Qt.AlignmentFlag.AlignLeft)
        if not self.store.get_setting("court_filings"):
            filings.addWidget(label("Refresh to retrieve the court’s public filings.", "muted"))
        for filing in self.store.get_setting("court_filings", []):
            date_text = f"Posted {display_date(filing.get('posted', ''))}  ·  Filed {display_date(filing.get('filed', ''))}"
            filings.addWidget(rule())
            filings.addWidget(label(date_text, "eyebrow"))
            filings.addWidget(label(filing["title"], "strong", True))
            filings.addWidget(button("Official filing ↗", lambda _, url=filing["url"]: safe_open(url), "link"),
                              alignment=Qt.AlignmentFlag.AlignLeft)
        filings.addWidget(rule())
        filings.addWidget(label("Declassified opinions", "sectionTitle"))
        for posted, title, url in AGENCY_OPINIONS:
            filings.addWidget(label(f"ODNI · {display_date(posted)}", "eyebrow"))
            filings.addWidget(label(title, "strong", True))
            filings.addWidget(button("Official release ↗", lambda _, target=url: safe_open(target), "link"),
                              alignment=Qt.AlignmentFlag.AlignLeft)
        filings.addStretch()
        layout.addWidget(panel, 1)
        self.replace_page(page, "FISA Court Rulings  /  Public filings")

    def open_comments(self):
        self.view = "comments"
        page = QWidget()
        layout = box(page, (21, 17, 21, 19), 14)
        self.page_header(layout, "Public comments", "U.S. Copyright Office rulemaking",
                         button("Back to bills", lambda: self.open_hub(self.hub_id)))
        panel, content = frame("panel")
        content.addWidget(label(RULEMAKING["title"], "sectionTitle", True))
        content.addWidget(label(RULEMAKING["docket"], "muted", True))
        next_round = comment_window()
        content.addWidget(label(
            f"Next deadline · {display_date(next_round[1])}" if next_round else "Comment rounds closed",
            "eyebrow",
        ))
        for description, deadline in RULEMAKING["rounds"]:
            content.addWidget(label(f"{display_date(deadline)} · {description}", "", True))
        content.addWidget(button("How to submit comments ↗", lambda: safe_open(RULEMAKING["submit"]), "primary"),
                          alignment=Qt.AlignmentFlag.AlignLeft)
        for title, key in (("Regulations.gov docket ↗", "docket_url"), ("Federal Register notice ↗", "notice")):
            content.addWidget(button(title, lambda _, url=RULEMAKING[key]: safe_open(url), "link"),
                              alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(panel)
        layout.addStretch()
        if self.mobile:
            wrapper = QWidget()
            box(wrapper).addWidget(scroll(page))
            page = wrapper
        self.replace_page(page, "DMCA Bullshit  /  Public comments")

    def open_activity(self):
        self.view = "activity"
        page = QWidget()
        layout = box(page, (21, 17, 21, 19), 14)
        self.page_header(layout, "What changed", "New official actions and your watched bills")
        panel, content = frame("panel")
        area, entries = plain_scroll(gap=8)
        content.addWidget(area)
        entries.addWidget(label("Watching", "sectionTitle"))
        watched = self.store.watched_bills()
        if not watched:
            entries.addWidget(label("Choose Watch bill on a bill to keep it here.", "muted", True))
        for bill in watched:
            entries.addWidget(button(f'{bill["bill_id"]} · {bill["title"][:31 if self.mobile else 85]}',
                                     lambda _, key=bill["key"]: self.open_activity_bill(key), "link"),
                              alignment=Qt.AlignmentFlag.AlignLeft)
        entries.addWidget(rule())
        entries.addWidget(label("New actions", "sectionTitle"))
        activity = self.store.recent_activity()
        if not activity:
            entries.addWidget(label("New actions will appear after a refresh finds them.", "muted", True))
        for entry in activity:
            bill = json.loads(entry["data"])
            entries.addWidget(button(f'{bill["bill_id"]} · {bill["title"][:31 if self.mobile else 85]}',
                                     lambda _, key=entry["bill_key"]: self.open_activity_bill(key), "link"),
                              alignment=Qt.AlignmentFlag.AlignLeft)
            entries.addWidget(label(display_date(entry["date"]), "eyebrow"))
            entries.addWidget(label(entry["text"], "", True))
            entries.addWidget(rule())
        entries.addStretch()
        layout.addWidget(panel, 1)
        self.replace_page(page, "What changed")

    def open_activity_bill(self, key):
        bill = self.store.get_bill(key)
        if not bill:
            return
        self.view = "activity_bill"
        self.store.mark_read(key)
        page = QWidget()
        outer = box(page, (21, 17, 21, 19), 12)
        outer.addWidget(button("← What changed", self.open_activity, "link"),
                        alignment=Qt.AlignmentFlag.AlignLeft)
        panel, self.detail = frame("panel", (0, 0, 0, 0))
        outer.addWidget(panel, 1)
        self.replace_page(page, bill["bill_id"])
        self.render_bill(bill)

    def new_hub(self):
        self.hub_dialog()

    def hub_dialog(self, hub=None):
        heading = "Edit hub" if hub else "New hub"
        if self.mobile:
            dialog, content = phone_dialog(self, heading)
        else:
            dialog = QDialog(self)
            dialog.setWindowTitle(heading)
            dialog.setMinimumWidth(460)
            content = box(dialog, (22, 19, 22, 19))
        content.addWidget(label(heading, "sectionTitle"))
        name = QLineEdit(hub["name"] if hub else "")
        terms = QLineEdit(hub["phrases"] if hub else "")
        terms.setPlaceholderText("e.g. right to repair, digital ownership")
        form = QFormLayout()
        if self.mobile:
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.addRow("Hub name", name)
        form.addRow("Keywords", terms)
        content.addLayout(form)
        content.addWidget(label("Use commas between phrases. A bill matches when it contains any phrase.", "muted", True))
        error = label("", "muted", True)
        content.addWidget(error)
        def save():
            try:
                saved_id = self.store.add_hub(name.text(), terms.text(), hub["id"] if hub else None)
            except sqlite3.IntegrityError:
                error.setText("A hub already uses that name.")
            except ValueError as exc:
                error.setText(str(exc))
            else:
                dialog.accept()
                self.open_hub(saved_id)
        save_button = button("Save hub" if hub else "Create hub", save, "primary")
        save_button.setDefault(True)
        content.addWidget(save_button, alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def edit_profile(self, *, draft_only=False):
        profile = self.profile or {}
        if self.mobile:
            dialog, content = phone_dialog(self, "My profile")
        else:
            dialog = QDialog(self)
            dialog.setWindowTitle("My profile")
            dialog.setMinimumWidth(525)
            content = box(dialog, (22, 19, 22, 19), 12)
        content.addWidget(label("My profile", "sectionTitle"))
        content.addWidget(label("These details are used for this draft only." if draft_only else "State and ZIP are enough to look up possible House districts on this device. Add a mailing address only if you want to save it for letters or a precise lookup.", "muted", True))
        form = QFormLayout()
        if self.mobile:
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        name = QLineEdit(profile.get("name", ""))
        address = QTextEdit()
        address.setPlainText(profile.get("address", ""))
        address.setAcceptRichText(False)
        address.setPlaceholderText("Street address, city, state, and ZIP")
        address.setFixedHeight(92)
        state = QComboBox()
        state.addItem("Select your state or territory", "")
        for short in sorted(STATES):
            state.addItem(short, short)
        zipcode = QLineEdit(profile.get("zip", ""))
        zipcode.setMaxLength(5)
        hint = label("", "muted", True)
        district = QComboBox()
        def districts():
            candidates = home.district_candidates(state.currentData() or "", zipcode.text())
            if len(zipcode.text()) == 5:
                hint.setText("This ZIP overlaps multiple House districts. Choose yours or leave it unset." if len(candidates)>1
                             else "Matched a district in the bundled 119th Congress map." if candidates
                             else "No local match for this state and ZIP. You can choose a district manually.")
            else:
                hint.clear()
            district.clear()
            district.addItem("Select a congressional district", "")
            for member in self.store.members(state.currentData()) if state.currentData() else []:
                if member["chamber"] == "House":
                    number = member["district"]
                    if candidates and number not in candidates:
                        continue
                    title = "At large" if number == "00" else f"District {int(number)}"
                    district.addItem(f"{title} · {member['name']}", number)
            if district.count() == 2 and (len(candidates) == 1 or district.itemData(1) == "00"):
                district.setCurrentIndex(1)
        zipcode.textChanged.connect(lambda _: districts())
        state.currentIndexChanged.connect(lambda _: districts())
        state.setCurrentIndex(max(0, state.findData(profile.get("state"))))
        districts()
        if profile.get("district"):
            district.setCurrentIndex(max(0, district.findData(profile["district"])))
        form.addRow("State", state)
        form.addRow("ZIP code", zipcode)
        form.addRow(hint)
        form.addRow("Name (optional)", name)
        form.addRow("Address (optional)", address)
        form.addRow("House district", district)
        content.addLayout(form)
        content.addWidget(button("Find your district on House.gov ↗", lambda: safe_open(HOUSE_LOOKUP), "link"))
        error = label("", "muted", True)
        content.addWidget(error)

        selected = {}
        def save():
            if not state.currentData() or (zipcode.text() and not (len(zipcode.text()) == 5 and zipcode.text().isascii() and zipcode.text().isdigit())):
                error.setText("Choose a state and enter a five-digit ZIP, or leave ZIP blank.")
                return
            selected.update(name=name.text().strip(), address=address.toPlainText().strip(),
                            state=state.currentData(), zip=zipcode.text(), district=district.currentData())
            if not draft_only:
                self.profile = selected
                self.home_result = None
                self.store.set_setting("profile", self.profile)
                self.store.set_setting("home_offices", {})
            dialog.accept()
        save_button = button("Use for this draft" if draft_only else "Save profile", save, "primary")
        save_button.setDefault(True)
        content.addWidget(save_button, alignment=Qt.AlignmentFlag.AlignRight)
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            name.setText("")
            address.clear()
            state.setCurrentIndex(0)
            zipcode.setText("")
            district.clear()
            dialog.deleteLater()
        if accepted:
            self.nav()
            if self.view == "home":
                self.open_home()
            elif self.view == "directory":
                self.fill_directory()
        return selected if accepted else None

    def advocate(self, bill, stance):
        profile = self.profile or self.edit_profile(draft_only=True)
        if not profile:
            return
        offices = self.store.representatives(profile)
        stage = bill_stage(bill["actions"], bill["kind"], bill["status"] == "Enacted")
        offices.sort(key=lambda office: (
            office["chamber"] != stage.chamber, not bool(office.get("form") or office.get("email"))
        ))
        if not offices:
            QMessageBox.information(self, "No offices found", "Check your state and district in My profile.")
            return
        if self.mobile:
            dialog, content = phone_dialog(self, f"{stance.title()} {bill['bill_id']}")
        else:
            dialog = QDialog(self)
            dialog.setWindowTitle(f"{stance.title()} {bill['bill_id']}")
            dialog.setMinimumWidth(600)
            content = box(dialog, (22, 18, 22, 18), 10)
        content.addWidget(label(f"{stance.title()} {bill['bill_id']}", "sectionTitle"))
        content.addWidget(label(stage.label, "muted", True))
        office_picker = QComboBox()
        for office in offices:
            office_picker.addItem(f"{office['name']} · U.S. {office['chamber']}", office)
        content.addWidget(office_picker)
        votes_area = QComboBox()
        votes_area.setVisible(False)
        content.addWidget(votes_area)
        vote_link = button("Official roll call ↗", lambda: safe_open(votes_area.currentData()), "link")
        vote_link.setVisible(False)
        content.addWidget(vote_link, alignment=Qt.AlignmentFlag.AlignLeft)
        contacts, roll_calls = {}, []
        subject_label = label("", "strong", True)
        content.addWidget(subject_label)
        preview = DraftEdit(self.copy_private)
        preview.setMinimumHeight(145 if self.mobile else 240)
        content.addWidget(preview)
        footer = QVBoxLayout() if self.mobile else QHBoxLayout()
        content.addLayout(footer)
        note = label("", "muted", True)
        content.addWidget(note)
        action = button("", lambda: handoff(), "primary")
        footer.addWidget(action)
        copy = button("Copy letter", lambda: handoff(copy_only=True))
        footer.addWidget(copy)
        copy_subject = button("Copy subject", lambda: self.copy_private(subject_label.text()))
        footer.addWidget(copy_subject)
        footer.addStretch()
        office_picker.currentIndexChanged.connect(lambda _: show_letter())

        def update_office():
            office = office_picker.currentData()
            form = contacts.get(office["id"]) or office["form"]
            target = network.https_host(form or office["site"])
            action.setText("Open email draft" if office["email"] else
                           f"Copy & open {target}" if target else "Copy letter")
            votes_area.clear()
            for official, vote, day, kind, url in roll_calls:
                if official == office["id"]:
                    votes_area.addItem(f"{vote} · {kind} · {display_date(day)}", url)
            votes_area.setVisible(votes_area.count() > 0)
            vote_link.setVisible(votes_area.count() > 0)

        def show_letter():
            office = office_picker.currentData()
            try:
                subject, body = letter(self.templates, bill, office, profile, stance)
            except (ValueError, OSError, UnicodeError) as error:
                subject_label.clear()
                preview.clear()
                note.setText(str(error))
                action.setEnabled(False)
                copy.setEnabled(False)
                copy_subject.setEnabled(False)
                return
            subject_label.setText(subject)
            preview.setPlainText(body)
            copy.setEnabled(True)
            copy_subject.setEnabled(True)
            action.setEnabled(bool(office["email"] or office["form"] or office["site"]))
            update_office()
            note.setText("Edit the letter here, including any name or address for this draft.")

        def handoff(copy_only=False):
            office = office_picker.currentData()
            subject, body = subject_label.text(), preview.toPlainText()
            if not body.strip():
                note.setText("Enter a message before preparing the letter.")
                return
            if copy_only or not office["email"]:
                self.copy_private(body)
                if copy_only:
                    outcome = "Copied"
                elif safe_open(contacts.get(office["id"]) or office["form"] or office["site"]):
                    outcome = "Contact opened"
                else:
                    outcome = "Copied"
                    note.setText("Copied the letter. The default browser could not open the office page.")
                    self.record_handoff(bill, office, stance, outcome)
                    return
            else:
                if not QDesktopServices.openUrl(QUrl(mailto(office["email"], subject, body))):
                    note.setText("Could not open a mail client. Copy the letter to continue.")
                    return
                outcome = "Draft opened"
            self.record_handoff(bill, office, stance, outcome)
            note.setText(f"{outcome} for {office['name']}. " + ("Recorded in your civic diary." if self.store.get_setting("record_diary", False) else "Diary recording is off."))
        def display_contacts(forms):
            contacts.update(forms)
            update_office()

        def display_votes(votes):
            roll_calls.extend(votes)
            update_office()

        def lookup_selected(kind, control):
            office = office_picker.currentData()
            if network.offline.is_set():
                return
            control.setEnabled(False)
            task = Task(self, lambda _: (bill_votes(self.store, bill, [office]) if kind == "votes"
                                        else {office["id"]: official_contact(self.store, office)}))
            def done(value):
                if dialog is not None and dialog.isVisible():
                    (display_votes if kind == "votes" else display_contacts)(value)
                    note.setText("Lookup complete." if value else "No matching record found.")
                    control.setEnabled(True)
            task.result.connect(done, Qt.ConnectionType.QueuedConnection)
            task.error.connect(lambda _: done([] if kind == "votes" else {}), Qt.ConnectionType.QueuedConnection)
            self.start_task(task)

        for title, kind in (("Find selected office contact online", "office"), ("Look up this bill’s roll calls online", "votes")):
            control = QPushButton(title)
            control.clicked.connect(lambda _, k=kind, c=control: lookup_selected(k, c))
            control.setEnabled(not network.offline.is_set())
            content.addWidget(control)
        try:
            show_letter()
            dialog.exec()
        finally:
            preview.clear()
            dialog.deleteLater()
            # A pending lookup can outlive both the dialog and its draft.
            dialog = profile = None

    def record_handoff(self, bill, office, stance, outcome):
        if self.store.get_setting("record_diary", False):
            self.store.log(bill["bill_id"], office["name"], stance, outcome)

    def copy_private(self, text):
        from .clipboard import copy
        copy(text)

    def start_task(self, task):
        self.office_workers.add(task)
        def finished():
            self.office_workers.discard(task)
            task.deleteLater()
            if self.quitting and not self.worker and not self.office_workers:
                self.finish_quit()
        task.finished.connect(finished, Qt.ConnectionType.QueuedConnection)
        task.start()

    def open_home(self, level=None):
        if not self.profile:
            return
        if level in ("Federal", "State", "Local"):
            self.home_level = level
        self.view = "home"
        state = self.profile["state"]
        zipcode = self.profile.get("zip", "")
        page = QWidget()
        layout = box(page, (21, 17, 21, 19))
        self.page_header(layout, "Home", "Your public offices · " + " ".join(filter(None, [state, zipcode])))
        tabs = box(horizontal=True, gap=5)
        for name in ("Federal", "State", "Local"):
            tab = button(name, lambda _, n=name: self.open_home(n), "primary" if name == self.home_level else "")
            tab.setCheckable(True)
            tab.setChecked(name == self.home_level)
            tabs.addWidget(tab, 1)
        layout.addLayout(tabs)
        area, rows = plain_scroll((2, 4, 2, 6), 9)
        layout.addWidget(area)
        rows.addWidget(label("Who to contact", "strong"))
        guides = {
            "Federal": "For a bill in Congress, contact your U.S. representative or either U.S. senator. Their offices can also help with a federal agency, such as Social Security or Veterans Affairs.",
            "State": "For state laws, the state budget, or help reaching a state agency, contact a legislator for your state district.",
            "Local": "For a pothole or trash pickup, start with local public works. For local ordinances or zoning, contact your city or town council. For county services or the county budget, start with the county office.",
        }
        rows.addWidget(label(guides[self.home_level], "muted", True))
        if self.home_level == "Federal":
            members = self.store.representatives(self.profile)
            for member in sorted(members, key=lambda m: m["chamber"] != "House"):
                card = self.home_office(rows, home.federal_office(member))
                card.addWidget(button("Office details", lambda _, m=member: self.show_member(m)))
            if not any(m["chamber"] == "House" for m in members):
                rows.addWidget(label("No House office matches the district in your profile.", "muted", True))
                rows.addWidget(button("Review profile district", self.edit_profile))
        else:
            self.home_jurisdictions(rows, state, zipcode)
        rows.addStretch()
        self.replace_page(page, "Civic tools  /  Home")

    def home_office(self, rows, person):
        card, contents = frame("panel", (12, 10, 12, 10), 4)
        rows.addWidget(card)
        contents.addWidget(label(home.office_role(person, self.profile["state"]), "strong", True))
        contents.addWidget(label(person["name"], "sectionTitle", True))
        channels = person.get("channels")
        if channels is None:
            channels = [(home.contact_action(value)[0], value) for value in person.get("contact", [])]
        for title, value in channels:
            _, target = home.contact_action(value)
            if target:
                self.home_link(contents, title, value, target)
            else:
                contents.addWidget(label(f"{title} · {value}", "muted", True))
        site_label = "Office website"
        if "form" in person and not person["form"] and not any(title == "Email" for title, _ in channels):
            site_label = "Contact via office website"
        for title, key in (("Contact form", "form"), (site_label, "url")):
            host = network.https_host(person.get(key))
            if host:
                self.home_link(contents, title, host, person[key])
        if not channels and not any(network.https_host(person.get(k)) for k in ("url", "form")):
            contents.addWidget(label("Contact details are unavailable in this roster.", "muted", True))

        return contents

    def home_link(self, rows, title, value, target):
        # Allow long office addresses to wrap on a phone without changing the link.
        text = escape(value).replace("@", "@&#8203;").replace(".", ".&#8203;")
        link = QLabel(f'<a href="{escape(target, quote=True)}">{escape(title)} · {text}</a>')
        link.setTextFormat(Qt.TextFormat.RichText)
        link.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        link.setOpenExternalLinks(False)
        link.setAccessibleName(f"{title} · {value}")
        link.setWordWrap(True)
        link.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if self.mobile:
            link.setMinimumHeight(44)
        link.linkActivated.connect(lambda _: QDesktopServices.openUrl(QUrl(target)))
        rows.addWidget(link)

    def home_jurisdictions(self, rows, state, zipcode):
        result = self.home_result or self.store.get_setting("home_offices", {})
        exact = result.get("data", {}) if result.get("address", [None, None])[1] == state else {}
        kinds = ("sldu", "sldl") if self.home_level == "State" else ("place", "county")
        sections = [s for s in exact.get("sections", []) if home.section_kind(s) in kinds]
        if sections:
            rows.addWidget(label(f"Address match · {exact['matched']} · {exact['date']}", "smallMuted", True))
            if exact.get("warning"):
                rows.addWidget(label(exact["warning"], "muted", True))
            for section in sections:
                self.home_section(rows, section)
        else:
            sections = list(home.nearby_offices(state, zipcode)) if zipcode else []
            sections = [s for s in sections if s["kind"] in kinds]
            if sections:
                rows.addWidget(label("Possible matches for ZIP " + zipcode, "strong", True))
                vintage = "2022 state district maps" if self.home_level == "State" else "2020 Census boundaries"
                rows.addWidget(label(f"A ZIP can cross boundaries. Check your jurisdiction. Based on {vintage}.", "smallMuted", True))
            else:
                rows.addWidget(label("No bundled jurisdiction matches this ZIP. Review your profile or use an address for a closer match.", "muted", True))
            titles = {"sldu": "State senate district", "sldl": "State house district",
                      "place": "City or town", "county": "County or equivalent"}
            if state in {"DC", "NE"}:
                titles["sldu"] = titles["sldl"] = "Legislative district"
            for kind in kinds:
                choices = [s for s in sections if s["kind"] == kind]
                if not choices:
                    continue
                rows.addWidget(label(titles[kind], "strong"))
                if len(choices) == 1:
                    self.home_section(rows, choices[0])
                else:
                    self.home_picker(rows, choices, titles[kind])
        lookup = button("Looking up offices…" if self.home_pending else "Match a street address…", self.lookup_home)
        lookup.setEnabled(not self.home_pending and not network.offline.is_set())
        rows.addWidget(lookup)

    def home_picker(self, rows, choices, title):
        picker = QComboBox()
        picker.setAccessibleName(title)
        picker.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        picker.setPlaceholderText("Choose your jurisdiction")
        picker.addItems([s["title"] for s in choices])
        picker.setCurrentIndex(-1)
        rows.addWidget(picker)
        container = QWidget()
        container_rows = box(container)
        rows.addWidget(container)

        def select(index):
            while container_rows.count():
                old = container_rows.takeAt(0).widget()
                old.hide()
                old.deleteLater()
            if index >= 0:
                self.home_section(container_rows, choices[index])

        picker.currentIndexChanged.connect(select)

    def home_section(self, rows, section):
        rows.addWidget(label(section["title"], "sectionTitle", True))
        if section.get("note"):
            rows.addWidget(label(section["note"], "smallMuted", True))
        site = section.get("url")
        if network.https_host(site):
            self.home_link(rows, "Public directory", network.https_host(site), site)
        people = section["people"]
        if not people:
            rows.addWidget(label("No officeholder listed in this roster. Check the public directory for current contacts.", "muted", True))
        for person in people:
            if not person.get("district"):
                self.home_office(rows, person)
        others = [p for p in people if p.get("district")]
        if others:
            more = QPushButton("Browse ward or district offices")
            more.setCheckable(True)
            rows.addWidget(more)
            panel = QWidget()
            contents = box(panel)
            rows.addWidget(panel)
            panel.hide()
            def expand(checked):
                if checked and not contents.count():
                    contents.addWidget(label("Check your ward or district in the public directory.", "muted", True))
                    for person in others:
                        self.home_office(contents, person)
                panel.setVisible(checked)
            more.toggled.connect(expand)

    def lookup_home(self):
        if self.home_pending or not self.profile or network.offline.is_set():
            return
        saved = self.profile
        profile = dict(saved)
        from .privacy_ui import privacy_form
        dialog, content = privacy_form(self, "Precise address lookup", self.mobile)
        content.addWidget(label("Send this address to geocoding.geo.census.gov to match your districts. Your ZIP lookup works offline.", "muted", True))
        address = QLineEdit(profile["address"].replace("\n", ", "))
        address.setPlaceholderText("Street, city, state and ZIP")
        content.addWidget(address)
        keep = QCheckBox("Save this address and the result on this device")
        content.addWidget(keep)
        content.addWidget(button("Send to Census", dialog.accept))
        if not dialog.exec() or not address.text().strip():
            return
        profile["address"] = address.text().strip()
        persist = keep.isChecked()
        dialog.deleteLater()
        self.home_pending = True
        self.open_home()
        task = Task(self, lambda _: home.lookup(profile))
        def finish(data=None, error=None):
            self.home_pending = False
            if self.quitting:
                return
            identity = [profile["address"], profile["state"]]
            if self.profile is saved:
                if data:
                    self.home_result = {"address":identity, "data":data}
                    if persist:
                        self.profile = profile
                        self.store.set_setting("profile", profile)
                        self.store.set_setting("home_offices", self.home_result)
                if self.view == "home":
                    self.open_home()
                    if error:
                        QMessageBox.information(self, "Home lookup", error)
        task.result.connect(finish, Qt.ConnectionType.QueuedConnection)
        task.error.connect(lambda error: finish(error=error), Qt.ConnectionType.QueuedConnection)
        self.start_task(task)

    def open_directory(self):
        self.view = "directory"
        page = QWidget()
        outer = box(page, (21, 17, 21, 19), 14)
        self.page_header(outer, "Government directory", "U.S. House and Senate offices",
                         button("My profile", self.edit_profile))
        bar = QVBoxLayout() if self.mobile else QHBoxLayout()
        self.member_search = QLineEdit()
        self.member_search.setPlaceholderText("Search name, state code, or district")
        self.member_search.setClearButtonEnabled(True)
        self.member_search.textChanged.connect(lambda _: self.fill_directory())
        bar.addWidget(self.member_search, 1)
        self.member_filter = QComboBox()
        self.member_filter.addItems(["All offices", "My representatives", "House", "Senate"])
        self.member_filter.currentIndexChanged.connect(lambda _: self.fill_directory())
        bar.addWidget(self.member_filter)
        outer.addLayout(bar)
        panel, layout = frame("panel", (12, 12, 12, 12), 4)
        self.member_list = QListWidget()
        if not self.mobile:
            self.member_list.itemActivated.connect(self.member_detail)
        self.member_list.itemClicked.connect(self.member_detail)
        layout.addWidget(self.member_list)
        outer.addWidget(panel, 1)
        self.replace_page(page, "Civic tools  /  Government directory")
        if self.profile:
            self.member_filter.setCurrentIndex(1)
        else:
            self.fill_directory()

    def fill_directory(self):
        selection = self.member_filter.currentText()
        self.member_list.clear()
        if selection == "My representatives" and not self.profile:
            item = QListWidgetItem("Save your state and district in My profile to see your representatives.")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.member_list.addItem(item)
            return
        members = (self.store.representatives(self.profile) if selection == "My representatives"
                   else self.store.members())
        term = self.member_search.text().strip().casefold()
        for member in members:
            if selection in {"House", "Senate"} and selection != member["chamber"]:
                continue
            district = member["district"]
            place = f"{member['state']}-{district}" if district else member["state"]
            if term not in f"{member['name']} {place}".casefold():
                continue
            suffix = " · ".join(filter(None, (member["chamber"], place, member["party"], member["phone"])))
            separator = "\n" if self.mobile else "    /    "
            item = QListWidgetItem(f"{member['name']}{separator}{suffix}")
            item.setSizeHint(QSize(0, (2 if self.mobile else 1) * self.member_list.fontMetrics().height() + 16))
            item.setData(Qt.ItemDataRole.UserRole, member)
            self.member_list.addItem(item)

    def member_detail(self, item):
        self.show_member(item.data(Qt.ItemDataRole.UserRole))

    def show_member(self, member):
        if not member:
            return
        if self.mobile:
            dialog, content = phone_dialog(self, member["name"])
        else:
            dialog = QDialog(self)
            dialog.setWindowTitle(member["name"])
            dialog.resize(640, 535)
            content = box(dialog, (20, 17, 20, 17))
        content.addWidget(label(member["name"], "sectionTitle"))
        content.addWidget(label(f"{member['chamber']} · {member['state']} · {member['party']}", "eyebrow"))
        layout_area, records = plain_scroll(gap=10)
        for value in (member["phone"], member["address"], member["term"]):
            if value:
                line = label(value, "", True)
                line.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                records.addWidget(line)
        if member["form"] or member["site"]:
            target = member["form"] or member["site"]
            office_link("Official contact ↗", target, records)
        if member["committees"]:
            records.addWidget(label("Committees", "strong"))
            records.addWidget(label("\n".join(member["committees"]), "", True))
        records.addWidget(rule())
        records.addWidget(label("Sponsorship on your hubs", "strong"))
        matches = self.store.member_roles(member["id"])
        if not matches:
            records.addWidget(label("No sponsorship found in the cached matches.", "muted", True))
        for bill, role in matches:
            records.addWidget(label(f"{role} · {bill['bill_id']} · {bill['title']}", "", True))
        records.addStretch()
        content.addWidget(layout_area, 1)
        content.addWidget(button("Close", dialog.accept), alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def open_diary(self):
        self.view = "diary"
        page = QWidget()
        content = box(page, (21, 17, 21, 19), 14)
        self.page_header(content, "Civic diary", "Your advocacy activity, stored locally")
        recording = QCheckBox("Record future letter handoffs on this device")
        recording.setChecked(self.store.get_setting("record_diary", False))
        recording.toggled.connect(lambda on: self.store.set_setting("record_diary", on))
        content.addWidget(recording)
        content.addWidget(button("Sync over Wi-Fi", lambda: sync_dialog(self)))
        panel, panel_layout = frame("panel", (16, 12, 16, 12))
        area, rows = plain_scroll(gap=9)
        panel_layout.addWidget(area)
        entries = self.store.diary()
        if not entries:
            rows.addWidget(label("No letters yet", "sectionTitle"))
            rows.addWidget(label("Open a bill and choose Oppose or Support to prepare your first letter.", "muted", True))
        for entry in entries:
            row = QHBoxLayout()
            details = QVBoxLayout()
            details.addWidget(label(f"{entry['stance'].title()} {entry['bill']} · {entry['official']}", "strong", True))
            details.addWidget(label(f"{display_date(entry['created'])} · {entry['status']}", "muted"))
            row.addLayout(details, 1)
            if entry["status"] != "Marked sent":
                row.addWidget(button("Mark sent", lambda _, key=entry["id"]: self.mark_sent(key)))
            row.addWidget(button("Delete", lambda _, key=entry["id"]: self.remove_diary_entry(key)))
            rows.addLayout(row)
            rows.addWidget(rule())
        rows.addStretch()
        content.addWidget(panel, 1)
        self.replace_page(page, "Civic tools  /  Civic diary")

    def mark_sent(self, key):
        self.store.mark_sent(key)
        self.open_diary()

    def remove_diary_entry(self, entry):
        if QMessageBox.question(self, "Delete entry", "Delete this entry here and on the next manual diary sync?") == QMessageBox.StandardButton.Yes:
            self.store.delete_entry(entry)
            self.open_diary()
