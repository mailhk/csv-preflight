"""Exercise the public CLI using only the Python standard library."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("csv_preflight.py")


class PreflightTests(unittest.TestCase):
    def invoke(self, data, *args, status=0, source="-"):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(source), *args],
            input=data,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, (result.stdout, result.stderr))
        return result

    def report(self, data, *args, status=0):
        result = self.invoke(data, "--json", *args, status=status)
        return json.loads(result.stdout)

    def test_file_path_and_quoted_delimiters(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "city names.csv"
            original = b'city,notes\r\nTaipei,"a,b, and ""c"""\r\n'
            path.write_bytes(original)
            result = self.invoke(b"", "--json", source=path)
            self.assertEqual(path.read_bytes(), original)
        report = json.loads(result.stdout)
        self.assertEqual(report["columns"], 2)
        self.assertEqual(report["records"], 1)
        self.assertEqual(report["counts"], {})
        self.assertEqual(report["issues"], [])

    def test_encoding_and_separator_detection(self):
        for encoding, delimiter in [
            ("utf-8", ","),
            ("utf-8-sig", ";"),
            ("utf-16", "\t"),
            ("big5", "|"),
            ("gb18030", ","),
        ]:
            with self.subTest(encoding=encoding):
                args = [] if encoding.startswith("utf") else ["--encoding", encoding]
                data = f"城市{delimiter}人數\n香港{delimiter}25\n".encode(encoding)
                report = self.report(data, *args)
                self.assertEqual(report["delimiter"], delimiter)
                self.assertEqual(report["columns"], 2)
                self.assertEqual(report["records"], 1)
                self.assertEqual(report["counts"], {})

    def test_explicit_delimiter_overrides_detection(self):
        report = self.report(b"a,b|c,d,e\n1,2|3,4,5\n", "--delimiter", "pipe")
        self.assertEqual(report["delimiter"], "|")
        self.assertEqual(report["columns"], 2)

    def test_headers_are_trimmed_and_casefolded(self):
        report = self.report(" Straße ,STRASSE,  \nx,y,z\n".encode(), status=1)
        self.assertEqual(report["counts"], {"duplicate_header": 1, "empty_header": 1})
        for issue in report["issues"]:
            self.assertEqual((issue["line"], issue["severity"]), (1, "error"))

    def test_physical_lines_and_logical_records(self):
        data = b'name,note\r\nA,"one\r\n\r\ntwo"\r\n\r\nB\r\nC,x,y\r\n'
        report = self.report(data, "--delimiter", "comma", status=1)
        self.assertEqual(report["records"], 3)
        self.assertEqual(report["counts"], {"blank_record": 1, "width_mismatch": 2})
        self.assertCountEqual(
            [(i["line"], i["code"], i["severity"]) for i in report["issues"]],
            [(5, "blank_record", "warning"), (6, "width_mismatch", "error"),
             (7, "width_mismatch", "error")],
        )

    def test_spreadsheet_warnings_do_not_fail_the_command(self):
        data = (
            "id,number\n"
            "0,123456789012345\n"
            "00,1234567890123456\n"
            "0.25,012B\n"
            "０１,１２３４５６７８９０１２３４５６\n"
        )
        report = self.report(data.encode())
        self.assertEqual(report["counts"], {"leading_zero": 1, "long_integer": 1})
        for issue in report["issues"]:
            self.assertEqual((issue["line"], issue["severity"]), (3, "warning"))

    def test_limit_preserves_totals_and_failure_status(self):
        data = b"id,city\n001,X\n002,Y\n003\n"
        for limit in (0, 1):
            with self.subTest(limit=limit):
                report = self.report(data, "--max-issues", str(limit), status=1)
                self.assertEqual(len(report["issues"]), limit)
                self.assertEqual((report["errors"], report["warnings"]), (1, 3))
                self.assertEqual(report["counts"], {"width_mismatch": 1, "leading_zero": 3})
        self.invoke(data, "--max-issues", "-1", status=2)

    def test_strict_warnings(self):
        self.invoke(b"id\n007\n", "--fail-on-warning", status=1)
        self.invoke(b"id\n7\n", "--fail-on-warning")

    def test_multiline_record_across_sample_boundary(self):
        data = b'key;note\nA;"' + b"x" * 33000 + b'\nnext line"\nB\n'
        report = self.report(data, status=1)
        self.assertEqual(report["delimiter"], ";")
        self.assertEqual(report["records"], 2)
        self.assertEqual(report["counts"], {"width_mismatch": 1})
        self.assertEqual(report["issues"][0]["line"], 4)

    def test_bom_detection_and_quoted_header(self):
        for codec in ("utf-16", "utf-32", "utf-8-sig"):
            with self.subTest(codec=codec):
                data = '"area, city"|code\n"Hong Kong, HK"|HK\n'.encode(codec)
                report = self.report(data)
                self.assertEqual(report["encoding"], codec)
                self.assertEqual(report["delimiter"], "|")
                self.assertEqual(report["columns"], 2)

    def test_explicit_utf8_strips_signature(self):
        data = "id,id\n1,2\n".encode("utf-8-sig")
        report = self.report(data, "--encoding", "utf8", status=1)
        self.assertEqual(report["counts"], {"duplicate_header": 1})

    def test_empty_input(self):
        self.assertEqual(self.report(b"", status=1)["counts"], {"empty_file": 1})

    def test_unterminated_quote_points_to_start_of_record(self):
        data = b'a,b\nx,y\nz,"unfinished\nsecond line\n'
        report = self.report(data, "--delimiter", "comma", status=1)
        self.assertEqual(report["counts"], {"malformed_csv": 1})
        self.assertEqual(report["issues"][0]["line"], 3)

    def test_diagnostics_do_not_echo_input(self):
        for args in [(), ("--json",)]:
            with self.subTest(args=args):
                data = b"privateName,privateName\nprivateValue,0013579\n"
                result = self.invoke(data, *args, status=1)
                self.assertTrue(result.stdout)
                for marker in (b"privateName", b"privateValue", b"0013579"):
                    self.assertNotIn(marker, result.stdout + result.stderr)

    def test_read_and_encoding_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing.csv"
            results = [
                self.invoke(b"", status=2, source=missing),
                self.invoke(b"city\nprivateValue\xff\n", status=2),
                self.invoke(b"city\n", "--encoding", "no-such-codec", status=2),
            ]
        for result in results:
            self.assertTrue(result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertNotIn(b"privateValue", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
