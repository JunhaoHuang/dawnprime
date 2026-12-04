from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import tempfile
import unittest

import check_kats as kat


class KnownAnswerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.scheme = "DAWN_Prime_128"
        cls.directory = kat.ROOT / "kat"
        cls.rsp = (cls.directory / f"{cls.scheme}.rsp").read_text(encoding="ascii")
        cls.records = kat.load_reference(cls.directory, cls.scheme)

    def capture(self, rsp: str | None = None) -> str:
        return kat.START + "\n" + (self.rsp if rsp is None else rsp) + "#\n"

    def test_both_reference_files_have_100_complete_cases(self) -> None:
        for scheme in kat.SCHEMES:
            with self.subTest(scheme=scheme):
                records = kat.load_reference(self.directory, scheme)
                self.assertEqual(len(records), 100)
                kat.compare_records(records, kat.parse_rsp(kat.render_rsp(records, scheme), scheme))

    def test_serial_crlf_and_preamble_are_accepted(self) -> None:
        capture = "serial connection opened\n" + self.capture()
        records = kat.parse_capture(capture.replace("\n", "\r\n"), self.scheme)
        kat.compare_records(self.records, records)

    def test_every_field_is_checked_against_the_reference(self) -> None:
        for field in kat.FIELDS:
            with self.subTest(field=field):
                records = deepcopy(self.records)
                value = records[0][field]
                records[0][field] = bytes([value[0] ^ 1]) + value[1:]
                with self.assertRaises(ValueError):
                    actual = kat.parse_capture(self.capture(kat.render_rsp(records, self.scheme)), self.scheme)
                    kat.compare_records(self.records, actual)

    def test_matching_encapsulation_and_decapsulation_is_not_sufficient(self) -> None:
        records = deepcopy(self.records)
        secret = records[0]["ss"]
        changed = bytes([secret[0] ^ 1]) + secret[1:]
        records[0]["ss"] = records[0]["ss_dec"] = changed
        actual = kat.parse_capture(self.capture(kat.render_rsp(records, self.scheme)), self.scheme)
        with self.assertRaisesRegex(ValueError, "count 0: ss differs"):
            kat.compare_records(self.records, actual)

    def test_missing_completion_marker_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "completion marker"):
            kat.parse_capture(self.capture().removesuffix("#\n"), self.scheme)

    def test_partial_run_with_completion_marker_is_rejected(self) -> None:
        rsp = kat.render_rsp(self.records[:-1], self.scheme)
        with self.assertRaisesRegex(ValueError, "100 complete"):
            kat.parse_capture(self.capture(rsp), self.scheme)

    def test_duplicate_or_reordered_count_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "out-of-order count 1"):
            kat.parse_capture(self.capture(self.rsp.replace("count = 1\n", "count = 0\n", 1)), self.scheme)

    def test_wrong_scheme_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "incorrect KAT header"):
            kat.parse_capture(self.capture(), "DAWN_Prime_256")

    def test_faults_extra_runs_and_trailing_output_are_rejected(self) -> None:
        for capture in (self.capture().replace("#\n", "ERROR\n#\n"),
                        self.capture() + self.capture(), self.capture() + "HardFault_Handler\n"):
            with self.subTest(ending=capture[-100:]), self.assertRaises(ValueError):
                kat.parse_capture(capture, self.scheme)

    def test_nonhex_or_short_field_is_rejected(self) -> None:
        for value in ("ZZ", "00"):
            rsp = self.rsp.replace("seed = " + self.records[0]["seed"].hex().upper(), "seed = " + value, 1)
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "invalid seed"):
                kat.parse_capture(self.capture(rsp), self.scheme)

    def test_reference_checksum_detects_modified_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "manifest.json").write_bytes((self.directory / "manifest.json").read_bytes())
            (directory / f"{self.scheme}.rsp").write_text(self.rsp + "\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "reference checksum mismatch"):
                kat.load_reference(directory, self.scheme)

    def test_capture_cli_returns_failure_for_a_changed_public_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            capture = Path(temporary) / "uart.log"
            capture.write_text(self.capture(), encoding="ascii")
            args = ["--scheme", self.scheme, "--capture", str(capture)]
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(kat.main(args), 0)
            records = deepcopy(self.records)
            pk = records[0]["pk"]
            records[0]["pk"] = bytes([pk[0] ^ 1]) + pk[1:]
            capture.write_text(self.capture(kat.render_rsp(records, self.scheme)), encoding="ascii")
            stderr = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(stderr):
                self.assertEqual(kat.main(args), 1)
            self.assertIn("count 0: pk differs", stderr.getvalue())

    def test_generation_cannot_overwrite_reference_directory(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
            kat.main(["--generate", str(self.directory)])
        self.assertEqual(result.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
