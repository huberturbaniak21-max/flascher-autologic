import json, os, subprocess, sys, tempfile, urllib.request
from pathlib import Path

OWNER = "huberturbaniak21-max"
REPO = "flascher-autologic"
API_URL = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
INSTALLER_NAME = "AUTO_LOGIC_MS4X_Setup.exe"

def latest_release():
    req = urllib.request.Request(API_URL, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "AUTO-LOGIC-MS4X"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)

def check_and_download():
    release = latest_release()
    version = str(release.get("tag_name", "")).lstrip("v")
    asset = next((a for a in release.get("assets", []) if a.get("name") == INSTALLER_NAME), None)
    if not version or asset is None:
        raise RuntimeError("Brak instalatora w najnowszym wydaniu GitHub Releases.")
    fd, filename = tempfile.mkstemp(suffix=".exe", prefix="AUTO_LOGIC_MS4X_Update_")
    os.close(fd)
    try:
        req = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": "AUTO-LOGIC-MS4X"})
        with urllib.request.urlopen(req, timeout=90) as response, open(filename, "wb") as target:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk: break
                target.write(chunk)
        if Path(filename).stat().st_size < 1_000_000:
            raise RuntimeError("Pobrany instalator jest niekompletny.")
        return version, filename
    except Exception:
        Path(filename).unlink(missing_ok=True)
        raise

def launch_installer(path):
    if sys.platform != "win32":
        raise RuntimeError("Aktualizator jest przeznaczony dla Windows.")
    subprocess.Popen([path], close_fds=True)
