"""Vault startup, screen-lock lifecycle and privacy controls for both launchers."""
import fcntl
import time
from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QLabel,
    QLineEdit, QMessageBox, QProgressBar, QPushButton, QVBoxLayout, QWidget)
from . import network
from .pairing_ui import Task
from .store import Store
from .vault import ANDROID, Vault


def action(layout, text, callback):
    widget = QPushButton(text)
    widget.clicked.connect(callback)
    layout.addWidget(widget)
    return widget


def secret_field(layout, hint, pin=False):
    field = QLineEdit()
    field.setEchoMode(QLineEdit.EchoMode.Password)
    field.setPlaceholderText(hint)
    field.setInputMethodHints(Qt.InputMethodHint.ImhSensitiveData | Qt.InputMethodHint.ImhNoPredictiveText)
    if pin:
        field.setMaxLength(4)
        field.setInputMethodHints(field.inputMethodHints() | Qt.InputMethodHint.ImhDigitsOnly)
    layout.addWidget(field)
    return field


class SessionCheckBox(QCheckBox):
    def __init__(self):
        super().__init__("Remember until restart")
        self.setObjectName("rememberSession")
        self.setChecked(True)

    def hitButton(self, point):
        return self.rect().contains(point)


class Workspace(QObject):
    screen_locked = Signal()

    def __init__(self, path, config, *, mobile=False, offline=False):
        super().__init__()
        self.lease = path.with_suffix(".instance").open("a")
        fcntl.flock(self.lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.vault = Vault(path)
        self.config, self.mobile, self.offline = config, mobile, offline
        self.window = self.job = self.preparing = None
        self.retired = []
        self.epoch = 0
        self.failed = 0
        self.retry_after = 0
        from .theme import apply_theme, phone_theme
        theme, mode = phone_theme(config) if mobile else ("green", "dark")
        apply_theme(QApplication.instance(), theme, mode, mobile=mobile)
        self.front = QWidget()
        if mobile:
            self.front.resize(390,780)
        self.front.setWindowTitle("Constituent")
        self.form = None
        self.layout = QVBoxLayout(self.front)
        self.layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.layout.addWidget(QLabel("Constituent · Locked"))
        self.unlock_button = action(self.layout, "Unlock workspace", self.prompt)
        self.quit_button = action(self.layout, "Quit", QApplication.instance().quit)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.layout.addWidget(self.message)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        self.busy.setAccessibleName("Opening encrypted workspace")
        self.busy.setFixedHeight(8)
        self.layout.addWidget(self.busy)
        self.busy.hide()
        self.screen_locked.connect(self.on_lock, Qt.ConnectionType.QueuedConnection)
        if ANDROID:
            from .android import bridge, Callback
            self.callback = Callback(self.signal_lock)
            bridge().lock_callback(self.callback)
        else:
            from PySide6.QtDBus import QDBusConnection
            for name in ("org.freedesktop.ScreenSaver", "org.gnome.ScreenSaver"):
                QDBusConnection.sessionBus().connect("", "", name, "ActiveChanged", self, "screenSaver(bool)")
            # The system bus emits Lock on the session object. Locking on another
            # user's signal is conservative on shared desktops.
            QDBusConnection.systemBus().connect("", "", "org.freedesktop.login1.Session", "Lock", self, "desktopLock()")

        if self.vault.enabled:
            if self.vault.migration_pending:
                self.message.setText("Encryption is unfinished. Unlock to resume. The original database is still plaintext.")
            self.front.show()
        else:
            self.open(Store(self.vault.path))

    @Slot(bool)
    def screenSaver(self, active):
        if active:
            self.signal_lock()

    @Slot()
    def desktopLock(self):
        self.signal_lock()

    def signal_lock(self):
        self.epoch += 1
        preparing = self.preparing
        if preparing is not None:
            preparing.lock()
        if self.window is not None and self.vault.enabled:
            self.window.store.lock()
        self.screen_locked.emit()

    def on_lock(self):
        if not self.vault.enabled:
            return
        for dlg in QApplication.topLevelWidgets():
            if isinstance(dlg, QDialog):
                dlg.reject()
        self.clear_form()
        self.front.show()
        if self.window:
            old, self.window = self.window, None
            old.quitting = old.retired = True
            old.poll.stop()
            old.tray.hide()
            old.hide()
            old.store.lock()
            if old.worker or old.office_workers:
                self.retired.append(old)
            else:
                old.deleteLater()
        self.message.setText("Unlock to open your civic workspace.")
        self.front.show()

    def open(self, store, *, first_hub=None, epoch=None):
        from .ui import Window
        if self.vault.enabled and ANDROID:
            from .android import request
            if request("locked") != b"\0":
                store.lock()
                raise ValueError("Unlock your phone first.")
        if epoch is None:
            epoch = self.epoch
        window = Window(store, self.config, automatic_refresh=not self.mobile and not self.offline,
                        mobile=self.mobile, force_offline=self.offline, first_hub=first_hub)
        window.privacy = self
        self.window = window
        if self.vault.enabled and (epoch != self.epoch or (ANDROID and request("locked") != b"\0")):
            self.on_lock()
            return
        window.show()
        self.front.hide()

    def go_offline(self):
        network.offline.set()
        self.offline = True
        if self.window:
            self.window.force_offline = True
            self.window.poll.stop()
        self.restore_window()

    def restore_window(self):
        if self.window:
            self.window.restore_window()
        else:
            self.front.show()
            self.front.raise_()
            self.front.activateWindow()

    def work(self, function, remembered=None, *, creating=False):
        if self.job:
            return
        epoch = self.epoch
        self.front.show()
        self.unlock_button.setEnabled(False)
        self.quit_button.setEnabled(False)
        self.busy.show()
        self.message.setText("Encrypting and verifying your workspace…" if creating else "Checking your unlock credential…")
        def run(task):
            key = function()
            warning = ""
            if remembered is not None and self.vault.enabled and epoch == self.epoch:
                try:
                    task.progress.emit("Protecting the remembered session…")
                    self.vault.remember(key, remembered)
                except ValueError:
                    warning = "Device session protection was unavailable. Your primary credential will be required again."
            if epoch != self.epoch:
                raise PermissionError("Device locked.")
            task.progress.emit("Opening the encrypted database…")
            store = Store(self.vault.path, key)
            self.preparing = store
            if epoch != self.epoch:
                store.lock()
                raise PermissionError("Device locked.")
            task.progress.emit("Loading your first bill list…")
            hub = store.hubs()[0]
            return store, (hub, store.bills(hub["phrases"])), warning
        job = Task(self, run)
        self.job = job
        def success(result):
            store, first_hub, warning = result
            if epoch != self.epoch:
                store.lock()
                self.vault.forget()
                return
            try:
                self.open(store, first_hub=first_hub, epoch=epoch)
                self.failed = 0
                if warning:
                    QMessageBox.information(self.window, "Session protection", warning)
            except Exception:
                failure("")
        def failure(_):
            if self.preparing is not None:
                self.preparing.lock()
            if self.epoch != epoch:
                self.vault.forget()
                return
            self.failed += 1
            self.retry_after = time.monotonic() + min(60, 2 ** min(6,self.failed-1))
            text = "Could not open the vault. Check the credential and try again."
            if self.vault.migration_pending:
                text += " Encryption is unfinished. The original database is still plaintext."
            self.message.setText(text)
            if not self.vault.enabled and self.window is None:
                self.open(Store(self.vault.path))
                QMessageBox.information(self.window, "Vault setup", "Setup did not finish. Your existing workspace is available.")
        def finished():
            self.preparing = None
            self.busy.hide()
            self.job = None
            job.function = None
            job.deleteLater()
            self.quit_button.setEnabled(True)
            self.unlock_button.setEnabled(True)
        job.progress.connect(lambda text: self.message.setText(text) if epoch == self.epoch else None, Qt.ConnectionType.QueuedConnection)
        job.result.connect(success, Qt.ConnectionType.QueuedConnection)
        job.error.connect(failure, Qt.ConnectionType.QueuedConnection)
        job.finished.connect(finished, Qt.ConnectionType.QueuedConnection)
        job.start()

    def clear_form(self):
        if self.form is not None:
            for field in self.form.findChildren(QLineEdit):
                field.clear()
            self.form.hide()
            self.form.deleteLater()
            self.form = None
        self.unlock_button.show()

    def prompt(self):
        if self.job or time.monotonic() < self.retry_after:
            self.message.setText("Wait a moment before trying again.")
            return
        if ANDROID:
            from .android import request
            if request("locked") != b"\0":
                return
        session = self.vault.session
        if session and not session[3]:
            self.work(self.vault.resume)
            return
        self.clear_form()
        self.form = QWidget(self.front)
        layout = QVBoxLayout(self.form)
        self.layout.insertWidget(1, self.form)
        self.unlock_button.hide()
        mode = self.vault.config()["mode"]
        field = secret_field(layout, "Session PIN" if session else "Primary PIN" if mode == "pin" else "App password", pin=bool(session) or mode=="pin")
        field.setVisible(bool(session) or mode != "device")
        remember = SessionCheckBox()
        layout.addWidget(remember)
        remember.setVisible(not session)
        quick = secret_field(layout, "Optional four-digit session PIN", pin=True)
        quick.setVisible(not session and mode == "password")
        remember.toggled.connect(quick.setEnabled)
        error = QLabel()
        layout.addWidget(error)
        def accept():
            if not session and remember.isChecked() and quick.text() and not valid_pin(quick.text()):
                error.setText("Use exactly four digits for the session PIN.")
                return
            secret = field.text()
            remembered = quick.text() if remember.isChecked() else None
            self.clear_form()
            if session:
                self.work(lambda: self.vault.resume(secret))
            else:
                self.work(lambda: self.vault.unlock(secret), remembered)
        action(layout, "Unlock", accept)
        field.returnPressed.connect(accept)
        if session:
            def primary():
                self.vault.forget()
                self.clear_form()
                self.prompt()
            action(layout, "Use primary credential", primary)
        self.form.show()


def valid_pin(pin):
    return len(pin) == 4 and pin.isascii() and pin.isdigit()


def privacy_form(owner, title, mobile):
    if mobile:
        from .mobile import phone_dialog
        return phone_dialog(owner, title)
    dialog = QDialog(owner)
    dialog.setWindowTitle(title)
    return dialog, QVBoxLayout(dialog)


def settings(window):
    workspace = window.privacy
    vault = workspace.vault
    dialog, layout = privacy_form(window, "Privacy", window.mobile)
    offline = QCheckBox("Offline mode · block in-app internet requests")
    offline.setChecked(network.offline.is_set())
    offline.setEnabled(not window.force_offline)
    def toggle(on):
        (network.offline.set if on else network.offline.clear)()
        window.store.set_setting("offline", on)
    offline.toggled.connect(toggle)
    layout.addWidget(offline)
    def remove(all_data):
        text = ("Erase profile, diary, letter templates, custom hubs, watchlist and personalized activity? Random deletion IDs are retained for the next manual sync."
                if all_data else "Forget your saved name, address, ZIP, district and cached office lookups?")
        if QMessageBox.question(dialog, "Delete private data", text) == QMessageBox.StandardButton.Yes:
            (window.store.erase_private if all_data else window.store.forget_profile)()
            if all_data:
                from .advocacy import BODY
                if vault.enabled:
                    window.templates = dict.fromkeys(("support","oppose"), BODY)
                else:
                    from .vault import atomic_file
                    for stance in ("support","oppose"):
                        atomic_file(window.templates / (stance + ".txt"), BODY.encode())
            window.profile = window.home_result = None
            window.open_hub(1)
            dialog.accept()
    action(layout, "Forget profile", lambda: remove(False))
    action(layout, "Erase personal records", lambda: remove(True))
    if vault.enabled:
        def edit_templates():
            from PySide6.QtWidgets import QTextEdit
            editor, form = privacy_form(dialog, "Letter templates", window.mobile)
            stance = QComboBox()
            stance.addItems(["support","oppose"])
            form.addWidget(stance)
            content = QTextEdit()
            content.setAcceptRichText(False)
            content.setPlainText(window.templates["support"])
            form.addWidget(content)
            drafts = dict(window.templates)
            current = ["support"]
            def switch(choice):
                drafts[current[0]] = content.toPlainText()
                current[0] = choice
                content.setPlainText(drafts[choice])
            stance.currentTextChanged.connect(switch)
            action(form, "Save encrypted templates", editor.accept)
            if editor.exec():
                drafts[current[0]] = content.toPlainText()
                with window.store.connect() as db:
                    for choice, body in drafts.items():
                        window.store.set_setting("template:"+choice, body, db)
                window.templates = drafts
            editor.deleteLater()
        action(layout, "Edit encrypted letter templates", edit_templates)
        def lock():
            dialog.accept()
            vault.forget()
            workspace.signal_lock()
        action(layout, "Lock now and end remembered session", lock)
    else:
        mode = QComboBox()
        mode.addItem("Strong app password","password")
        if ANDROID:
            mode.addItem("Device credential","device")
            mode.addItem("Four-digit PIN + Android Keystore","pin")
        layout.addWidget(mode)
        secret = secret_field(layout, "New password · at least 12 characters")
        confirm = secret_field(layout, "Confirm credential")
        def changed():
            m = mode.currentData()
            secret.setVisible(m != "device")
            confirm.setVisible(m != "device")
            secret.setPlaceholderText("New four-digit PIN" if m=="pin" else "New password · at least 12 characters")
        mode.currentIndexChanged.connect(changed)
        remember = SessionCheckBox()
        layout.addWidget(remember)
        pin = secret_field(layout, "Optional four-digit session PIN", pin=True)
        mode.currentIndexChanged.connect(lambda: pin.setVisible(mode.currentData()=="password"))
        remember.toggled.connect(pin.setEnabled)
        note = QLabel("A forgotten primary credential can mean losing this workspace. Android may also end a remembered session when it stops the app.")
        note.setWordWrap(True)
        layout.addWidget(note)
        def enable():
            method, value = mode.currentData(), secret.text()
            quick = pin.text() if method=="password" and remember.isChecked() else ""
            if method != "device" and (value != confirm.text() or (method=="pin" and not valid_pin(value)) or (method=="password" and len(value)<12)):
                note.setText("Enter matching credentials of the required length.")
                return
            if quick and not valid_pin(quick):
                note.setText("Use four digits for the optional session PIN.")
                return
            if any((workspace.config/"templates"/(stance+".txt")).is_symlink() for stance in ("support","oppose")):
                note.setText("A letter template is a symbolic link. Move its contents into a regular template file before enabling encryption.")
                return
            if window.worker or window.office_workers:
                note.setText("Wait for the active lookup, refresh or pairing to finish.")
                return
            dialog.accept()
            secret.clear()
            confirm.clear()
            pin.clear()
            window.store.quiesce()
            window.poll.stop()
            window.tray.hide()
            window.hide()
            workspace.window = None
            window.deleteLater()
            workspace.work(lambda: vault.create(method, value), quick if remember.isChecked() else None, creating=True)
        action(layout, "Encrypt workspace", enable)
    action(layout, "Close", dialog.reject)
    dialog.exec()
    dialog.deleteLater()
