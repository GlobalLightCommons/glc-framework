"""Validate the actual desktop/mobile browser-exported ZIPs with synthetic recordings.

Run from the repository root:
    python builder/tests/validate-template-export.py /path/printed/by/browser/test
"""
import json
import os
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "validator"))
import glc_validator


def main():
    output = Path(sys.argv[1]).resolve()
    for viewport in ("desktop", "mobile"):
        package = output / f"{viewport}-package"
        with zipfile.ZipFile(output / f"{viewport}-package.zip") as archive:
            archive.extractall(package)
        datasets = json.loads((package / "data/datasets.json").read_text())
        assert len(datasets) == 20
        assert sum(len(record["dataset_file"]) for record in datasets) == 40
        paths = [name for record in datasets for group in record["dataset_file"] for name in group["dataset_file_names"]]
        assert len(set(paths)) == 40, "Distinct participant recordings must have distinct package paths"
        assert "files/P002/light.csv" in paths, "Custom destination must survive ZIP export"
        assert len({record["dataset_crossref"]["dataset_crossref_participant_id"] for record in datasets}) == 20
        for record in datasets:
            for group in record["dataset_file"]:
                kind = "activity" if "accelerometry" in group["dataset_file_modality"] else "light"
                source = output / f"seed/data/datasets/P001_{kind}.csv"
                for filename in group["dataset_file_names"]:
                    target = package / filename
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(source.read_bytes())
        os.environ["VALIDATION_JSON"] = str(output / f"{viewport}-validation.json")
        os.environ["VALIDATION_MANIFEST"] = str(output / f"{viewport}-manifest.json")
        code = glc_validator.validate_crossrefs(str(package / "datapackage.json"))
        report = json.loads((output / f"{viewport}-validation.json").read_text())
        assert code == 0, report["errors"]
        assert report["validation_scope"] == "metadata_and_data"
        assert report["warnings"] == [], report["warnings"]
        print(f"{viewport}: 20 participants / 40 files passed schema {report['schema_version']} and validator {report['validator_version']}")


if __name__ == "__main__":
    main()
