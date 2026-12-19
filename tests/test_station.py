"""Offline tests for station configuration. All camera and OctoPrint data is synthetic."""
import contextlib
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from test_project import ROOT, load_module

STATION = ROOT / "station"
BASE = (STATION / "Caddyfile.example").read_text(encoding="utf8")
LAN = "10.90.91.0/24"
ALLOWED = "127.0.0.1 ::1 " + LAN


class StationTests(unittest.TestCase):
    def setUp(self):
        self.w = load_module(STATION / "webcam.py")
        self.c = load_module(STATION / "camera.py")
        self.s = load_module(STATION / "slicer.py")
        self.proxy = self.w.edited(BASE, ALLOWED)
        self.log = self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_retry_invalid_startup_reply(self):
        k = load_module(ROOT / "maintenance/kiosk.py")
        path = MagicMock()
        path.stat.return_value.st_mode = stat.S_IFSOCK
        path.stat.return_value.st_uid = 1000
        path.name = "wayland-0"
        with (patch.object(k.os, "getuid", return_value=1000, create=True),
              patch.object(k.Path, "glob", return_value=[path]),
              patch.object(k.socket, "AF_UNIX", 1, create=True),
              patch.object(k.socket, "socket"),
              patch.object(k, "build_opener") as client):
            client.return_value.open.side_effect = http.client.BadStatusLine("Not found")
            self.assertFalse(k.ready({"XDG_RUNTIME_DIR": "/run/user/1000"}))
            client.return_value.open.assert_called_once()

    def test_keyring_is_opt_in(self):
        k = load_module(ROOT / "maintenance/kiosk.py")
        with (patch.object(k, "running", return_value=False),
              patch.object(k.os, "getuid", return_value=1000, create=True),
              patch.object(k, "ready", return_value=True),
              patch.object(k.shutil, "which", return_value="/usr/bin/chromium"),
              patch.object(k.os, "execve") as launch):
            for basic in (False, True):
                k.launch(basic)
                self.assertEqual("--password-store=basic" in launch.call_args.args[1], basic)

    def test_one_camera_local_only(self):
        namespace = {"__name__": "camera_for_testing"}
        exec(compile(self.c.CAMERA, "camera", "exec"), namespace)
        frames = namespace["frames"]
        frames.write(b"invalid")
        self.assertEqual(frames.seq, 0)
        jpeg = b"\xff\xd8" + b"x" * 200 + b"\xff\xd9"
        frames.write(jpeg + b"\0" * 8)
        self.assertEqual(frames.next_frame(0), (1, jpeg))
        self.w.check_jpeg(jpeg)
        with self.assertRaises(RuntimeError):
            self.w.check_jpeg(jpeg[:-2])
        self.assertIn('("127.0.0.1", 8080)', self.c.CAMERA)
        self.assertIn("NoNewPrivileges=yes", self.c.UNIT)

    def test_camera_full_field_mode_is_verified(self):
        ns = {"__name__": "camera_for_testing"}
        exec(self.c.CAMERA, ns)
        cam = MagicMock()
        cam.create_video_configuration.side_effect = lambda **options: options
        cam.camera_configuration.side_effect = lambda: cam.configure.call_args.args[0]
        ns["configure"](cam)
        config = cam.camera_configuration()
        self.assertEqual(config["sensor"], {"output_size": (2028, 1520), "bit_depth": 12})
        self.assertEqual(config["main"], {"size": (640, 480), "format": "YUV420"})
        self.assertEqual(config["controls"]["FrameDurationLimits"], (33333, 33333))
        config["sensor"]["output_size"] = (1332, 990)
        cam.camera_configuration.side_effect = lambda: config
        with self.assertRaisesRegex(RuntimeError, "full-field"):
            ns["configure"](cam)

    def test_unmanaged_camera_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            self.c.CAM_PATH = Path(folder) / "local.py"
            self.c.SERVICE = Path(folder) / "camera.service"
            self.c.CAM_PATH.write_text("existing")
            for undo in (True, False):
                with self.assertRaises(RuntimeError):
                    self.c.camera(undo=undo)
                self.assertEqual(self.c.CAM_PATH.read_text(), "existing")

    def test_slow_viewer_skips_frames_during_congestion(self):
        ns = {"__name__": "camera_for_testing"}
        exec(compile(self.c.CAMERA, "camera", "exec"), ns)
        frames = ns["frames"]
        def publish(n):
            frames.write(b"\xff\xd8" + bytes([n]) * 300 + b"\xff\xd9")
        publish(1)
        output = io.BytesIO()
        def wait(*args):
            if frames.seq != 1:
                return ([], [], [])
            for number in range(2, 62):
                publish(number)
            return ([], [sock], [])

        sock = object()
        with patch.object(ns["select"], "select", side_effect=wait):
            ns["stream"](sock, output, *frames.next_frame(0), 0)
        chunks = output.getvalue().split(ns["BOUNDARY"])
        self.assertEqual((chunks[0], chunks[-1]), (b"", b""))
        self.assertEqual(len(chunks), 4)
        self.assertEqual([c.split(b"\r\n\r\n")[1][2] for c in chunks[1:3]], [1, 61])

    def test_lan_budget_and_local_camera_are_independent(self):
        ns = {"__name__": "camera_for_testing"}
        exec(compile(self.c.CAMERA, "camera", "exec"), ns)
        with (patch.object(ns["select"], "select", return_value=([], [], [])),
              patch.dict(ns, time=MagicMock())):
            ns["time"].monotonic.return_value = 1
            for rate in (0, ns["LAN_BYTES_PER_SECOND"]):
                out = io.BytesIO()
                ns["stream"](object(), out, 1, b"x" * 35_000, rate)
                if not rate:
                    ns["time"].sleep.assert_not_called()
                else:
                    ns["time"].sleep.assert_called_once_with(len(out.getvalue()) / rate)

    def test_frame_older_than_freshness_limit_is_not_reused(self):
        ns = {"__name__": "camera_for_testing"}
        exec(compile(self.c.CAMERA, "camera", "exec"), ns)
        frames = ns["frames"]
        frames.write(b"\xff\xd8first\xff\xd9")
        frames.last -= .4
        with patch.object(frames.cv, "wait_for", side_effect=lambda predicate, timeout: predicate()):
            self.assertEqual(frames.next_frame(0), (0, None))

    def test_kiosk_camera_headers_and_frames(self):
        ns = {"__name__": "test_camera"}
        exec(compile(self.c.CAMERA, "camera", "exec"), ns)
        server = self.enterContext(ns["ThreadingHTTPServer"](("127.0.0.1", 0), ns["Handler"]))
        # Use a free port without changing the production Host check.
        port = server.server_port
        connect = socket.create_connection
        def local_connect(address, *args, **kwargs):
            self.assertEqual(address, ("127.0.0.1", 8080))
            return connect(server.server_address, *args, **kwargs)

        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        jpeg = b"\xff\xd8" + b"x" * 200 + b"\xff\xd9"
        done = threading.Event()
        def feed():
            while not done.wait(.03):
                ns["frames"].write(jpeg)
        threading.Thread(target=feed, daemon=True).start()
        self.addCleanup(done.set)
        with patch.object(socket, "create_connection", local_connect):
            self.c.probe()
        self.assertIn("PASS", self.log.getvalue())
        kiosk = {**self.c.KIOSK_HEADERS, "Host": "127.0.0.1:8080"}
        with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=3)) as conn:
            conn.request("GET", "/stream.mjpg", headers={"Host": kiosk["Host"], "Sec-Fetch-Site": "same-origin"})
            with conn.getresponse() as res:
                self.assertEqual(res.getheader("X-Camera-Delivery"), "latest")
                self.assertEqual(res.getheader("X-Camera-Bytes-Per-Second"), "375000")
                self.assertEqual(res.readline(), b"--frame\r\n")
        for headers, status, policy in (
            ({"Host": kiosk["Host"]}, 200, "same-site"),
            ({"Host": kiosk["Host"], "Sec-Fetch-Site": "same-origin",
              "Referer": "http://octoprint.local/"}, 200, "same-site"),
            (dict(kiosk, Referer=kiosk["Referer"] + "plugin/layer1/static/index.html"), 200, "cross-origin"),
            (dict(kiosk, Referer="http://127.0.0.1:50000/"), 200, "same-site"),
            (dict(kiosk, Referer=""), 200, "same-site"),
            ({**kiosk, "Sec-Fetch-Dest": "document"}, 200, "same-site"),
            ({**kiosk, "Sec-Fetch-Site": "cross-site"}, 403, None),
            (dict(kiosk, Host="example.org"), 403, None),
        ):
            with self.subTest(headers=headers):
                with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=3)) as conn:
                    conn.request("GET", "/snapshot.jpg?_=123", headers=headers)
                    with conn.getresponse() as res:
                        self.assertEqual(res.status, status)
                        self.assertEqual(res.getheader("Cross-Origin-Resource-Policy"), policy)
                        self.assertIsNone(res.getheader("Access-Control-Allow-Origin"))
                        if status == 200:
                            self.assertEqual(res.read(), jpeg)

    def test_camera_repair_rollback_and_repeat(self):
        c = self.c
        legacy = "previous managed camera\n"
        c.LEGACY_SHA256 = hashlib.sha256(legacy.encode()).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            c.CAM_PATH = Path(folder) / "local.py"
            c.SERVICE = Path(folder) / "camera.service"
            c.CAM_PATH.write_text(legacy)
            c.SERVICE.write_text(c.UNIT)
            with patch.object(c, "ctl") as ctl, patch.object(c, "probe") as probe:
                ctl.return_value.returncode = 1
                with self.assertRaisesRegex(RuntimeError, "running managed"):
                    c.camera(repair=True)
                ctl.return_value.returncode = 0
                probe.side_effect = RuntimeError("bad camera")
                with self.assertRaisesRegex(RuntimeError, "bad camera"):
                    c.camera(repair=True)
                self.assertEqual(c.CAM_PATH.read_text(), legacy)
                ctl.assert_called_with("restart", c.UNIT_NAME)
                probe.side_effect = None
                ctl.reset_mock()
                c.camera(repair=True)
                self.assertEqual(c.CAM_PATH.read_text(), c.CAMERA)
                ctl.assert_called_with("restart", c.UNIT_NAME)
                ctl.reset_mock()
                c.camera(repair=True)
                ctl.assert_called_once_with("is-active", "--quiet", c.UNIT_NAME, check=False)
                self.assertEqual(c.SERVICE.read_text(), c.UNIT)

    def test_lan_must_match_a_connected_private_subnet(self):
        addr = {"family": "inet", "scope": "global", "local": "10.90.91.8", "prefixlen": 24}
        dev = dict(ifname="eth0", flags=["UP"], addr_info=[addr])
        self.assertEqual(self.w.networks([dev], LAN), ALLOWED)
        for bad in (None, "0.0.0.0/0", "10.0.0.0/8", "10.90.92.0/24", "10.90.91.1/24",
                    "10.90.91.0/24\nrespond", "127.0.0.1/32", "::/0"):
            with self.subTest(lan=bad), self.assertRaises((RuntimeError, ValueError)):
                self.w.networks([dev], bad)
        for bad in (dict(dev, flags=[]), dict(dev, ifname="docker0")):
            with self.assertRaises(RuntimeError):
                self.w.networks([bad], LAN)

    def test_routes_repeat_undo_and_isolate_credentials(self):
        self.assertEqual(self.w.edited(self.proxy, ALLOWED), self.proxy)
        both = self.s.edited(self.proxy)
        self.assertEqual(self.s.edited(both), both)
        self.assertEqual(both.count("not remote_ip " + ALLOWED), 2)
        self.assertEqual(both.count("forward_auth 127.0.0.1:5000"), 2)
        for header in ("Cookie", "Authorization", "X-Api-Key"):
            for upstream in ("127.0.0.1:8080", self.s.APP + ":6868"):
                block = both.split("reverse_proxy " + upstream)[1].split("}")[0]
                self.assertIn("header_up -" + header, block)
        self.assertIn("uri /api/version?", both)
        self.assertIn("uri /api/access/groups?", both)
        self.assertEqual(self.s.edited(both, remove=True), self.proxy)
        self.assertEqual(self.w.edited(self.proxy, "", undo=True), BASE)
        with self.assertRaises(RuntimeError):
            self.w.edited(both, "", undo=True)

    def test_layer1_lan_preserves_existing_camera_and_slicer(self):
        w = self.w
        for original in (self.proxy, self.s.edited(self.proxy)):
            upgraded = w.layer1_config(original)
            self.assertEqual(w.layer1_config(upgraded), upgraded)
            self.assertEqual(w.layer1_config(upgraded, remove=True), original)
            self.assertEqual(upgraded.count("route /webcam/snapshot.jpg {"), 1)
            block = upgraded.split(w.LAYER_START)[1].split(w.LAYER_END)[0]
            self.assertIn("respond @octoCameraOffLan 403", block)
            self.assertIn("respond @octoCameraBadMethod 405", block)
            self.assertIn("forward_auth 127.0.0.1:5000 {", block)
            self.assertIn("uri /api/version?", block)
            self.assertIn("rewrite * /snapshot.jpg?", block)
            camera = block.split("reverse_proxy 127.0.0.1:8080 {")[1].split("}")[0]
            for header in ("Cookie", "Authorization", "X-Api-Key"):
                self.assertIn("header_up -" + header, camera)
            self.assertIn("not query rt_original=1", block)
            self.assertIn(w.LAN_MODULE, block)
            with self.assertRaises(RuntimeError):
                w.edited(upgraded, ALLOWED)
            with self.assertRaises(RuntimeError):
                w.layer1_config(upgraded.replace("rt_original=1", "other=1"), remove=True)
        for invalid in (BASE, self.proxy + w.LAYER_END, self.proxy + "route " + w.SNAPSHOT,
                        self.proxy.replace("not method GET", "not method HEAD")):
            with self.assertRaises(RuntimeError):
                w.layer1_config(invalid)

    def test_layer1_lan_rejects_anonymous_snapshot_with_query(self):
        w = self.w
        def source(path):
            if path.endswith("app.js"):
                return "cfg = deepMerge(defaults, data)"
            if "?" in path:
                return "export function deepMerge(base, over) {}"
            return w.LAN_MODULE
        with patch.object(w, "module_source", side_effect=source), patch.object(w, "status") as status:
            status.side_effect = [405, 403, 401]
            w.check_layer1(True)
            status.side_effect = [405, 403, 200]
            with self.assertRaisesRegex(RuntimeError, "Snapshot access"):
                w.check_layer1(True)

    def test_shortcut_uses_existing_proxy_without_changing_other_routes(self):
        w = self.w
        for original in (BASE, self.proxy, w.layer1_config(self.s.edited(self.proxy))):
            updated = w.shortcut_config(original)
            self.assertIn("@rtLayerEntry path /layer1 /layer1/\n", updated)
            self.assertIn("rewrite @rtLayerEntry /plugin/layer1/\n", updated)
            self.assertEqual(w.shortcut_config(updated), updated)
            self.assertEqual(w.shortcut_config(updated, remove=True), original)
        for bad in (BASE + BASE, BASE + "redir /layer1 /other", BASE + "handle /layer1/* {"):
            with self.assertRaises(RuntimeError):
                w.shortcut_config(bad)
        with patch.object(w, "status", side_effect=[403, 403, 403, 200]):
            w.check_shortcut()
        with patch.object(w, "status", side_effect=[403, 404]):
            with self.assertRaises(RuntimeError):
                w.check_shortcut()

    def test_layer1_lan_rolls_back_on_bad_reload(self):
        w = self.w
        original = self.s.edited(self.proxy).encode()
        with tempfile.TemporaryDirectory() as folder:
            w.CONFIG = Path(folder) / "Caddyfile"
            w.CONFIG.write_bytes(original)
            with (patch.object(w.os, "geteuid", return_value=0, create=True),
                  patch.object(w.socket, "gethostname", return_value="octoprint"),
                  patch.object(w.os, "chown", create=True), patch.object(w.os, "umask"),
                  patch.object(w, "run") as run, patch.object(w, "camera_check"),
                  patch.object(w, "status", return_value=403), patch.object(w, "verify"),
                  patch.object(w, "check_layer1", side_effect=[None, RuntimeError("module failure")])):
                # A regular file on the Pi must be root-owned. Simulate that check on other hosts.
                stat_path = Path.stat
                def simulated_stat(path, *args, **kwargs):
                    info = stat_path(path, *args, **kwargs)
                    if path == w.CONFIG:
                        info = os.stat_result((*info[:4], 0, *info[5:]))
                    return info
                with patch.object(Path, "stat", simulated_stat):
                    with self.assertRaisesRegex(RuntimeError, "module failure"):
                        w.on_pi("layer1")
                    self.assertEqual(w.CONFIG.read_bytes(), original)
                    self.assertEqual(sum(c.args[:2] == ("systemctl", "reload") for c in run.call_args_list), 2)

    def test_unknown_config_fails_closed(self):
        for bad in (BASE + BASE, BASE.replace("127.0.0.1", "localhost"), BASE + self.w.END,
                    BASE.replace("reverse_proxy", "# /webcam\n    reverse_proxy")):
            with self.assertRaises(RuntimeError):
                self.w.edited(bad, ALLOWED)
        for bad in (BASE, self.proxy + self.s.BEGIN, self.proxy.replace(LAN, "0.0.0.0/0"),
                    self.proxy.replace(LAN, self.s.SUBNET), self.proxy + "# /slicer"):
            with self.assertRaises((RuntimeError, ValueError)):
                self.s.edited(bad)

    def test_slicer_proxy_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            s = self.s
            s.CONFIG = Path(folder) / "Caddyfile"
            s.CONFIG.write_bytes(self.proxy.encode())
            with (patch.object(s.os, "chown", create=True),
                  patch.object(s.sp, "run", return_value=subprocess.CompletedProcess([], 0)),
                  patch.object(s, "run") as reload_cmd,
                  patch.object(s, "proxy_check", side_effect=RuntimeError("anonymous access"))):
                with self.assertRaisesRegex(RuntimeError, "anonymous"):
                    s.proxy()
                self.assertEqual(s.CONFIG.read_bytes(), self.proxy.encode())
                self.assertEqual(reload_cmd.call_count, 2)

    def test_check_never_pairs_or_replaces_a_connection(self):
        s = self.s
        with patch.object(s, "ask_key") as ask, patch.object(s, "app") as app:
            for records in ([], [dict(printer="test", kind="other", url="other")]):
                app.return_value = {"connections": records}
                with self.assertRaises(RuntimeError):
                    s.connect("test", "check", None)
            ask.assert_not_called()

    def test_pair_only_sends_key_to_connection_store_and_permission_check(self):
        s = self.s
        value = os.urandom(20).hex()
        calls = []
        def app(path, data=None, method=None):
            if path == "printer-connections":
                return {"connections": [] if not calls else
                        [dict(printer="profile:abc", kind="octoprint", url=s.BASE, has_secret=True)]}
            calls.append((path, method, dict(data)))
            return {"ok": True}
        with (patch.object(s, "app", side_effect=app),
              patch.object(s, "ask_key", return_value=value),
              patch.object(s, "request", return_value=(200, json.dumps({"permissions": ["ADMIN"]}).encode()))):
            s.connect("profile:abc", "pair", "operator")
        self.assertEqual(calls[0][:2], ("printer-connections/profile%3Aabc", "PUT"))
        self.assertEqual(calls[0][2]["key"], value)
        self.assertEqual(calls[1][0], "printer-connections/test")
        self.assertNotIn("key", calls[1][2])
        self.assertNotIn(value, self.log.getvalue())

    def test_live_home_backup_rollback_and_undo(self):
        h = load_module(STATION / "home.py")
        original = (h.SYNC + h.FALLBACK + "syncSnap(visible && camOn && !modelSide)").encode()
        with tempfile.TemporaryDirectory() as tmp, patch.object(h, "check_served") as check:
            path = Path(tmp) / "home.js"
            backup = Path(tmp) / "backup"
            path.write_bytes(original)
            check.side_effect = RuntimeError("stale module")
            with self.assertRaisesRegex(RuntimeError, "stale"):
                h.update(path, backup, False)
            self.assertEqual(path.read_bytes(), original)
            check.side_effect = None
            for _ in range(2):
                h.update(path, backup, False)
                self.assertEqual(backup.read_bytes(), original)
                self.assertEqual(path.read_bytes().count(b"function syncLive()"), 1)
                check.assert_called_with(path.read_bytes())
            h.update(path, backup, True)
            self.assertEqual(path.read_bytes(), original)
            path.write_bytes(b"new version")
            with self.assertRaisesRegex(RuntimeError, "changed"):
                h.update(path, backup, True)
            self.assertEqual(path.read_bytes(), b"new version")

    def test_display_check_detects_other_profiles_in_one_read_only_session(self):
        d = load_module(STATION / "display.py")
        browser = ["/usr/lib/chromium/chromium",
                   "--user-data-dir=" + str(Path.home() / ".config/octoprint-kiosk")]
        self.assertEqual(d.role(browser), "browser")
        self.assertEqual(d.role(browser + ["--type=gpu-process"]), "gpu-process")
        self.assertEqual(d.role(browser + ["--type=renderer"]), "renderer")
        for separator in (" ", "\0"):
            raw = separator.join(browser + ["--type=gpu-process"]) + "\0"
            self.assertEqual(d.role(d.arguments(raw)), "gpu-process")
        self.assertEqual(d.role(["chromium"]), "chromium (unclassified)")
        self.assertEqual(d.role(["chromium", "--user-data-dir=unrelated"]), "browser")
        self.assertEqual(d.role(["/usr/bin/other", "--type=renderer"]), "")
        with patch.object(d, "output", return_value="bytes_acked:2117 other:99 bytes_acked:322"):
            self.assertEqual(d.camera_bytes(), [2117, 322])
        r = load_module(STATION / "remote.py")
        with (patch.object(sys, "argv", ["remote.py", "user@octoprint.local", "display", "check"]),
              patch.object(r.subprocess, "run") as run):
            r.main()
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][-1], "/usr/bin/python3 -I -u -")
            self.assertEqual(run.call_args.kwargs["input"], r.TOOLS["display"].read_bytes())

    def test_live_upgrade_runs_camera_then_home_as_plugin_owner(self):
        r = load_module(STATION / "remote.py")
        with (patch.object(sys, "argv", ["remote.py", "user@octoprint.local", "camera", "live"]),
              patch.object(r.subprocess, "run") as run):
            r.main()
            transfer, execute = run.call_args_list
            camera = r.TOOLS["camera"].read_bytes()
            self.assertEqual(transfer.kwargs["input"], camera + r.TOOLS["home"].read_bytes())
            self.assertIn("head -c " + str(len(camera)), transfer.args[0][-1])
            self.assertIn("repair && sudo -u rt-octoprint /usr/bin/python3 -I -u - install < ",
                          execute.args[0][-1])

    def test_ssh_uses_known_host_and_quotes_arguments(self):
        r = load_module(STATION / "remote.py")
        account = "operator with space"
        with (patch.object(sys, "argv", ["remote.py", "user@octoprint.local", "slicer",
                                        "pair", "--user", account]),
              patch.object(r.subprocess, "run") as run):
            r.main()
            self.assertEqual(run.call_count, 2)
            transfer, execute = run.call_args_list
            self.assertIn("StrictHostKeyChecking=yes", transfer.args[0])
            self.assertIn("-T", transfer.args[0])
            self.assertIn("-t", execute.args[0])
            self.assertIn("sudo /usr/bin/python3 -I", execute.args[0][-1])
            self.assertEqual(shlex.split(execute.args[0][-1])[-1], account)

    @unittest.skipUnless(shutil.which("caddy"), "Caddy is checked in Linux CI")
    def test_caddy_accepts_templates(self):
        for content in (BASE, self.proxy, self.s.edited(self.proxy),
                        self.w.shortcut_config(self.w.layer1_config(self.s.edited(self.proxy)))):
            subprocess.run(["caddy", "validate", "--adapter", "caddyfile", "--config", "-"],
                           input=content, text=True, check=True, timeout=20)


if __name__ == "__main__":
    unittest.main()
