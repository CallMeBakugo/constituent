"""User-initiated two-way diary exchange over a temporary SPAKE2-authenticated connection."""

import hmac
import ipaddress
import json
import re
import secrets
import socket
import struct
from contextlib import contextmanager
from threading import Event, Thread
from .crypto import pairing, record
import time

FIELDS = ("sync_id", "created", "bill", "official", "stance", "status")
LIMIT = 8 * 1024 * 1024
LAN = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8"))


def local_ip(value):
    address = ipaddress.IPv4Address(value)
    if not any(address in subnet for subnet in LAN):
        raise ValueError("Use the local IPv4 address shown on your desktop.")
    return str(address)


def interfaces():
    import fcntl  # The host side runs on Linux.
    addresses = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for _, name in socket.if_nameindex():
            try:
                buf = fcntl.ioctl(sock.fileno(), 0x8915, struct.pack("256s", name.encode()[:15]))
                addr = local_ip(socket.inet_ntoa(buf[20:24]))
                if not addr.startswith("127."):
                    addresses.append((name, addr))
            except (OSError, ValueError):
                continue
    return sorted(addresses, key=lambda item: (not item[0].startswith(("wl", "en", "eth")), item[0]))


def entries(store):
    return [{field: row[field] for field in FIELDS} for row in store.diary()]


def merge(store, rows, deleted=()):
    if not isinstance(rows, list):
        raise ValueError("Invalid diary data.")
    with store.connect() as db:
        if not isinstance(deleted, (list, tuple)) or not all(isinstance(v,str) and re.fullmatch("[0-9a-f]{32}", v) for v in deleted):
            raise ValueError("Invalid diary deletion.")
        db.executemany("INSERT OR IGNORE INTO diary_deleted VALUES (?)", ((v,) for v in deleted))
        db.execute("DELETE FROM diary WHERE sync_id IN (SELECT sync_id FROM diary_deleted)")
        for row in rows:
            if (not isinstance(row, dict) or set(row) != set(FIELDS)
                or not all(isinstance(v, str) and 0 < len(v) <= 2048 for v in row.values())
                or not re.fullmatch("[0-9a-f]{32}", row["sync_id"])):
                raise ValueError("Invalid diary entry.")
            if db.execute("SELECT 1 FROM diary_deleted WHERE sync_id=?", (row["sync_id"],)).fetchone():
                continue
            db.execute("""INSERT INTO diary(sync_id,created,bill,official,stance,status) VALUES (?,?,?,?,?,?)
                          ON CONFLICT(sync_id) DO UPDATE SET status='Marked sent'
                          WHERE excluded.status='Marked sent' AND diary.status!='Marked sent'""",
                       tuple(row[k] for k in FIELDS))


def snapshot(store):
    with store.connect() as db:
        db.execute("BEGIN")
        rows = [{field: row[field] for field in FIELDS} for row in db.execute("SELECT * FROM diary")]
        return {"entries": rows, "deleted": [r[0] for r in db.execute("SELECT sync_id FROM diary_deleted")]}


def read(sock, size):
    result = bytearray()
    while len(result) < size:
        part = sock.recv(min(65536, size - len(result)))
        if not part:
            raise ConnectionError("Pairing interrupted. Start a new session.")
        result.extend(part)
    return bytes(result)


@contextmanager
def guarded(sock, deadline, stopped):
    done = Event()
    def expire():
        while not done.wait(0.1):
            if time.monotonic() >= deadline or stopped.is_set():
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                break
    timer = Thread(target=expire, daemon=True)
    timer.start()
    try:
        sock.settimeout(max(0.1, min(12, deadline - time.monotonic())))
        yield
    finally:
        done.set()
        timer.join()


def exchange(store, sock, code, host_side, stopped):
    # Explicit key confirmation binds side, protocol version and both fresh messages.
    with pairing(host_side, code) as (mine, finish):
        sock.sendall(mine)
        peer = read(sock, 32)
        shared = finish(peer)
    transcript = b"Constituent/diary/3" + (mine + peer if host_side else peer + mine)
    def derive(label):
        return hmac.digest(shared, transcript + label, "sha256")
    me, other = (b"desktop", b"phone") if host_side else (b"phone", b"desktop")
    sock.sendall(derive(b"confirm/" + me))
    if not hmac.compare_digest(read(sock, 32), derive(b"confirm/" + other)):
        raise ValueError("Pairing code did not match.")

    def transmit(obj, number):
        plain = json.dumps(obj, separators=(",", ":")).encode()
        if len(plain) + 16 > LIMIT:
            raise ValueError("Diary exceeds the transfer limit.")
        cipher = record(derive(b"data/" + me), number.to_bytes(12), transcript, plain, seal=True)
        sock.sendall(struct.pack("!I", len(cipher)) + cipher)

    def receive(number):
        size, = struct.unpack("!I", read(sock, 4))
        if not 16 <= size <= LIMIT:
            raise ValueError("Invalid transfer size.")
        return json.loads(record(derive(b"data/" + other), number.to_bytes(12), transcript, read(sock, size), seal=False))

    def save(obj):
        if stopped.is_set() or not isinstance(obj, dict) or set(obj) != {"entries", "deleted"}:
            raise ValueError("Transfer cancelled or invalid.")
        merge(store, obj["entries"], obj["deleted"])

    if host_side:
        save(receive(0))
        transmit(snapshot(store), 0)
        if receive(1) != "saved":
            raise ConnectionError("The phone did not confirm saving its diary.")
    else:
        transmit(snapshot(store), 0)
        save(receive(0))
        transmit("saved", 1)


def host(store, address, ready, stopped):
    with socket.socket() as listener:
        listener.bind((local_ip(address), 0))
        listener.listen(1)
        listener.settimeout(0.25)
        code = f"{secrets.randbelow(1000000):06d}"
        deadline = time.monotonic() + 180
        ready(f"{address}:{listener.getsockname()[1]}", code)
        attempts = 0
        while not stopped.is_set() and time.monotonic() < deadline:
            try:
                sock, _ = listener.accept()
            except TimeoutError:
                continue
            with sock, guarded(sock, deadline, stopped):
                try:
                    exchange(store, sock, code, True, stopped)
                    return True
                except (ValueError, OSError):
                    attempts += 1
                    if attempts >= 3:
                        raise ValueError("Pairing closed after three failed connections. Start again.") from None
        if stopped.is_set():
            return False
        raise TimeoutError("Pairing expired. Start a new session.")


def join(store, endpoint, code, stopped=None):
    address, _, port = endpoint.strip().rpartition(":")
    address = local_ip(address)
    if not re.fullmatch(r"[0-9]{6}", code) or not re.fullmatch(r"[0-9]{1,5}", port) or not 0 < int(port) <= 65535:
        raise ValueError("Enter the computer address, port and six-digit code.")
    stopped = stopped or Event()
    with socket.create_connection((address, int(port)), timeout=8) as sock, guarded(sock, time.monotonic()+45, stopped):
        exchange(store, sock, code, False, stopped)
