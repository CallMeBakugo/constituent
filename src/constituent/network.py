"""One in-app internet policy for public downloads and redirects."""
import ipaddress
import re
from threading import Event
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

offline = Event()


def https_host(url):
    if not isinstance(url, str) or not url.isascii() or any(ord(c) < 33 or ord(c) == 127 for c in url) or "\\" in url:
        return ""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (parsed.scheme != "https" or parsed.username is not None or parsed.password is not None
                or parsed.port not in (443, None) or "." not in host
                or not all(re.fullmatch(r"[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?", part) for part in host.split("."))):
            return ""
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return host
    except ValueError:
        pass
    return ""


def check_request(url):
    if offline.is_set():
        raise OSError("Offline mode is enabled.")
    if not https_host(url):
        raise ValueError("A verified HTTPS address is required.")


class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_request(newurl)
        # An address lookup must never forward personal data to another host.
        if https_host(req.full_url) == "geocoding.geo.census.gov" and https_host(newurl) != https_host(req.full_url):
            raise ValueError("Census redirected to a different host.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


opener = build_opener(SecureRedirect())
