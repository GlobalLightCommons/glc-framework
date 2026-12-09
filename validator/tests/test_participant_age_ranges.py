import contextlib
import csv
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import glc_validator

ROOT = Path(__file__).resolve().parents[1]


class ParticipantAgeRangeTests(unittest.TestCase):
    def validate_age(self, age, version="3.2.0"):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            package = directory / "package"
            shutil.copytree(ROOT / f"tests/fixtures/schema-{version}/pass", package)
            participants = package / "data/participants.csv"
            with participants.open(newline="") as handle:
                reader = csv.DictReader(handle)
                fields, rows = reader.fieldnames, list(reader)
            rows[0]["participant_age"] = age
            with participants.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
            report_path = directory / "validation.json"
            with patch.dict(os.environ, {"VALIDATION_JSON": str(report_path),
                                        "VALIDATION_MANIFEST": str(directory / "manifest.json")}):
                with contextlib.redirect_stdout(io.StringIO()):
                    code = glc_validator.validate_crossrefs(str(package / "datapackage.json"))
            return code, json.loads(report_path.read_text())

    def test_exact_bounded_and_one_sided_ages_pass_full_pipeline(self):
        for value in ("0", "35", "120", "18-25", "26 - 30", "56- 60", "35-35", "0-120", "65-inf", "0-inf", "120-inf"):
            with self.subTest(value=value):
                code, report = self.validate_age(value)
                self.assertEqual(code, 0, report["errors"])
                self.assertEqual(report["coverage"]["recordings"], "pass")

    def test_invalid_or_missing_ages_fail(self):
        for value in ("", "-1", "121", "35.5", "26.5-30", "30-26", "65-121", "121-inf", "inf", "inf-65", "65-", "65+", "65-Infinity", "65-Inf", "26–30", "1e2", "unknown", "9" * 5000):
            with self.subTest(value=value):
                code, report = self.validate_age(value)
                self.assertEqual(code, 1)
                self.assertTrue(any("participant_age" in str(e) for e in report["errors"]), report["errors"])
                self.assertEqual(report["coverage"]["recordings"], "not_assessed")

    def test_schema_four_preserves_age_range_validation(self):
        for value in ("26-30", "65-inf", "35"):
            code, report = self.validate_age(value, "4.0.0")
            self.assertEqual(code, 0, report)
        for value in ("30-26", "121-inf", "9" * 5000):
            code, report = self.validate_age(value, "4.0.0")
            self.assertEqual(code, 1, report)

    def test_historical_schema_still_requires_exact_age(self):
        for value in ("26-30", "65-inf"):
            code, report = self.validate_age(value, "3.1.0")
            self.assertEqual(code, 1, report)


if __name__ == "__main__":
    unittest.main()
