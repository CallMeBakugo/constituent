"""Android launcher for the shared Qt interface."""

from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication

from constituent.privacy_ui import Workspace


def main():
    app = QApplication([])
    app.setApplicationName("Constituent")
    app.setStyle("Fusion")
    data = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
    data.mkdir(parents=True, exist_ok=True)
    window = Workspace(data / "constituent.sqlite3", data, mobile=True)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
