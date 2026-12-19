#!/usr/bin/env python3
"""Install, verify or remove the loopback IMX477 camera as the desktop user."""
import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from http.client import HTTPException
from urllib.request import build_opener, ProxyHandler

UNIT_NAME = "layer1-imx477.service"
HOME = Path.home()
CAM_PATH = HOME / ".local/bin/layer1-imx477.py"
SERVICE = HOME / ".config/systemd/user" / UNIT_NAME
BASE = "http://127.0.0.1:8080"
UNIT = """[Unit]
Description=Layer1 local IMX477 camera
StartLimitIntervalSec=90
StartLimitBurst=5

[Service]
ExecStart=/usr/bin/python3 -I -u %h/.local/bin/layer1-imx477.py
Restart=on-failure
RestartSec=5
NoNewPrivileges=yes
UMask=0077

[Install]
WantedBy=default.target
"""

CAMERA = r'''"""Serve local JPEG and MJPEG images for the paired Layer1 screen."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import signal
import threading
import time
from urllib.parse import urlsplit

class Frames(io.BufferedIOBase):
    def __init__(self):
        super().__init__()
        self.cv = threading.Condition()
        self.data = None
        self.seq = 0
        self.last = time.monotonic()

    def writable(self):
        return True

    def write(self, buf):
        frame = bytes(buf)
        # V4L2 encoders can include padding after the JPEG end marker.
        end = frame.rfind(b"\xff\xd9")
        if frame.startswith(b"\xff\xd8") and end >= 2:
            with self.cv:
                self.data = frame[:end+2]
                self.seq += 1
                self.last = time.monotonic()
                self.cv.notify_all()
        return len(buf)

    def next_frame(self, prev):
        with self.cv:
            if self.cv.wait_for(lambda: self.seq > prev and time.monotonic()-self.last < 2, 4):
                return self.seq, self.data
        return prev, None

frames = Frames()

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.connection.settimeout(6)
        if self.headers.get("Host") != "127.0.0.1:8080" or self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.send_error(403)
        path = urlsplit(self.path).path
        if path not in ("/snapshot.jpg", "/stream.mjpg"):
            return self.send_error(404)
        seq, image = frames.next_frame(0)
        if not image:
            return self.send_error(503, "Waiting for camera")
        try:
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-site")
            if path == "/snapshot.jpg":
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(image)))
                self.end_headers()
                self.wfile.write(image)
                return
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            while image:
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(image))
                self.wfile.write(image)
                self.wfile.write(b"\r\n")
                seq, image = frames.next_frame(seq)
        except (OSError, TimeoutError):
            return

def run():
    from picamera2 import Picamera2
    from picamera2.encoders import MJPEGEncoder
    from picamera2.outputs import FileOutput
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    with ThreadingHTTPServer(("127.0.0.1", 8080), Handler) as server:
        with Picamera2(0) as cam:
            if cam.camera_properties.get("Model", "").lower() != "imx477":
                raise RuntimeError("Expected IMX477 on camera 0")
            config = cam.create_video_configuration(
                main={"size": (1280, 720), "format": "YUV420"}, controls={"FrameRate": 15.0})
            cam.configure(config)
            cam.start_recording(MJPEGEncoder(bitrate=8000000), FileOutput(frames))
            try:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                while not stop.wait(2):
                    if time.monotonic() - frames.last > 15 or not thread.is_alive():
                        raise RuntimeError("Camera or web server stopped responding")
            finally:
                server.shutdown()
                cam.stop_recording()

if __name__ == "__main__":
    run()
'''

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def write_file(path, text, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf8",
                                     newline="\n", delete=False) as f:
        f.write(text)
    try:
        os.chmod(f.name, mode)
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)

def ctl(*args, check=True):
    return subprocess.run(["systemctl", "--user", *args], check=check, timeout=25)

def image_ok(buf):
    return buf.startswith(b"\xff\xd8") and buf.endswith(b"\xff\xd9") and len(buf)>128

def probe():
    opener = build_opener(ProxyHandler({}))
    with opener.open(BASE + "/snapshot.jpg?t=1", timeout=5) as resp:
        snap = resp.read(4_000_000)
        require(resp.getheader("Content-Type") == "image/jpeg" and image_ok(snap),
                "Invalid JPEG snapshot")
    with opener.open(BASE + "/stream.mjpg", timeout=5) as resp:
        require(resp.getheader("Content-Type", "").startswith("multipart/x-mixed-replace"),
                "Wrong stream type")
        for _ in range(2):
            require(resp.readline(80).strip()==b"--frame" and
                    resp.readline(80).strip()==b"Content-Type: image/jpeg", "Invalid MJPEG header")
            size = int(resp.readline(80).split(b":")[1])
            require(0 < size < 4_000_000 and resp.readline(80) == b"\r\n" and
                    image_ok(resp.read(size)) and resp.read(2) == b"\r\n", "Invalid stream frame")
    print("Verified a JPEG snapshot and two MJPEG frames. No photos saved.")
    print("OctoPrint > Settings > Layer1 Touch UI > Webcam > Show the camera")
    print("Snapshot URL:", BASE + "/snapshot.jpg")
    print("Stream URL:  ", BASE + "/stream.mjpg")

def camera(undo=False):
    for path, data in ((CAM_PATH,CAMERA),(SERVICE,UNIT)):
        require(not path.is_symlink() and (not path.exists() or path.read_text() == data),
                "Unrecognized file, left unchanged: " + str(path))
    if undo:
        if SERVICE.exists():
            ctl("disable", "--now", UNIT_NAME)
            SERVICE.unlink()
            ctl("daemon-reload")
        CAM_PATH.unlink(missing_ok=True)
        print("Removed Layer1 camera service. Restore any camera URLs in Layer1 settings.")
        return
    if SERVICE.exists() and CAM_PATH.exists() and ctl("is-active", "--quiet", UNIT_NAME, check=False).returncode == 0:
        probe()
        ctl("enable", UNIT_NAME)
        return
    from picamera2 import Picamera2
    from picamera2.encoders import MJPEGEncoder
    from picamera2.outputs import FileOutput
    cameras = Picamera2.global_camera_info()
    require(cameras and str(cameras[0].get("Model","")).lower()=="imx477",
            "IMX477 not found at index 0.")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1",8080))
    compile(CAMERA, "layer1-imx477.py", "exec")
    write_file(CAM_PATH, CAMERA, 0o700)
    write_file(SERVICE, UNIT)
    ctl("daemon-reload")
    try:
        print("Starting the local camera and checking live JPEG and MJPEG output...")
        ctl("start", UNIT_NAME)
        for attempt in range(16):
            try:
                probe()
                break
            except (OSError,HTTPException):
                if attempt == 15:
                    raise
                time.sleep(1)
        ctl("enable", UNIT_NAME)
        print("Camera enabled for desktop login. Local access only.")
    except Exception:
        ctl("stop", UNIT_NAME, check=False)
        subprocess.run(["journalctl","--user","-b","-u",UNIT_NAME,"--no-pager","-n","18"])
        raise

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "verify", "undo"))
    action = parser.parse_args().action
    require(os.getuid() >= 1000 and (HOME/".config/octoprint-kiosk").is_dir(),
            "Use your paired desktop account without sudo.")
    if action == "verify":
        probe()
    else:
        camera(undo=action == "undo")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("Stopped. " + str(exc))
