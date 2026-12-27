"""Whom he believes when he connects to a site: everybody this computer itself believes, as a browser does.

Python only looks at the certificates that already are on a Windows PC. Windows itself fetches a root the first time a program of its own
meets a site that needs it, and passes over an old copy that has run out. Python does neither: it takes a good site for a false one where the
root isn't there yet, or where all it finds is a copy that has expired. Chrome has a list of its own and so doesn't help. That is how he
"couldn't reach GitHub" on a computer whose browser could: there was only an expired copy of ISRG Root X2, which api.github.com needs and
github.com doesn't.

With truststore it is Windows, or macOS, that checks each certificate, and it fetches what it lacks. Where that is switched off, or can't be done,
certifi's list (Mozilla's) is what counts. A false, expired or home-made certificate is refused as before.
"""
from __future__ import annotations

import ssl
import sys


def context() -> ssl.SSLContext:
    import certifi
    import truststore

    def one():
        made = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        made.load_verify_locations(certifi.where())
        return made

    class Context(truststore.SSLContext):
        """A new one for each connection. urllib keeps one for all of them, and truststore lets only one at a time shake hands with a site, so
        that a site that doesn't answer would hold up everything else he looks up."""

        def set_alpn_protocols(self, protocols):
            self.protocols = protocols
            super().set_alpn_protocols(protocols)

        def wrap_socket(self, *args, **kw):
            fresh = one()
            if protocols := getattr(self, "protocols", None):
                fresh.set_alpn_protocols(protocols)
            if name := kw.get("server_hostname"):  # Python wrote münchen.de as sites are known, but Windows and macOS are handed it as it is
                kw["server_hostname"] = name if name.isascii() else name.encode("idna").decode()
            return fresh.wrap_socket(*args, **kw)

    one()  # so that a list that is damaged or gone shows here, where Python's own way can still take over
    return Context(ssl.PROTOCOL_TLS_CLIENT)


def _context_or_pythons() -> ssl.SSLContext:
    """An update puts the packages in place before him, but his own way of connecting must never be what stops him."""
    try:
        return context()
    except (ImportError, OSError) as e:
        # Not on the output, which some of his smaller programs answer on.
        print(f"[certificates] Python's own are used: {e.__class__.__name__}: {e}", file=sys.stderr)
        return ssl.create_default_context()


def use_this_computers(system: str = sys.platform):
    """For everything he opens with urllib from here on, in this program. A connection that is given a context of its own keeps it."""
    if system in ("win32", "darwin"):
        ssl._create_default_https_context = _context_or_pythons  # what http.client asks for one (PEP 476)
