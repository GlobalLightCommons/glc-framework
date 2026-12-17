import os
import tempfile
import unittest

from glc_validator import read_tabular_file


class TabularHeaderDetectionTests(unittest.TestCase):
    def make_file(self, text):
        temporary = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
        temporary.write(text)
        temporary.close()
        self.addCleanup(lambda: os.path.exists(temporary.name) and os.unlink(temporary.name))
        return temporary.name

    def test_explicit_header_row_skips_preamble(self):
        path = self.make_file(
            "Device export\nGenerated 2026-07-16\ntimestamp,illuminance\n2026-07-16 08:00:00,10.5\n"
        )

        headers, rows, error = read_tabular_file(
            path,
            "csv",
            "utf-8",
            header_row_hint=3,
            declared_headers=["timestamp", "illuminance"],
        )

        self.assertIsNone(error)
        self.assertEqual(headers, ["timestamp", "illuminance"])
        self.assertEqual(rows[0]["illuminance"], "10.5")

    def test_declared_columns_detect_header_after_preamble(self):
        path = self.make_file(
            "Device,ABC123\nOperator,Researcher\ntimestamp,illuminance\n2026-07-16 08:00:00,10.5\n"
        )

        headers, rows, error = read_tabular_file(
            path,
            "csv",
            "utf-8",
            declared_headers=["timestamp", "illuminance"],
        )

        self.assertIsNone(error)
        self.assertEqual(headers, ["timestamp", "illuminance"])
        self.assertEqual(len(rows), 1)

    def test_decimal_commas_do_not_override_the_header_delimiter(self):
        for delimiter in (";", "\t", ","):
            with self.subTest(delimiter=delimiter):
                header = delimiter.join(["light", "temperature"])
                row = '"1,25","24,49"' if delimiter == "," else delimiter.join(["1,25", "24,49"])
                path = self.make_file(f"Device export\n{header}\n{row}\n{row}\n")
                headers, rows, error = read_tabular_file(
                    path, "txt", "utf-8", declared_headers=["light", "temperature"]
                )
                self.assertIsNone(error)
                self.assertEqual(headers, ["light", "temperature"])
                self.assertEqual(rows, [{"light": "1,25", "temperature": "24,49"}] * 2)

    def test_out_of_range_header_row_is_reported(self):
        path = self.make_file("timestamp,illuminance\n2026-07-16 08:00:00,10.5\n")

        _, _, error = read_tabular_file(path, "csv", "utf-8", header_row_hint=5)

        self.assertIn("out of range", error)

    def test_row_width_issues_are_aggregated_while_rows_remain_readable(self):
        path = self.make_file(
            "timestamp,illuminance,temperature\n"
            "2026-07-16 08:00:00,10.5\n"
            "2026-07-16 08:01:00,11.0,22.1,ignored\n"
            "2026-07-16 08:02:00,12.0,22.2\n"
        )
        row_width_issues = []

        headers, rows, error = read_tabular_file(
            path,
            "csv",
            "utf-8",
            declared_headers=["timestamp", "illuminance", "temperature"],
            row_width_issues=row_width_issues,
        )

        self.assertIsNone(error)
        self.assertEqual(headers, ["timestamp", "illuminance", "temperature"])
        self.assertEqual(rows[0]["temperature"], "")
        self.assertNotIn("ignored", rows[1].values())
        self.assertEqual(
            row_width_issues,
            [
                {"kind": "too_few", "count": 1, "rows": [2], "expected": 3},
                {"kind": "too_many", "count": 1, "rows": [3], "expected": 3},
            ],
        )


if __name__ == "__main__":
    unittest.main()
