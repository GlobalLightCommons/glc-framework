#!/usr/bin/env python3
"""Refresh the reviewed teaching example's recordings from the full IZTECH package."""

import argparse
import csv
from decimal import Decimal
from itertools import islice
import json
from pathlib import Path
import shutil
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


EXAMPLE = Path(__file__).resolve().parents[1] / "example"
PARTICIPANT_ID = "IZTECH_S004"
LIGHT_FILE = "data/files/light/IZTECH_S004_light_glasses_example.csv"
LIGHT_SOURCE = "data/files/sensor/IZTECH_S004_light_glasses_AL03.csv"


def build(source, target, archive=None):
    """Use the curated metadata as the specification of the subset to extract."""
    descriptor = json.loads((EXAMPLE / "datapackage.json").read_text())
    source_descriptor = json.loads((source / "datapackage.json").read_text())
    version = descriptor["schema_version"]
    if source_descriptor["schema_version"] != version or source.resolve() == target.resolve():
        raise ValueError(f"Supply a separate complete IZTECH package using schema {version}")
    metadata = ["datapackage.json", "json-entity-resource.json"]
    metadata.extend(r["path"] for r in descriptor["resources"] if r["path"].endswith(".json"))
    metadata.extend(p.relative_to(EXAMPLE).as_posix() for p in (EXAMPLE / "schemas" / version).glob("*.json"))
    members = list(metadata)
    for name in metadata:
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.resolve() != (EXAMPLE / name).resolve():
            shutil.copyfile(EXAMPLE / name, dest)

    for resource in descriptor["resources"]:
        name = resource["path"]
        if not name.endswith(".csv"):
            continue
        with (source / name).open(newline="", encoding="utf-8-sig") as src:
            reader = csv.DictReader(src)
            rows = [r for r in reader if r["participant_internal_id"] == PARTICIPANT_ID]
            if not rows:
                raise ValueError(f"Missing {PARTICIPANT_ID} in {name}")
            with (target / name).open("w", newline="", encoding="utf-8") as dest:
                writer = csv.DictWriter(dest, fieldnames=reader.fieldnames)
                writer.writeheader()
                writer.writerows(rows)
        members.append(name)

    dataset, = json.loads((EXAMPLE / "data/datasets.json").read_text())
    source_dataset = next(d for d in json.loads((source / "data/datasets.json").read_text())
                          if d["dataset_internal_id"] == dataset["dataset_internal_id"])
    source_groups = {name: g for g in source_dataset["dataset_file"] for name in g["dataset_file_names"]}
    for group in dataset["dataset_file"]:
        for name in group["dataset_file_names"]:
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if name == LIGHT_FILE:
                fields = [v["dataset_file_variables_name"] for v in group["dataset_file_variables"]]
                with (source / LIGHT_SOURCE).open(newline="", encoding="utf-8-sig") as stream:
                    rows = list(islice((r for r in csv.DictReader(stream)
                                        if r["Datetime"] >= "2025-01-20 14:09:00"), 12))
                if len(rows) != 12 or rows[0]["Datetime"] != "2025-01-20 14:09:00":
                    raise ValueError("Missing the start or end of the example recording")
                with dest.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
                    writer.writeheader()
                    for row in rows:
                        for field in fields[1:]:
                            row[field] = format(Decimal(row[field]), "f")
                        writer.writerow(row)
            else:
                # The teaching package represents coded survey responses as labels.
                variables = {v["dataset_file_variables_name"]: v
                             for v in group["dataset_file_variables"]}
                mappings = {}
                for var in source_groups[name]["dataset_file_variables"]:
                    field = var["dataset_file_variables_name"]
                    accepted = {level["value"] for level in
                                variables[field].get("dataset_file_variables_factor_levels", [])}
                    if accepted:
                        mappings[field] = {level["value"]: level["label"]
                                           for level in var["dataset_file_variables_factor_levels"]
                                           if level["value"] not in accepted and level["label"] in accepted}
                with (source / name).open(newline="", encoding="utf-8-sig") as src, dest.open(
                    "w", newline="", encoding="utf-8"
                ) as stream:
                    reader = csv.DictReader(src)
                    writer = csv.DictWriter(stream, fieldnames=reader.fieldnames, lineterminator="\n")
                    writer.writeheader()
                    for row in reader:
                        for field, codes in mappings.items():
                            row[field] = codes.get(row[field], row[field])
                        writer.writerow(row)
            members.append(name)

    if archive:
        archive.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive, "w") as package:
            for name in sorted(members):
                package.writestr(ZipInfo(f"example/{name}"), (target / name).read_bytes(),
                                 compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Complete IZTECH package")
    parser.add_argument("--target", type=Path, default=EXAMPLE)
    parser.add_argument("--archive", type=Path, help="Also write the downloadable package ZIP")
    args = parser.parse_args()
    build(args.source, args.target, args.archive)
