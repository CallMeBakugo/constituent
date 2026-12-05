"""Pairing controls for one temporary Civic Diary exchange."""

from threading import Event
from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import QComboBox, QDialog, QLabel, QLineEdit, QPushButton, QVBoxLayout

from . import diary_sync


class Task(QThread):
    result = Signal(object)
    error = Signal(str)
    progress = Signal(str)
    pairing = Signal(str, str)

    def __init__(self, parent, function):
        super().__init__(parent)
        self.function = function

    def run(self):
        try:
            value = self.function(self)
        except Exception as exc:
            self.error.emit(str(exc))
        else:
            self.result.emit(value)


def sync_dialog(owner):
    dialog = QDialog(owner)
    dialog.setWindowTitle("Sync Civic Diary")
    if owner.mobile:
        dialog.resize(owner.size())
    layout = QVBoxLayout(dialog)
    introduction = QLabel("Connect both devices to the same Wi-Fi. Only Civic Diary entries, their sent status and deletion markers are shared.")
    introduction.setWordWrap(True)
    layout.addWidget(introduction)
    stopped = Event()
    job = None
    if owner.mobile:
        prefix = QLabel("On your computer, open Civic diary → Sync over Wi-Fi and start pairing.")
        prefix.setWordWrap(True)
        layout.addWidget(prefix)
        endpoint = QLineEdit()
        endpoint.setPlaceholderText("Computer address and port")
        code = QLineEdit()
        code.setPlaceholderText("Six-digit pairing code")
        code.setMaxLength(6)
        code.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
        layout.addWidget(endpoint)
        layout.addWidget(code)
    else:
        layout.addWidget(QLabel("Computer network"))
        networks = QComboBox()
        try:
            available = diary_sync.interfaces()
        except OSError:
            available = []
        for name, addr in available:
            networks.addItem(f"{name} · {addr}", addr)
        layout.addWidget(networks)
    action = QPushButton("Sync now" if owner.mobile else "Start pairing")
    layout.addWidget(action)
    status = QLabel("")
    status.setWordWrap(True)
    status.setTextFormat(Qt.TextFormat.PlainText)
    status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    layout.addWidget(status)
    layout.addStretch()
    close = QPushButton("Close")
    close.clicked.connect(dialog.reject)
    layout.addWidget(close)

    def run():
        nonlocal job
        if owner.mobile:
            address, secret = endpoint.text(), code.text()
            def exchange(task):
                diary_sync.join(owner.store, address, secret, stopped)
                return True
        else:
            address = networks.currentData()
            def exchange(task):
                return diary_sync.host(owner.store, address, task.pairing.emit, stopped)
        action.setEnabled(False)
        status.setText("Connecting…" if owner.mobile else "Preparing pairing…")
        job = Task(owner, exchange)
        job.pairing.connect(lambda address, token: status.setText(
            f"Enter on your phone within 3 minutes\n\n{address}\n\n{token}"), Qt.ConnectionType.QueuedConnection)

        def message(text):
            if dialog.isVisible():
                status.setText(text)
                action.setEnabled(True)

        job.result.connect(lambda ok: message("Both diaries are synced." if ok else "Pairing closed."), Qt.ConnectionType.QueuedConnection)
        job.error.connect(message, Qt.ConnectionType.QueuedConnection)
        owner.start_task(job)

    action.clicked.connect(run)
    if not owner.mobile and not networks.count():
        status.setText("Connect the computer to a local network to start pairing.")
        action.setEnabled(False)
    dialog.finished.connect(lambda _: stopped.set())
    dialog.exec()
    if owner.view == "diary":
        owner.open_diary()
