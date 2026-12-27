"""On a real Windows PC: he reaches GitHub though Windows has only an expired copy of a root certificate, and refuses false ones.

    python tests/live_certificates.py dist

`dist` is what installer/build.py made. It installs the release people have, brings the PC into the state it went wrong in, and puts the new
one over it, as somebody whose Jarvis can't update himself has to. It changes which certificates Windows has, so like live_install.py it is
only for a computer without a Jarvis that is thrown away afterwards.
"""
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_install import HOME, KEPT, PYTHON, WINDOWS, install, right, say
from live_update import fetched

# What was on that PC: ISRG Root X2 as signed by X1, which ran out in September 2025, and not the one that is good until 2040.
# It is fetched first, as fetching it can bring in the good one.
LIKE_HIS = r"""
Invoke-WebRequest -UseBasicParsing https://letsencrypt.org/certs/isrg-root-x2-cross-signed.pem -OutFile "$env:TEMP\old.pem"
$good, $old = 'BDB1B93CD5978D45C6261455F8DB95C75AD153AF', '151682F5218C0A511C28F4060A73B9CA78CE9A53'
Remove-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\SystemCertificates\AuthRoot' DisableRootAutoUpdate -ErrorAction SilentlyContinue
foreach ($k in 'HKLM:\SOFTWARE\Microsoft', 'HKLM:\SOFTWARE\Policies\Microsoft', 'HKCU:\SOFTWARE\Microsoft') {
  foreach ($s in 'ROOT', 'AuthRoot', 'CA') { Remove-Item "$k\SystemCertificates\$s\Certificates\$good" -Force -ErrorAction SilentlyContinue } }
certutil -addstore CA "$env:TEMP\old.pem" | Out-Null
certutil -store CA $old | Out-Null; $expired = $LASTEXITCODE -eq 0
certutil -store Root $good | Out-Null; $current = $LASTEXITCODE -eq 0
"the good one: $current, the expired one: $expired"
if ($current -or -not $expired) { exit 1 }
"""
# Run by his own Python, in his folder. The old version has no certificates.py.
ASK = r"""
import sys, urllib.request
from pathlib import Path
from jarvis.github import API, GitHubError, send
from jarvis.release_updates import ReleaseUpdates
try:
    from jarvis import certificates
    certificates.use_this_computers()
except ImportError:
    print("(a version without certificates.py)")
try:
    print("newest:", ReleaseUpdates(Path.cwd(), kept=lambda: True)._newest("PAGE")["tag_name"])
except Exception as e:
    sys.exit(f"update check: {e}")
try:
    send(f"{API}/user", token="gho_madeup")
except GitHubError as e:
    print("sign-in:", e)
    if e.kind != "out":  # reached, and told that the token is no good
        sys.exit(1)
urllib.request.urlopen("https://github.com/PAGE/releases/latest/download/SHA256SUMS.txt", timeout=30).close()
print("download: there")
for bad in ("expired", "wrong.host", "self-signed", "untrusted-root"):
    try:
        urllib.request.urlopen(f"https://{bad}.badssl.com/", timeout=20).close()
    except OSError as e:
        print("refused", bad, "|", e)
    else:
        sys.exit(f"{bad} was let through!")
"""


def asked(page: str) -> bool:
    return subprocess.run([str(PYTHON), "-c", ASK.replace("PAGE", page)], cwd=HOME, timeout=180).returncode == 0


def main():
    if not WINDOWS or HOME.exists() or KEPT.exists():
        sys.exit("This is only for a Windows computer without a Jarvis.")
    dist, old = Path(sys.argv[1]).resolve(), Path(tempfile.mkdtemp())
    with zipfile.ZipFile(dist / "jarvis-app.zip") as z:
        page = json.loads(z.read("release.json"))["repository"]  # the public one, as another shows nothing without a sign-in
    right(fetched(page, old), "the version people have was fetched")
    right(install(old) == 0, "it was installed")
    right(subprocess.run(["powershell", "-NoProfile", "-Command", LIKE_HIS], timeout=120).returncode == 0, "Windows has only the expired copy")
    say("the version people have")
    print("reaches GitHub:", asked(page))
    say("the new one, put over it")
    right(install(dist) == 0, "it was installed over it")
    right(asked(page), "he reaches GitHub and refuses false certificates")


if __name__ == "__main__":
    main()
