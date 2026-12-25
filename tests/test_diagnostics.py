"""Exercise the receiver log and the USB report reader without a board."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import zlib

from host.board import open_board, read_diagnostics


class DiagnosticTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc"), "The firmware log test needs a native C compiler")
    def test_receiver_history(self):
        root = Path(__file__).resolve().parents[1]
        src = root / "appliance/main"
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "diagnostics"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", src,
                            src / "diagnostics.c", root / "tests/diagnostics_test.c", "-o", exe], check=True)
            subprocess.run([exe], check=True)

    def test_usb_probe_skips_classroom(self):
        serial = Mock()
        port = serial.Serial.return_value
        port.timeout = 1
        port.in_waiting = 20
        port.read.return_value = b"joining \n"
        with patch.dict("sys.modules", serial=serial):
            self.assertIs(open_board("COM3", diagnostics=True), port)
        port.write.assert_called_once_with(b"\nADDRESS\n")

    def test_usb_retry(self):
        report = b"NeoLab diagnostics\r1.020  NEO 1 /sendfile SDTP 200\r"
        line = report + b"#%08x\n" % zlib.crc32(report)
        port = Mock(spec=["write", "read_until", "reset_input_buffer"])
        port.read_until.side_effect = [b"partial", line.replace(b"200", b"400"), line]
        self.assertEqual(read_diagnostics(port), report.decode().replace("\r", "\n"))
        port.reset_input_buffer.assert_called_once()
        self.assertEqual(port.write.call_count, 3)
        port.write.assert_called_with(b"DIAG\n")

    def test_usb_refuses_unrelated_response(self):
        port = Mock(spec=["write", "read_until", "reset_input_buffer"])
        port.read_until.return_value = b"ERROR#%08x\n" % zlib.crc32(b"ERROR")
        with self.assertRaisesRegex(ValueError, "firmware version"):
            read_diagnostics(port)
