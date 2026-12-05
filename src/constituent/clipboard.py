from uuid import uuid4
from PySide6.QtCore import QMimeData, QTimer
from PySide6.QtWidgets import QApplication
from .vault import ANDROID


def copy(text):
    if ANDROID:
        from .android import request
        request("copy", text.encode())
        return
    clipboard = QApplication.clipboard()
    tag = "application/x-constituent-clipboard-id"
    token = uuid4().bytes
    mime = QMimeData()
    mime.setText(text)
    mime.setData(tag, token)
    clipboard.setMimeData(mime)
    def expire():
        current = clipboard.mimeData()
        if current and bytes(current.data(tag)) == token:
            clipboard.clear()
    QTimer.singleShot(60_000, expire)
