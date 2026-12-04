"""User-initiated two-way diary exchange over a temporary paired TLS connection."""

import base64
import hashlib
import hmac
import ipaddress
import json
from pathlib import Path
import re
import secrets
import socket
import ssl
import struct
import subprocess
import tempfile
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


def merge(store, rows):
    if not isinstance(rows, list):
        raise ValueError("Invalid diary data.")
    with store.connect() as db:
        for row in rows:
            if (not isinstance(row, dict) or set(row) != set(FIELDS)
                or not all(isinstance(v, str) and 0 < len(v) <= 2048 for v in row.values())
                or not re.fullmatch("[0-9a-f]{32}", row["sync_id"])):
                raise ValueError("Invalid diary entry.")
            db.execute("""INSERT INTO diary(sync_id,created,bill,official,stance,status) VALUES (?,?,?,?,?,?)
                          ON CONFLICT(sync_id) DO UPDATE SET status='Marked sent'
                          WHERE excluded.status='Marked sent' AND diary.status!='Marked sent'""",
                       tuple(row[k] for k in FIELDS))


def send(sock, obj):
    data = json.dumps(obj, separators=(",", ":")).encode()
    if len(data) > LIMIT:
        raise ValueError("Diary exceeds the transfer limit.")
    sock.sendall(struct.pack("!I", len(data)) + data)


def receive(sock):
    def read(count):
        data = bytearray()
        while len(data) < count:
            part = sock.recv(min(count - len(data), 65536))
            if not part:
                raise ConnectionError("Device disconnected. You can safely retry.")
            data.extend(part)
        return data
    size, = struct.unpack("!I", read(4))
    if size > LIMIT:
        raise ValueError("Transfer exceeds the size limit.")
    return json.loads(read(size))


def host(store, address, ready, stopped):
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
        cert, key = [str(Path(tmp) / name) for name in ("cert.pem", "key.pem")]
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                        "-nodes", "-days", "1", "-subj", "/CN=Constituent", "-keyout", key, "-out", cert],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        der = ssl.PEM_cert_to_DER_cert(Path(cert).read_text())
        # The two halves authenticate the server certificate and the client respectively.
        pin = base64.b32encode(hashlib.sha256(der).digest()).decode()[:12]
        secret = base64.b32encode(secrets.token_bytes(8)).decode()[:12]
        listener.bind((local_ip(address), 0))
        listener.listen(1)
        listener.settimeout(0.3)
        code = pin + secret
        ready(f"{address}:{listener.getsockname()[1]}", "-".join(code[i:i+4] for i in range(0,len(code),4)))
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline and not stopped.is_set():
            try:
                peer, _ = listener.accept()
            except TimeoutError:
                continue
            with peer:
                peer.settimeout(10)
                try:
                    with ctx.wrap_socket(peer, server_side=True) as tls:
                        # No diary data is sent or accepted before authorization.
                        if not hmac.compare_digest(read_code(tls), secret.encode()):
                            continue
                        rows = receive(tls)
                        if stopped.is_set():
                            return False
                        merge(store, rows)
                        send(tls, entries(store))
                        if receive(tls) != "saved":
                            raise ConnectionError("Peer did not confirm saving the diary.")
                        return True
                except (ssl.SSLError, ConnectionError, TimeoutError, ValueError):
                    continue
        if not stopped.is_set():
            raise TimeoutError("Pairing expired. Start a new session.")
        return False


def read_code(sock):
    data = bytearray()
    while len(data) < 12:
        part = sock.recv(12 - len(data))
        if not part:
            raise ConnectionError("Pairing was interrupted.")
        data.extend(part)
    return bytes(data)


def join(store, endpoint, code):
    address, _, port = endpoint.strip().rpartition(":")
    address = local_ip(address)
    code = re.sub(r"[-\s]", "", code.upper())
    if not re.fullmatch(r"[A-Z2-7]{24}", code) or not port.isdigit() or not 0 < int(port) <= 65535:
        raise ValueError("Enter the address, port and pairing code shown on your desktop.")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # The pairing code pins the peer's ephemeral certificate.
    with socket.create_connection((address, int(port)), timeout=12) as peer, ctx.wrap_socket(peer) as tls:
        pin = base64.b32encode(hashlib.sha256(tls.getpeercert(True)).digest()).decode()[:12]
        if not hmac.compare_digest(pin, code[:12]):
            raise ValueError("This device does not match the pairing code.")
        tls.sendall(code[12:].encode())
        send(tls, entries(store))
        merge(store, receive(tls))
        send(tls, "saved")
