#!/usr/bin/env python3
"""Install, verify or remove the loopback IMX477 camera as the desktop user."""
import argparse
import hashlib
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
# Exact camera payload from the original station installer and Layer1-Repair.py.
LEGACY_SHA256 = "4e6c352f6577915b09e192ed2b79010ce73de3812961f7c725a176e3cd634530"
PAIRED_SHA256 = "59ea3f66a2d9a31e9e3d119e75f10657cb7a4686f0a6e048154ef8e6582dc11d"
PACED_720P_SHA256 = "eb46c30f888ab720ceaa770ad01b2bc28a1f21b62e2bb4eb64aac13c0643ab04"
FULL_FIELD_576P_SHA256 = "811c33e97ea387530b43d6078cef6f68ee4f26d849464b84f9180c97ea5fb244"
KIOSK_HEADERS = {"Referer": "http://127.0.0.1:5000/", "Sec-Fetch-Dest": "image",
                 "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Site": "same-site"}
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
import select
import signal
import socket
import threading
import time
from urllib.parse import urlsplit

# Full-field 2x2 binned IMX477 readout. The ISP scales before hardware encoding.
SENSOR = {"output_size": (2028, 1520), "bit_depth": 12}
OUTPUT_SIZE = (640, 480)
LAN_BYTES_PER_SECOND = 375_000
BOUNDARY = b"--frame\r\n"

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
            if self.cv.wait_for(lambda: self.seq > prev and time.monotonic()-self.last < .25, 4):
                return self.seq, self.data
        return prev, None

frames = Frames()

def stream(sock, out, seq, image, rate):
    # Write the trailing boundary immediately. Some decoders need it before
    # presenting the JPEG. Never drop a portion of a frame already in flight.
    prefix = BOUNDARY
    while image:
        started = time.monotonic()
        header = b"Content-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(image)
        packet = prefix + header + image + b"\r\n" + BOUNDARY
        out.write(packet)
        prefix = b""
        if rate:
            delay = len(packet) / rate - (time.monotonic() - started)
            if delay > 0:
                time.sleep(delay)
        # Wait for available socket space BEFORE sampling the single latest
        # frame. A blocked viewer cannot stall the encoder or other viewers.
        if not select.select([], [sock], [], 6)[1]:
            return
        seq, image = frames.next_frame(seq)

class Handler(BaseHTTPRequestHandler):
    disable_nagle_algorithm = True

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
            self.send_header("X-Camera-Mode", "2028x1520-12/640x480")
            # Chromium excludes IP literals from CORP same-site across ports.
            # Only the kiosk's image loads need cross-origin embedding.
            kiosk = (self.headers.get("Sec-Fetch-Site") == "same-site"
                     and self.headers.get("Sec-Fetch-Dest") == "image"
                     and self.headers.get("Referer", "").startswith("http://127.0.0.1:5000/"))
            self.send_header("Cross-Origin-Resource-Policy", "cross-origin" if kiosk else "same-site")
            if path == "/snapshot.jpg":
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(image)))
                self.end_headers()
                self.wfile.write(image)
                return
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16_384)
            if hasattr(socket, "TCP_NOTSENT_LOWAT"):
                try:
                    self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NOTSENT_LOWAT, 1)
                except OSError:
                    pass  # Older kernels still get the bounded send buffer.
            rate = 0 if kiosk else LAN_BYTES_PER_SECOND
            self.send_header("X-Camera-Delivery", "latest")
            self.send_header("X-Camera-Bytes-Per-Second", str(rate))
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            stream(self.connection, self.wfile, seq, image, rate)
        except (OSError, TimeoutError):
            return

def configure(cam):
    config = cam.create_video_configuration(
        sensor=dict(SENSOR), main={"size": OUTPUT_SIZE, "format": "YUV420"},
        controls={"FrameDurationLimits": (33333, 33333)},
        buffer_count=4, queue=False, display=None)
    cam.configure(config)
    actual = cam.camera_configuration()
    sensor = actual["sensor"]
    if (tuple(sensor["output_size"]) != SENSOR["output_size"] or
            sensor["bit_depth"] != SENSOR["bit_depth"] or
            tuple(actual["main"]["size"]) != OUTPUT_SIZE):
        raise RuntimeError("Camera did not select the requested full-field mode")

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
            configure(cam)
            # Reduce bytes per frame at the encoder before any per-viewer pacing.
            cam.start_recording(MJPEGEncoder(bitrate=2_000_000), FileOutput(frames))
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

