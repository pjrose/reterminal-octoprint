"""Offline tests for station configuration. All camera and OctoPrint data is synthetic."""
import contextlib
import http.client
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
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

    def test_unmanaged_camera_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            self.c.CAM_PATH = Path(folder) / "local.py"
            self.c.SERVICE = Path(folder) / "camera.service"
            self.c.CAM_PATH.write_text("existing")
            for undo in (True, False):
                with self.assertRaises(RuntimeError):
                    self.c.camera(undo=undo)
                self.assertEqual(self.c.CAM_PATH.read_text(), "existing")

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
        for content in (BASE, self.proxy, self.s.edited(self.proxy)):
            subprocess.run(["caddy", "validate", "--adapter", "caddyfile", "--config", "-"],
                           input=content, text=True, check=True, timeout=20)


if __name__ == "__main__":
    unittest.main()
