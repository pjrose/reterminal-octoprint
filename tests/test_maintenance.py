"""Exercise the reTerminal helpers without touching a printer, desktop or real policy."""
from contextlib import redirect_stdout
import io
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_project import ROOT, load_module


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(redirect_stdout(io.StringIO()))
        self.k = load_module(ROOT / "maintenance/kiosk.py")
        self.p = load_module(ROOT / "maintenance/power.py")
        self.c = load_module(ROOT / "maintenance/check.py")
        self.k.CONFIG = self.root
        self.k.PROFILE = self.root / "profile"
        self.k.PROFILE.mkdir()
        self.p.RULE = self.root / "test.rules"

    def test_disabled_or_running_kiosk_does_not_launch(self):
        with patch.object(self.k, "ready") as ready, patch.object(self.k, "running") as active:
            active.return_value = True
            self.k.launch()
            active.return_value = False
            (self.root / "disable-octo-kiosk").touch()
            self.k.launch()
            ready.assert_not_called()

    def test_reuse_profile_wait_for_layer1(self):
        with (patch.object(self.k, "running", return_value=False),
              patch.object(self.k.os, "getuid", return_value=1000, create=True),
              patch.object(self.k, "ready", side_effect=[False, True]),
              patch.object(self.k.time, "sleep") as sleep,
              patch.object(self.k.shutil, "which", return_value="/usr/bin/chromium"),
              patch.object(self.k.os, "execve") as start):
            self.k.launch()
            sleep.assert_called_once_with(3)
            argv = start.call_args.args[1]
            self.assertIn("--user-data-dir=" + str(self.k.PROFILE), argv)
            self.assertIn("--ozone-platform=wayland", argv)
            self.assertEqual(argv[-1], self.k.URL)

    def test_slow_start_and_early_exit(self):
        with (patch.object(self.k.time, "sleep"),
              patch.object(self.k, "running") as running,
              patch.object(self.k.sp, "run") as status):
            status.return_value.returncode = 0
            running.side_effect = [False] * 45 + [True, True]
            self.k.wait_for_browser()
            self.assertGreaterEqual(status.call_count, 8)
            status.return_value.returncode = 3
            running.side_effect = None
            running.return_value = False
            with self.assertRaisesRegex(RuntimeError, "Launcher exited"):
                self.k.wait_for_browser()

    def test_undo_leaves_custom_user_entry_untouched(self):
        self.k.ENTRY = self.root / "custom.desktop"
        self.k.ENTRY.write_text("user content")
        self.k.SCRIPT = self.root / "script"
        with (patch.object(self.k.os, "getuid", return_value=1000, create=True),
              patch.object(sys, "argv", ["kiosk.py", "undo"]),
              self.assertRaisesRegex(RuntimeError, "Custom file")):
            self.k.main()
        self.assertEqual(self.k.ENTRY.read_text(), "user content")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux Chromium symlink semantics")
    def test_previous_host_recovery_preserves_profile_and_refuses_live_and_shared(self):
        profile = self.k.PROFILE
        pairing = profile / "Local State"
        pairing.write_text("keep")
        lock = profile / "SingletonLock"
        lock.symlink_to("old-name-123")
        (profile / "SingletonSocket").symlink_to("/nonexistent/socket")
        (profile / "SingletonCookie").symlink_to("cookie")
        with (patch.object(self.k.socket, "gethostname", return_value="new-name"),
              patch.object(self.k, "running") as active,
              patch.object(self.k.sp, "check_output") as fs):
            self.assertEqual(self.c.profile_lock(lock), "different-hostname")
            for wrong in (None, "someone-else"):
                with self.assertRaisesRegex(RuntimeError, "Different host"):
                    self.k.recover(wrong)
            fs.return_value = "nfs"
            with self.assertRaisesRegex(RuntimeError, "local filesystem"):
                self.k.recover("old-name")
            fs.return_value = "ext4"
            active.return_value = True
            with self.assertRaisesRegex(RuntimeError, "using this profile"):
                self.k.recover("old-name")
            self.assertTrue(lock.is_symlink())
            active.return_value = False
            self.k.recover("Old-Name")
            self.k.recover("old-name")
            self.assertFalse(lock.is_symlink())
            self.assertEqual(len(list(profile.glob("old-host-*/Singleton*"))), 3)
            self.assertEqual(pairing.read_text(), "keep")

    def test_custom_policy_preserved(self):
        self.p.RULE.write_text("existing")
        for action in ("install", "undo"):
            with self.assertRaisesRegex(RuntimeError, "custom rule"):
                self.p.apply(action)
        self.assertEqual(self.p.RULE.read_text(), "existing")

    def test_permission_checks_never_execute_poweroff(self):
        with (patch.object(self.p, "service_subject", return_value="200,3000,999"),
              patch.object(self.p.sp, "run") as run):
            run.side_effect = [subprocess.CompletedProcess([], rc) for rc in (0, 0, 1, 2)]
            self.p.verify()
            commands = [call.args[0] for call in run.call_args_list]
            self.assertTrue(all(cmd[0] == "pkcheck" for cmd in commands))
            self.assertEqual([cmd[2].split(".")[-1] for cmd in commands],
                             ["power-off", "power-off-multiple-sessions",
                              "reboot", "power-off-ignore-inhibit"])

    @unittest.skipUnless(shutil.which("node"), "Node is needed to exercise the polkit rule")
    def test_policy_scope(self):
        harness = """
        const assert = require("node:assert/strict");
        let check;
        const polkit = {addRule: fn => check = fn, Result: {YES: "yes"}};
        """ + self.p.POLICY + """
        const actions = ["power-off", "power-off-multiple-sessions", "reboot",
                         "power-off-ignore-inhibit", "suspend", "reboot-multiple-sessions"];
        for (const user of ["rt-octoprint", "root", "desktop"])
          for (const system_unit of ["octoprint.service", "other.service", undefined])
            for (const no_new_privileges of [true, false, undefined])
              for (const action of actions) {
                const allowed = user === "rt-octoprint" && system_unit === "octoprint.service"
                                && no_new_privileges && actions.indexOf(action) < 2;
                const answer = check({id: "org.freedesktop.login1." + action},
                                     {user, system_unit, no_new_privileges});
                assert.equal(answer, allowed ? "yes" : undefined);
              }
        const caller = {user: "rt-octoprint", pid: 42};
        const action = {id: "org.freedesktop.login1.power-off"};
        const group = "0::/system.slice/octoprint.service";
        for (const [cg, status, again, result] of [
            [group, "NoNewPrivs: 1", group, "yes"],
            [group, "NoNewPrivs: 0", group, undefined],
            [group, "NoNewPrivs: 1", "other", undefined],
            ["0::/system.slice/other.service", "NoNewPrivs: 1", group, undefined]
        ]) {
            const output = [cg, status, again];
            polkit.spawn = () => output.shift();
            assert.equal(check(action, caller), result);
        }
        polkit.spawn = () => { throw Error("not accessible"); };
        assert.equal(check(action, caller), undefined);
        """
        subprocess.run(["node", "-"], input=harness, text=True, check=True, timeout=10)

    def test_failed_policy_is_rolled_back_and_undo_is_idempotent(self):
        if sys.platform == "win32":
            # The Windows workspace disallows hard links. Linux CI uses the real operation.
            def emulate_link(source, dest):
                with dest.open("xb") as stream:
                    stream.write(source.read_bytes())
            self.enterContext(patch.object(self.p.os, "link", side_effect=emulate_link))
            self.enterContext(patch.object(Path, "samefile", return_value=True))
        with (patch.object(self.p, "service_subject", return_value="200,3000,999"),
              patch.object(self.p.sp, "run"), patch.object(self.p, "verify") as verify,
              patch.object(Path, "is_file", return_value=True)):
            verify.side_effect = RuntimeError("denied")
            with self.assertRaisesRegex(RuntimeError, "denied"):
                self.p.apply("install")
            self.assertFalse(self.p.RULE.exists())
            verify.side_effect = None
            self.p.apply("install")
            self.p.apply("install")
            self.assertEqual(self.p.RULE.read_text(), self.p.POLICY)
            self.p.apply("undo")
            self.p.apply("undo")
            self.assertFalse(self.p.RULE.exists())


if __name__ == "__main__":
    unittest.main()
