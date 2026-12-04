"""Phone navigation and presentation of the saved refresh report."""

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QScroller,
    QSizePolicy, QVBoxLayout, QWidget,
)


def touch_scroll(area):
    QScroller.grabGesture(area.viewport(), QScroller.ScrollerGestureType.TouchGesture)
    return area


def local_time(value):
    if not value:
        return "Never"
    try:
        moment = datetime.fromisoformat(value).astimezone()
    except (TypeError, ValueError):
        return "Unknown"
    day = "Today" if moment.date() == datetime.now().date() else moment.strftime("%b %d, %Y")
    return f"{day} · {moment.strftime('%I:%M %p').lstrip('0')}"


def refresh_summary(report, last_complete):
    if not report:
        return f"Last refreshed · {local_time(last_complete)}" if last_complete else "No refresh yet · Using bundled records"
    checked = local_time(report["time"])
    if report["state"] == "started":
        return f"Refresh interrupted · {checked}"
    if report["state"] == "error" or not report["ok"]:
        return f"Refresh failed · {checked}"
    if report["failed"]:
        return f"Partly refreshed · {checked}"
    return f"Last refreshed · {checked}"


def explain_failure(reason):
    text = reason.lower()
    if "certificate" in text:
        return "The phone could not verify the source’s secure connection."
    if "timed out" in text or "timeout" in text:
        return "The source took too long to respond."
    if "403" in text:
        return "The source refused the request."
    if "404" in text:
        return "The source could not find this file."
    if "urlopen" in text or "network" in text or "name resolution" in text:
        return "Could not reach the source. Check your connection and retry."
    return reason


class NavigationDrawer(QWidget):
    def __init__(self, owner):
        super().__init__(owner.centralWidget())
        self.owner = owner
        self.setObjectName("drawerOverlay")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.panel = QFrame()
        self.panel.setObjectName("sidebar")
        layout.addWidget(self.panel)
        self.body = QVBoxLayout(self.panel)
        self.body.setContentsMargins(16, 12, 16, 12)
        close = QPushButton("Close menu")
        close.clicked.connect(self.dismiss)
        self.body.addWidget(close)
        self.area = touch_scroll(QScrollArea())
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body.addWidget(self.area)
        scrim = QPushButton()
        scrim.setObjectName("drawerShade")
        scrim.setAccessibleName("Dismiss navigation menu")
        scrim.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        scrim.clicked.connect(self.dismiss)
        layout.addWidget(scrim)
        self.hide()

    def fit(self):
        self.setGeometry(self.parentWidget().rect())
        self.panel.setFixedWidth(min(336, max(1, self.width() - 54)))

    def present(self):
        owner = self.owner
        page = QWidget()
        items = QVBoxLayout(page)
        items.setContentsMargins(0, 6, 0, 0)
        items.setSpacing(4)

        def heading(title):
            entry = QLabel(title)
            entry.setObjectName("navLabel")
            items.addWidget(entry)

        def entry(title, callback, selected=False):
            item = QPushButton(title)
            item.setCheckable(selected)
            item.setChecked(selected)
            def activate():
                self.dismiss()
                callback()
            item.clicked.connect(activate)
            items.addWidget(item)

        heading("LEGISLATION HUBS")
        for hub in owner.store.hubs():
            key = hub["id"]
            entry(hub["name"], lambda key=key: owner.open_hub(key),
                  owner.view in {"hub", "filings", "comments"} and owner.hub_id == key)
        entry("New hub", owner.new_hub)
        items.addSpacing(12)
        heading("CIVIC TOOLS")
        entry("Government directory", owner.open_directory, owner.view == "directory")
        entry("What changed", owner.open_activity, owner.view.startswith("activity"))
        entry("Civic diary", owner.open_diary, owner.view == "diary")
        entry("My profile", owner.edit_profile)
        entry(owner.theme_switch_label(), owner.toggle_theme)
        items.addStretch()
        self.area.setWidget(page)
        self.fit()
        self.show()
        self.raise_()
        self.body.itemAt(0).widget().setFocus()

    def dismiss(self):
        self.hide()
        self.owner.menu_button.setFocus()


def phone_dialog(owner, title):
    """Keep forms and their actions reachable when the keyboard reduces height."""
    dialog = QDialog(owner)
    dialog.setWindowTitle(title)
    dialog.resize(owner.size())
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(12, 8, 12, 8)
    back = QPushButton("‹  Back")
    back.setAccessibleName("Go back")
    back.clicked.connect(dialog.reject)
    layout.addWidget(back, alignment=Qt.AlignmentFlag.AlignLeft)
    area = touch_scroll(QScrollArea())
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    body = QWidget()
    area.setWidget(body)
    layout.addWidget(area)
    content = QVBoxLayout(body)
    content.setContentsMargins(4, 4, 4, 12)
    content.setSpacing(10)
    content.setAlignment(Qt.AlignmentFlag.AlignTop)
    return dialog, content
