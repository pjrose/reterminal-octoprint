"""No real SSH sessions, station credentials, printers or disk devices."""
import contextlib
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zipfile

from recovery import backup, image, source


def sample(size=64*1024*1024):
    mbr = bytearray(512)
    mbr[510:] = b"\x55\xaa"
    struct.pack_into("<B3xII", mbr, 450, 12, 1, 7)
    struct.pack_into("<B3xII", mbr, 466, 131, 8, size // 512)
    boot = bytes(mbr).ljust(4096, b"\0")
    info = dict(offset=len(boot), size=size, uuid=str(uuid.uuid4()), label="rootfs",
                boot_hash=hashlib.sha256(boot).hexdigest())
    return boot, info


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_host_and_destination(self):
        self.assertIn("StrictHostKeyChecking=yes", backup.ssh("pi@octoprint.local"))
        for value in ("-option", "pi@example;ls", "pi@host\n"):
            with self.assertRaises(ValueError):
                backup.ssh(value)
        with self.assertRaises(ValueError):
            backup.new_folder(backup.REPO / "private")

    def test_confirmation_is_case_insensitive_and_explicit(self):
        args = ["image.py", "pi@test", str(self.folder), "--skip-zip"]
        with (patch.object(sys, "argv", args), patch.object(image.sp, "run"),
              patch.object(image, "receive") as capture, patch.object(image, "build"),
              patch.object(image, "new_folder", return_value=self.folder),
              patch("builtins.input", side_effect=["", "yes", "idle", "IDLE"])):
            for _ in range(2):
                with self.assertRaises(SystemExit):
                    image.main()
            capture.assert_not_called()
            image.main()
            image.main()
            self.assertEqual(capture.call_count, 2)

    def test_zip_integrity_and_short_transfer(self):
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("metadata.json", '{"version":"2.0.3"}')
            f.writestr("basedir/config.yaml", "test")
            f.writestr("basedir/users.yaml", "test")
        payload = z.getvalue()
        sha = hashlib.sha256(payload).hexdigest().encode()
        with patch.object(backup.subprocess, "Popen") as spawn:
            proc = spawn.return_value.__enter__.return_value
            for name, data, rc, err in [("short", payload[:-30], 0, zipfile.BadZipFile),
                                        ("status", payload, 1, RuntimeError),
                                        ("ok", payload, 0, None)]:
                folder = self.folder / name
                folder.mkdir()
                proc.stdin = io.BytesIO()
                proc.stdout = io.BytesIO(sha+b"  /var/lib/reterminal-octo/.backup.abc123/octo.zip\n"+data)
                proc.wait.return_value = rc
                if err:
                    with self.assertRaises(err):
                        backup.receive_zip("pi@test", folder)
                    self.assertFalse((folder / "OctoPrint.zip").exists())
                else:
                    self.assertEqual(backup.receive_zip("pi@test", folder).read_bytes(), payload)
                    self.assertTrue((folder / "OctoPrint.zip.sha256").is_file())

    def test_non_mbr_wrong_partition_and_truncated_boot(self):
        boot, info = sample()
        self.assertEqual(source.partitions(boot[:512]), (info["offset"], info["size"]))
        for pos in (450, 466, 510):
            bad = bytearray(boot[:512])
            bad[pos] = 0
            with self.assertRaises(RuntimeError):
                source.partitions(bad)
        with self.assertRaises(RuntimeError):
            image.copy_boot(io.BytesIO(boot[:-1]), io.BytesIO(), info)
        with self.assertRaises(RuntimeError):
            image.copy_boot(io.BytesIO(boot), io.BytesIO(), dict(info, size=1))

    def test_binary_protocol_and_failure_before_publication(self):
        boot, info = sample()
        data = gzip.compress(bytes(range(256))*350)
        sha = hashlib.sha256(data).hexdigest().encode()
        with patch.object(image.sp, "Popen") as spawn:
            proc = spawn.return_value.__enter__.return_value
            for name, payload, rc in [("short", data[:20], 0), ("corrupt", data+b"0"*64, 0),
                                      ("exit", data+sha, 1), ("ok", data+sha, 0)]:
                folder = self.folder / name
                folder.mkdir()
                proc.stdin = io.BytesIO()
                proc.stdout = io.BytesIO(json.dumps(info).encode()+b"\n"+boot+payload)
                proc.wait.return_value = rc
                if name == "ok":
                    image.receive("pi@test", folder)
                    self.assertEqual((folder / "root.tar.gz").read_bytes(), data)
                    self.assertTrue((folder / "layout.json").exists())
                else:
                    with self.assertRaises((RuntimeError, ValueError)):
                        image.receive("pi@test", folder)
                    self.assertFalse((folder / "layout.json").exists())
                    self.assertFalse((folder / "root.tar.gz").exists())

    def test_remote_failure_takes_precedence_over_missing_checksum(self):
        boot, info = sample()
        with patch.object(image.sp, "Popen") as spawn:
            proc = spawn.return_value.__enter__.return_value
            proc.stdin = io.BytesIO()
            proc.stdout = io.BytesIO(json.dumps(info).encode()+b"\n"+boot+bytes(128))
            proc.wait.return_value = 1
            with self.assertRaisesRegex(RuntimeError, "Remote capture failed"):
                image.receive("pi@test", self.folder)
        self.assertFalse((self.folder / "layout.json").exists())
        self.assertFalse((self.folder / "root.tar.gz").exists())

    def test_tar_skips_mount_points_and_rejects_changed_files(self):
        stream = io.BytesIO()
        with (patch.object(Path, "read_text", return_value="Filename Type\n/var/swap file\n"),
              patch.object(source.sp, "Popen") as spawn):
            proc = spawn.return_value.__enter__.return_value
            proc.stdout = io.BytesIO(b"partial archive")
            proc.wait.return_value = 1
            with self.assertRaisesRegex(RuntimeError, "Root files changed"):
                source.send_root(stream)
        cmd = spawn.call_args.args[0]
        self.assertIn("--anchored", cmd)
        for path in ("dev", "proc", "sys", "run", "tmp", "var/tmp", "var/swap"):
            self.assertIn("--exclude=./" + path, cmd)
        # A failing tar can produce valid gzip, but must never emit a checksum.
        self.assertEqual(gzip.decompress(stream.getvalue()), b"partial archive")

    def test_restart_after_failed_copy(self):
        boot, info = sample()
        device = self.folder / "source"
        device.write_bytes(boot)
        units = ["octoprint.service", "docker.service"]
        with (patch.object(source.os, "sync", create=True),
              patch.object(source.sp, "run") as run,
              patch.object(source, "send_root", side_effect=BrokenPipeError)):
            run.return_value.returncode = 3
            with self.assertRaises(BrokenPipeError):
                source.capture(device, info, units, io.BytesIO())
            commands = [c.args[0] for c in run.call_args_list]
            self.assertEqual(commands[0][0], "systemd-run")
            self.assertEqual(commands[1], ["systemctl", "stop", *units])
            self.assertEqual(commands[-2], ["systemctl", "start", *units])
            self.assertTrue(commands[-1][-1].endswith(".timer"))

    def test_verify_image_rejects_wrong_identity_truncation_and_crc_failure(self):
        boot, info = sample(131072)
        root = bytearray(info["size"])
        root[1080:1082] = b"\x53\xef"
        root[1128:1144] = uuid.UUID(info["uuid"]).bytes
        p = self.folder / "test.img.gz"
        p.write_bytes(gzip.compress(boot+root))
        image.verify_image(p, info)
        with self.assertRaises(RuntimeError):
            image.verify_image(p, dict(info, uuid=str(uuid.uuid4())))
        for raw in (gzip.compress(boot+root[:-1]), gzip.compress(boot+root+b"extra"),
                    gzip.compress(boot+root)[:-4]):
            p.write_bytes(raw)
            with self.assertRaises((RuntimeError, EOFError, gzip.BadGzipFile)):
                image.verify_image(p, info)

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("mke2fs"),
                         "Build a small ext4 file on Linux CI")
    def test_build_real_ext4_without_mount_or_sudo(self):
        boot, info = sample()
        (self.folder / "boot.bin").write_bytes(boot)
        files = self.folder / "files"
        for path in ("etc/fstab", "etc/passwd", "var/lib/reterminal-octo/.octoprint/config.yaml"):
            p = files / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("fixture\n")
        for path in ("dev", "proc", "sys", "run", "tmp", "var/tmp", "boot/firmware", "usr/lib/sys"):
            (files / path).mkdir(parents=True)
            (files / path / "marker").write_text("fixture")
        data = subprocess.check_output(source.root_command(files, "Filename Type\n"))
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            names = archive.getnames()
            for path in ("dev", "proc", "sys", "run", "tmp", "var/tmp"):
                self.assertNotIn("./" + path, names)
                self.assertNotIn("./" + path + "/marker", names)
            self.assertIn("./boot/firmware", names)
            self.assertNotIn("./boot/firmware/marker", names)
            self.assertIn("./usr/lib/sys/marker", names)
        (self.folder / "root.tar.gz").write_bytes(gzip.compress(data))
        info["root_hash"] = backup.digest(self.folder / "root.tar.gz")
        (self.folder / "layout.json").write_text(json.dumps(info))
        with patch.object(image, "builder", return_value=["/bin/bash", "-s", "--"]):
            image.build(self.folder)
        self.assertTrue((self.folder / "reTerminal.img.gz.sha256").is_file())
        ext4 = self.folder / "check.ext4"
        with gzip.open(self.folder / "reTerminal.img.gz") as img, ext4.open("wb") as out:
            img.seek(len(boot))
            shutil.copyfileobj(img, out)
        modes = {"dev": "755", "proc": "555", "sys": "555", "run": "755",
                 "tmp": "1777", "var/tmp": "1777"}
        for path, mode in modes.items():
            stat = subprocess.check_output(["debugfs", "-R", "stat /" + path, ext4], text=True)
            self.assertIn("Type: directory", stat)
            self.assertRegex(stat, rf"Mode:\s+0*{mode}\b")
