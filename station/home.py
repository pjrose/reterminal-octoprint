#!/usr/bin/env python3
"""Install or undo live video in the paired Layer1 Home screen."""
import argparse
from http.client import HTTPConnection
import os
from pathlib import Path
import stat
import sys
import tempfile

ROOT = Path("/var/lib/reterminal-octo")
MODULE = "js/screens/home.js"
BACKUP = ROOT / "layer1-home.before-live.js"
SYNC = "    function syncSnap(want) {\n"
FALLBACK = "|| !camOn || camOk === false);"
LIVE = """    // reTerminal live Home. Keep snapshot polling for other cameras.
    const liveCam = ['/webcam/stream.mjpg', 'http://127.0.0.1:8080/stream.mjpg'].includes(cam.stream);
    let wantsLive = false;
    let streaming = false;
    let retry = null;
    function syncLive() {
      if (!wantsLive || document.hidden || document.querySelector('#layer .camera-full')) {
        clearTimeout(retry);
        retry = null;
        streaming = false;
        if (r.cam.hasAttribute('src')) {
          r.cam.onload = r.cam.onerror = null;
          r.cam.removeAttribute('src');
          show(r.cam, false);
          camOk = null;
        }
        return;
      }
      if (streaming || retry !== null) return;
      streaming = true;
      r.cam.onload = () => {
        if (streaming && camOk !== true) { camOk = true; render(store.get()); }
      };
      r.cam.onerror = () => {
        if (!streaming) return;
        streaming = false;
        camOk = false;
        retry = setTimeout(() => { retry = null; syncLive(); }, 1500);
        render(store.get());
      };
      r.cam.src = bust(cam.stream);
    }
    if (liveCam) {
      r.cam.style.objectFit = 'contain';
      document.addEventListener('visibilitychange', syncLive);
      new MutationObserver(syncLive).observe(document.getElementById('layer'), { childList: true });
    }

""" + SYNC + """      if (liveCam) { wantsLive = want; syncLive(); return; }
"""


def patch_home(source):
    if (source.count(SYNC) != 1 or source.count(FALLBACK) != 1 or "syncLive" in source or
            "syncSnap(visible && camOn && !modelSide)" not in source):
        raise RuntimeError("Unrecognized Layer1 Home code. Check the plugin version.")
    return source.replace(SYNC, LIVE).replace(FALLBACK, "|| !camOn || (!liveCam && camOk === false));")


def replace(path, content):
    mode = stat.S_IMODE(path.stat().st_mode)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
    try:
        os.chmod(tmp.name, mode)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def check_served(expected):
    client = HTTPConnection("127.0.0.1", 5000, timeout=6)
    try:
        client.request("GET", "/plugin/layer1/static/" + MODULE)
        with client.getresponse() as response:
            if response.status != 200 or response.read(500000) != expected:
                raise RuntimeError("OctoPrint did not serve the expected Layer1 Home module.")
    finally:
        client.close()


def update(path, backup, undo):
    before = path.read_bytes()
    if not backup.exists():
        if undo:
            raise RuntimeError("No Layer1 Home backup found.")
        patch_home(before.decode())
        with backup.open("xb") as file:
            file.write(before)
    original = backup.read_bytes()
    modified = patch_home(original.decode()).encode()
    if before not in (original, modified):
        raise RuntimeError("Layer1 Home changed since backup. Left it unchanged.")
    desired = original if undo else modified
    if before != desired:
        replace(path, desired)
    try:
        check_served(desired)
    except BaseException:
        if before != desired and path.read_bytes() == desired:
            replace(path, before)
        raise
    print("PASS   Layer1 Home restored." if undo else "PASS   Layer1 Home live video installed.")
    print("Reload Layer1 on each screen. Backup:", backup)


def main():
    import pwd
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "undo"))
    args = parser.parse_args()
    paths = list(ROOT.glob("venv/lib/python*/site-packages/octoprint_layer1/static/" + MODULE))
    uid = os.getuid()
    if (uid != pwd.getpwnam("rt-octoprint").pw_uid or len(paths) != 1 or
            paths[0].resolve() != paths[0] or paths[0].stat().st_uid != uid or BACKUP.is_symlink()):
        raise RuntimeError("Expected the station's Layer1 installation and service account.")
    os.umask(0o077)
    update(paths[0], BACKUP, args.action == "undo")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("Layer1 Home update stopped. " + str(exc))
