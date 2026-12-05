"""SQLCipher vault migration and credential envelopes. No plaintext export files."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
from .crypto import record

ANDROID = "ANDROID_PRIVATE" in os.environ
LABEL = b"Constituent vault key v1"
SQLITE_HEADER = b"SQLite format 3\0"


def driver():
    if ANDROID:
        return sqlite3
    from . import _sqlite3
    return _sqlite3


def connection(path, key=None):
    module = driver() if key is not None else sqlite3
    db = module.connect(str(path), timeout=30)
    try:
        if key is not None:
            if not db.execute("PRAGMA cipher_version").fetchone():
                raise RuntimeError("SQLCipher is required to open this vault.")
            db.execute(f"""PRAGMA key="x'{key.hex()}'" """)
            db.execute("PRAGMA cipher_memory_security=ON")
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA secure_delete=ON")
        db.row_factory = module.Row
        return db
    except BaseException:
        db.close()
        raise


def secret_key(secret, salt):
    return hashlib.scrypt(secret.encode(), salt=salt, n=65536, r=8, p=1, maxmem=128*1024**2, dklen=32)


def envelope(key, secret, salt):
    nonce = secrets.token_bytes(12)
    return nonce + record(secret_key(secret, salt), nonce, LABEL, key, seal=True)


def unwrap(blob, secret, salt):
    return record(secret_key(secret, salt), blob[:12], LABEL, blob[12:], seal=False)


def fsync_dir(path):
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_file(path, data):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".vault-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
        fsync_dir(path.parent)
    finally:
        Path(name).unlink(missing_ok=True)


class Vault:
    def __init__(self, path):
        self.path = Path(path)
        self.meta = self.path.with_suffix(".vault.json")
        self.stage = self.path.with_suffix(".encrypting")
        self.session = None
        self.attempts = 0

    @property
    def enabled(self):
        return self.meta.is_file()

    @property
    def migration_pending(self):
        if not self.enabled:
            return False
        with self.path.open("rb") as handle:
            return handle.read(16) == SQLITE_HEADER

    def config(self):
        obj = json.loads(self.meta.read_text())
        if obj.get("version") != 1 or obj.get("mode") not in {"password", "device", "pin"}:
            raise ValueError("Unrecognized vault format.")
        return obj

    def create(self, mode, secret):
        if self.enabled:
            raise ValueError("A vault already exists.")
        if mode == "password" and len(secret) < 12:
            raise ValueError("Use at least 12 characters for your password.")
        if mode == "pin" and not (secret.isascii() and secret.isdigit() and len(secret) == 4):
            raise ValueError("Choose exactly four digits.")
        if mode != "password" and (not ANDROID or mode not in {"pin", "device"}):
            raise ValueError("Android device protection is required for this method.")
        key, salt = secrets.token_bytes(32), secrets.token_bytes(16)
        blob = key if mode == "device" else envelope(key, secret, salt)
        if mode != "password":
            from .android import protect
            blob = protect(blob, mode, seal=True)
        cfg = {"version":1, "mode":mode, "salt":salt.hex(), "wrap":blob.hex()}
        # Write the recovery envelope first. After interruption, authenticating resumes migration.
        atomic_file(self.meta, json.dumps(cfg).encode())
        self.migrate(key)
        return key

    def unlock(self, secret):
        cfg = self.config()
        blob = bytes.fromhex(cfg["wrap"])
        if cfg["mode"] != "password":
            from .android import protect
            blob = protect(blob, cfg["mode"], seal=False)
        key = blob if cfg["mode"] == "device" else unwrap(blob, secret, bytes.fromhex(cfg["salt"]))
        self.migrate(key)
        return key

    def migrate(self, key):
        # Called at startup or with the Store quiesced. Only encrypted files are staged.
        with self.path.open("rb") as handle:
            plain = handle.read(16) == SQLITE_HEADER
        if not plain:
            with closing(connection(self.path, key)):
                return
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(self.stage) + suffix).unlink(missing_ok=True)
        with closing(driver().connect(str(self.path), timeout=10)) as db:
            if not db.execute("PRAGMA cipher_version").fetchone():
                raise RuntimeError("The installed SQLite lacks encryption.")
            db.execute("PRAGMA temp_store=MEMORY")
            if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise RuntimeError("Close other Constituent windows before enabling encryption.")
            db.execute(f"""ATTACH DATABASE ? AS vault KEY "x'{key.hex()}'" """, (str(self.stage),))
            db.execute("BEGIN EXCLUSIVE")
            db.execute("SELECT sqlcipher_export('vault')").fetchone()
            counts = {}
            for (name,) in db.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
                ident = '"' + name.replace('"','""') + '"'
                counts[ident] = db.execute(f"SELECT count(*) FROM main.{ident}").fetchone()[0]
            db.commit()
        with closing(connection(self.stage, key)) as check:
            for ident, count in counts.items():
                if check.execute(f"SELECT count(*) FROM {ident}").fetchone()[0] != count:
                    raise ValueError("Vault migration row counts differ.")
            if check.execute("PRAGMA cipher_integrity_check").fetchall() or check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Vault verification failed. The original database is intact.")
        with self.stage.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(self.stage, self.path)
        fsync_dir(self.path.parent)

    def remember(self, key, pin=""):
        self.forget()
        salt, pepper = secrets.token_bytes(16), secrets.token_bytes(32)
        wrapped = envelope(key, pepper.hex() + pin, salt)
        if ANDROID:
            from .android import protect
            pepper = protect(pepper, "session", seal=True)
        else:
            from .linux_session import stash
            pepper = stash(pepper)
        self.session = (salt, pepper, wrapped, bool(pin))

    def resume(self, pin=""):
        if self.session is None:
            raise ValueError("Use the primary credential.")
        salt, pepper, wrapped, _ = self.session
        if ANDROID:
            from .android import protect
            pepper = protect(pepper, "session", seal=False)
        else:
            from .linux_session import recover
            pepper = recover(pepper)
        try:
            key = unwrap(wrapped, pepper.hex() + pin, salt)
        except ValueError:
            self.attempts += 1
            if self.attempts >= 5:
                self.forget()
            raise
        self.attempts = 0
        return key

    def forget(self):
        if self.session and not ANDROID:
            from .linux_session import discard
            discard(self.session[1])
        self.session = None
        self.attempts = 0
