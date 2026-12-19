"""Offline checks. No SSH, device writes, OctoPrint instance or CAD install required."""
import base64
import contextlib
import gzip
import importlib.util
import io
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BuildTests(unittest.TestCase):
    def test_boot_payload_matches_source(self):
        builder = load_module(ROOT / "setup/prepare.py")
        boot = builder.config()
        self.assertTrue(boot.startswith(b"#cloud-config\n"))
        self.assertIn(b"/usr/local/sbin/reterminal-octo, setup ]", boot)
        encoded = next(line.split()[1] for line in boot.splitlines()
                       if line.strip().startswith(b"content:"))
        payload = gzip.decompress(base64.b64decode(encoded, validate=True))
        source = (ROOT / "setup/setup.py").read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(payload, source)
        self.assertLessEqual(len(boot), 2 * builder.CLUSTER)

    def test_reject_wrong_image_before_writing(self):
        builder = load_module(ROOT / "setup/prepare.py")
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "bad.img"
            image.write_bytes(b"dummy")
            with patch.object(builder, "SIZE", 5):
                with self.assertRaisesRegex(ValueError, "Wrong base file"):
                    builder.patch(image)
            self.assertEqual(image.read_bytes(), b"dummy")


class TimerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.enterContext(patch("os.getuid", return_value=1000, create=True))
        self.enterContext(patch("os.kill"))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        timer = load_module(ROOT / "display/timer.py")
        self.timer = timer
        timer.RUN = timer.HOME = root
        timer.DESKTOP = root / "autostart/test.desktop"
        timer.BIN = root / "bin/test"
        timer.PID = root / "pid"
        timer.LOG = root / "log"
        timer.MODE = "install"

    def test_install_twice_and_undo(self):
        t = self.timer
        self.enterContext(patch.object(t, "display", return_value=({}, "DSI-1")))
        self.enterContext(patch.object(t, "conf"))
        self.enterContext(patch.object(t.os, "access", return_value=True))
        self.enterContext(patch.object(t.time, "sleep"))
        self.enterContext(patch.object(t, "proc_args",
                                       side_effect=lambda pid: t.command("DSI-1") if pid == 123 else []))
        process = self.enterContext(patch.object(t.sp, "Popen"))
        process.return_value.pid = 123
        process.return_value.poll.return_value = None
        t.main()
        t.main()
        process.assert_called_once()
        self.assertEqual(t.prev(), 123)
        self.assertIn("timeout 1800", t.BIN.read_text())
        self.assertIn("--on DSI-1", t.BIN.read_text())
        self.assertIn("--off DSI-1", t.BIN.read_text())
        t.MODE = "undo"
        t.main()
        t.os.kill.assert_called_once_with(123, 15)
        self.assertFalse(any(p.exists() for p in (t.BIN, t.DESKTOP, t.PID)))

    def test_preserve_unrelated_autostart(self):
        t = self.timer
        t.DESKTOP.parent.mkdir()
        t.DESKTOP.write_text("unrelated")
        t.MODE = "undo"
        with self.assertRaisesRegex(RuntimeError, "left alone"):
            t.main()
        self.assertEqual(t.DESKTOP.read_text(), "unrelated")


class PrintTests(unittest.TestCase):
    def test_published_plates(self):
        self.check_plates(ROOT / "stand/PrusaSlicer")

    def test_rev_e_plates(self):
        self.check_plates(ROOT / "stand/PrusaSlicer/RevE", ("Low-E", "TallPlug-E"))
        folder = ROOT / "stand/RevE/kit"
        if folder.exists():
            self.check_plates(folder, ("Low-E", "TallPlug-E"))

    def test_rebuilt_plates(self):
        folder = ROOT / "stand/Source/kit"
        if folder.exists():
            self.check_plates(folder)

    def check_plates(self, folder, sizes=("Direct51", "Direct60", "Aligned39")):
        ns = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
        for size in sizes:
            labels_to_test = ["Check", "Stand"]
            if size in ("Aligned39", "Low-E", "TallPlug-E"):
                labels_to_test.append("Bridge")
            for label in labels_to_test:
                count = 3 if label == "Stand" else 1
                name = f"{label}-{size}.3mf"
                with self.subTest(plate=name):
                    with zipfile.ZipFile(folder / name) as archive:
                        self.assertCountEqual(archive.namelist(), [
                            "[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"])
                        self.assertIsNone(archive.testzip())
                        model = ET.fromstring(archive.read("3D/3dmodel.model"))
                    self.assertEqual(model.get("unit"), "millimeter")
                    parts = {item.get("id"): item for item in model.find(ns + "resources")}
                    items = list(model.find(ns + "build"))
                    self.assertEqual(len(items), count)
                    labels = []
                    for item in items:
                        part = parts[item.get("objectid")]
                        labels.append(part.get("name"))
                        self.assertGreater(len(part.find(ns + "mesh").find(ns + "triangles")), 0)
                    expected = (["Bridge-" + size, "Runner 1", "Runner 2"]
                                if count == 3 else [label + "-" + size])
                    self.assertCountEqual(labels, expected)


if __name__ == "__main__":
    unittest.main()
