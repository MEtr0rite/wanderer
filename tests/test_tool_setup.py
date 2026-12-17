"""Exercise first-run setup with tiny in-memory packages and no network."""

import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import configure
import tool_setup as tools


def package(extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("source/entry.py", b"pass")
        archive.writestr("source/lib/helper.py", b"pass")
        if extra:
            archive.writestr(extra, b"invalid")
    content = buf.getvalue()
    return tools.Package(
        "sample",
        "https://example.org/sample.zip",
        hashlib.sha256(content).hexdigest(),
        "entry.py",
        "source/",
    ), content


class Response(io.BytesIO):
    def geturl(self):
        return "https://example.org/sample.zip"


class TestToolSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "工具 目录"
        self.pkg, self.data = package()

    def install(self):
        return tools.install(self.pkg, self.root, lambda _: None)

    def test_cache_and_repair(self):
        with patch.object(tools, "urlopen", return_value=Response(self.data)) as get:
            entry = self.install()
            self.assertEqual(entry.read_bytes(), b"pass")
            self.assertEqual(self.install(), entry)
            helper = entry.parent / "lib/helper.py"
            helper.write_bytes(b"oops")
            self.install()
            self.assertEqual(helper.read_bytes(), b"pass")
            self.assertEqual(len(list(self.root.glob(".backup-*"))), 1)
            get.assert_called_once()

    def test_bad_download_does_not_replace_installed_files(self):
        with patch.object(tools, "urlopen", return_value=Response(self.data)):
            entry = self.install()
        (self.root / "sample.zip").write_bytes(b"truncated")
        with (
            patch.object(tools, "urlopen", return_value=Response(b"invalid")),
            self.assertRaisesRegex(ValueError, "SHA-256"),
        ):
            self.install()
        self.assertEqual(entry.read_bytes(), b"pass")

    def test_failed_download_and_retry(self):
        with (
            patch.object(tools, "urlopen", side_effect=TimeoutError),
            self.assertRaisesRegex(RuntimeError, "GitHub"),
        ):
            self.install()
        self.assertEqual(list(self.root.iterdir()), [])
        with patch.object(tools, "urlopen", return_value=Response(self.data)):
            self.assertTrue(self.install().is_file())

    def test_reject_unsafe_archive(self):
        self.pkg, self.data = package("source/../outside.py")
        with (
            patch.object(tools, "urlopen", return_value=Response(self.data)),
            self.assertRaises(ValueError),
        ):
            self.install()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_manual_mode(self):
        with (
            patch.object(configure, "LIBRARY", self.root / "library.json"),
            patch.object(configure, "ensure_tools") as auto,
            patch.object(configure.subprocess, "run") as run,
        ):
            configure.build(self.root, ("vgmstream-cli.exe", "wwiser.py"), print)
            auto.assert_not_called()
            self.assertIn("wwiser.py", run.call_args.args[0])
            self.assertIn("vgmstream-cli.exe", run.call_args.args[0])