def measure(opener, kiosk, count=46):
    with opener.open(BASE + "/stream.mjpg", timeout=5) as resp:
        require(resp.getheader("X-Camera-Delivery") == "latest" and
                resp.getheader("X-Camera-Mode") == "2028x1520-12/640x480" and
                resp.getheader("X-Camera-Bytes-Per-Second") == ("0" if kiosk else "375000"),
                "Full-field camera service is not running. Run camera repair.")
        require(resp.getheader("Cross-Origin-Resource-Policy") == ("cross-origin" if kiosk else "same-site"),
                "Stream blocked for Layer1. Update the camera service.")
        require(resp.getheader("Content-Type", "").startswith("multipart/x-mixed-replace"),
                "Wrong stream type")
        total = 0
        for i in range(count):
            require(resp.readline(80).strip()==b"--frame" and
                    resp.readline(80).strip()==b"Content-Type: image/jpeg", "Invalid MJPEG header")
            size = int(resp.readline(80).split(b":")[1])
            require(0 < size < 4_000_000 and resp.readline(80) == b"\r\n" and
                    image_ok(resp.read(size)) and resp.read(2) == b"\r\n", "Invalid stream frame")
            if i == 0:
                start = time.monotonic()
            else:
                total += size
                if time.monotonic() - start >= 4:
                    break
        elapsed = max(.001, time.monotonic() - start)
    label = "Kiosk" if kiosk else "LAN before proxy"
    print(f"{label}: {i / elapsed:.1f} fps, {total * 8 / elapsed / 1e6:.2f} Mb/s ({i+1} frames)")
    return i / elapsed

def probe():
    opener = build_opener(ProxyHandler({}))
    opener.addheaders = list(KIOSK_HEADERS.items())
    with opener.open(BASE + "/snapshot.jpg?t=1", timeout=5) as resp:
        require(resp.getheader("Cross-Origin-Resource-Policy") == "cross-origin",
                "Snapshot blocked for Layer1. Update the camera service.")
        snap = resp.read(4_000_000)
        require(resp.getheader("Content-Type") == "image/jpeg" and image_ok(snap),
                "Invalid JPEG snapshot")
    local_fps = measure(opener, True)
    lan_fps = measure(build_opener(ProxyHandler({})), False)
    require(local_fps >= 15 and lan_fps >= 10, "Frame rate too low for the new profile.")
    print("PASS: 2028x1520 12-bit sensor, 640x480 MJPEG, latest-frame delivery.")

def start_and_check(action):
    ctl(action, UNIT_NAME)
    for attempt in range(16):
        try:
            probe()
            return
        except (OSError, HTTPException):
            if attempt == 15:
                raise
            time.sleep(1)

def camera(undo=False, repair=False):
    for path in (CAM_PATH, SERVICE):
        require(not path.is_symlink() and (not path.exists() or path.is_file()),
                "Unexpected path, left unchanged: " + str(path))
    require(not SERVICE.exists() or SERVICE.read_text() == UNIT,
            "Unrecognized camera unit, left unchanged.")
    old = CAM_PATH.read_text() if CAM_PATH.exists() else None
    legacy = old is not None and hashlib.sha256(old.encode()).hexdigest() in (
        LEGACY_SHA256, PAIRED_SHA256, PACED_720P_SHA256, FULL_FIELD_576P_SHA256)
    require(old in (None, CAMERA) or legacy, "Unrecognized camera script, left unchanged.")
    if undo:
        if SERVICE.exists():
            ctl("disable", "--now", UNIT_NAME)
            SERVICE.unlink()
            ctl("daemon-reload")
        CAM_PATH.unlink(missing_ok=True)
        print("Removed Layer1 camera service. Restore any camera URLs in Layer1 settings.")
        return
    active = (SERVICE.exists() and old is not None and
              ctl("is-active", "--quiet", UNIT_NAME, check=False).returncode == 0)
    if repair:
        require(active, "Expected the running managed IMX477 service. No changes made.")
    if active and legacy:
        compile(CAMERA, "layer1-imx477.py", "exec")
        print("Updating the local camera only. OctoPrint and the printer stay connected.", flush=True)
        write_file(CAM_PATH, CAMERA, 0o700)
        try:
            start_and_check("restart")
        except BaseException:
            print("Camera check failed. Restoring the previous service.", flush=True)
            write_file(CAM_PATH, old, 0o700)
            ctl("restart", UNIT_NAME)
            raise
        print("Refresh open camera views. On the touchscreen use More > System > Reload Screen.")
        return
    if active:
        probe()
        if not repair:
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
        start_and_check("start")
        ctl("enable", UNIT_NAME)
        print("Camera enabled for desktop login. Local access only.")
    except Exception:
        ctl("stop", UNIT_NAME, check=False)
        subprocess.run(["journalctl","--user","-b","-u",UNIT_NAME,"--no-pager","-n","18"])
        raise

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "repair", "verify", "undo"))
    action = parser.parse_args().action
    require(os.getuid() >= 1000 and (HOME/".config/octoprint-kiosk").is_dir(),
            "Use your paired desktop account without sudo.")
    if action == "verify":
        probe()
    else:
        camera(undo=action == "undo", repair=action == "repair")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("Stopped. " + str(exc))
