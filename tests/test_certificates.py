"""Whom he believes when he connects to a site. The sites are small servers on this computer, with certificates made for the test."""
import datetime
import http.server
import ipaddress
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import certifi
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from jarvis import certificates


@pytest.fixture(autouse=True)
def as_before(monkeypatch):
    monkeypatch.setattr(ssl, "_create_default_https_context", ssl._create_default_https_context)
    monkeypatch.setattr(urllib.request, "_opener", None)  # urllib keeps the first one it makes


@pytest.fixture
def site(tmp_path):
    """Its address, and the file with its certificate."""
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "a site")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(key, hashes.SHA256()))
    pem, private = tmp_path / "site.pem", tmp_path / "site.key"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"hello")

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    mine = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    mine.load_cert_chain(pem, private)
    server.socket = mine.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"https://127.0.0.1:{server.server_port}/", pem
    server.shutdown()
    server.server_close()


def read(url):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=10) as r:
        return r.read()


@pytest.mark.parametrize("system", ["win32", "darwin"])
def test_a_site_on_the_list_is_believed_though_this_computer_does_not_know_it(site, monkeypatch, system):
    url, pem = site
    with pytest.raises(urllib.error.URLError, match="CERTIFICATE_VERIFY_FAILED"):
        read(url)
    monkeypatch.setattr(certifi, "where", lambda: str(pem))
    certificates.use_this_computers(system)
    assert read(url) == b"hello"


def test_a_home_made_certificate_is_still_refused(site):
    certificates.use_this_computers("win32")
    with pytest.raises(urllib.error.URLError, match="(?i)certificate"):
        read(site[0])


def test_a_certificate_for_another_address_is_still_refused(site, monkeypatch):
    url, pem = site
    monkeypatch.setattr(certifi, "where", lambda: str(pem))
    certificates.use_this_computers("win32")
    with pytest.raises(urllib.error.URLError, match="(?i)certificate"):
        read(url.replace("127.0.0.1", "localhost"))


def test_a_site_that_does_not_answer_holds_up_nobody_else(site, monkeypatch):
    url, pem = site
    monkeypatch.setattr(certifi, "where", lambda: str(pem))
    certificates.use_this_computers("win32")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # one for both, as urlopen has
    with socket.create_server(("127.0.0.1", 0)) as silent:
        def wait():
            with pytest.raises(OSError):
                opener.open(f"https://127.0.0.1:{silent.getsockname()[1]}/", timeout=6)
        waiting = threading.Thread(target=wait)
        waiting.start()
        held, _ = silent.accept()  # it is shaking hands by now
        began = time.monotonic()
        with opener.open(url, timeout=5) as r:
            assert r.read() == b"hello"
        assert time.monotonic() - began < 4 and waiting.is_alive()
        held.close()
    waiting.join()


def test_without_the_packages_python_decides_as_before(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "truststore", None)
    certificates.use_this_computers("win32")
    got = ssl._create_default_https_context()
    assert type(got) is ssl.SSLContext and got.verify_mode == ssl.CERT_REQUIRED and got.check_hostname
    assert "[certificates]" in capsys.readouterr().err


def test_with_a_damaged_list_python_decides_as_before(monkeypatch, tmp_path, capsys):
    broken = tmp_path / "list.pem"
    broken.write_text("nothing")
    certificates.use_this_computers("win32")
    for where in (broken, tmp_path / "gone.pem"):
        monkeypatch.setattr(certifi, "where", lambda: str(where))
        assert type(ssl._create_default_https_context()) is ssl.SSLContext
    assert "[certificates]" in capsys.readouterr().err


def test_a_name_in_other_letters_is_asked_for_as_sites_are_known(monkeypatch):
    import truststore

    names = []
    monkeypatch.setattr(truststore.SSLContext, "wrap_socket", lambda self, sock, **kw: names.append(kw["server_hostname"]))
    for name in ("münchen.de", "github.com"):
        certificates.context().wrap_socket(None, server_hostname=name)
    assert names == ["xn--mnchen-3ya.de", "github.com"]


def test_linux_is_left_as_it_is():
    before = ssl._create_default_https_context
    certificates.use_this_computers("linux")
    assert ssl._create_default_https_context is before


def test_he_does_so_before_he_starts(monkeypatch):
    from jarvis import main as his

    done = []
    monkeypatch.setattr(certificates, "use_this_computers", lambda: done.append("certificates"))

    def settings(path):
        done.append("settings")
        raise SystemExit
    monkeypatch.setattr(his, "load_config", settings)
    with pytest.raises(SystemExit):
        his.main([])
    assert done == ["certificates", "settings"]
