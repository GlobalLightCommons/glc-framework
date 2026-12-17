from frictionless import Package
import petl
import json
import os
import sys
import csv
import hashlib
import math
import re
import html
from pathlib import Path
from referencing import Registry, Resource as RefResource
from jsonschema.validators import validator_for
from jsonschema import FormatChecker
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, unquote
from collections import Counter
from difflib import get_close_matches
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import temporal


# ----------------------------
# Frictionless base registry
# ----------------------------

def build_registry() -> Registry:
    """Preload Frictionless base schemas from local copies."""
    base = Path(__file__).parent / "schemas"
    uri_to_local = {
        "https://specs.frictionlessdata.io/schemas/data-package.json": base / "data-package.json",
        "https://specs.frictionlessdata.io/schemas/data-resource.json": base / "data-resource.json",
    }

    reg = Registry()
    for uri, path in uri_to_local.items():
        with path.open("r", encoding="utf-8") as f:
            reg = reg.with_resource(uri, RefResource.from_contents(json.load(f)))
    return reg


# ----------------------------
# Utilities
# ----------------------------
def get_validator_version():
    # env override wins (useful in CI)
    if os.getenv("VALIDATOR_VERSION"):
        return os.getenv("VALIDATOR_VERSION")
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return "dev"
    
def get_resource_safe(package: Package, name: str):
    """Return resource or None (instead of raising)."""
    try:
        return package.get_resource(name)
    except Exception:
        return None


def get_descriptor(package: Package, name: str):
    """Return resource descriptor dict or None."""
    res = get_resource_safe(package, name)
    if not res:
        return None
    return res.to_descriptor()


def resource_data_file_exists(resource, base_path: str) -> bool:
    """Return whether a resource descriptor points to an existing local data path."""
    try:
        path_value = resource.to_descriptor().get("path")
    except Exception:
        return False

    if isinstance(path_value, str):
        return os.path.exists(resolve_local_path(base_path, path_value))
    if isinstance(path_value, list):
        return bool(path_value) and all(
            isinstance(path, str) and os.path.exists(resolve_local_path(base_path, path))
            for path in path_value
        )
    return False


def resolve_local_path(base_path: str, maybe_rel: str) -> str:
    """Resolve a local relative path against base_path; leave absolute paths as-is."""
    if not maybe_rel:
        return ""
    if os.path.isabs(maybe_rel):
        return maybe_rel
    return os.path.join(base_path, maybe_rel)


def path_exists(base_path: str, path_rel: str) -> bool:
    """True if resolved local path exists."""
    if not path_rel:
        return False
    p = resolve_local_path(base_path, path_rel)
    return os.path.exists(p)


def sha256_file(path_str: str, chunk_size: int = 1024 * 1024) -> str:
    """Return SHA-256 digest for a file."""
    h = hashlib.sha256()
    with open(path_str, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def relpath_for_manifest(path_str: str, base_path: str) -> str:
    """Return a stable, repo-relative path when possible."""
    try:
        return os.path.relpath(path_str, base_path)
    except Exception:
        return path_str


def extract_nested_value_with_trace(data, path):
    """Safely walk mixed dict/list structures with path tracing."""
    current = data
    for i, key in enumerate(path):
        if isinstance(current, dict) and isinstance(key, str):
            if key in current:
                current = current[key]
            else:
                return None, path[: i + 1]
        elif isinstance(current, list) and isinstance(key, int):
            if 0 <= key < len(current):
                current = current[key]
            else:
                return None, path[: i + 1]
        else:
            return None, path[: i + 1]
    return current, None


def load_json_resource_from_path(path_str: str):
    """
    Load JSON from:
      - a .json file => returns parsed object
      - a directory  => returns list of parsed objects from *.json
    """
    p = Path(path_str)
    if p.is_dir():
        items = []
        for fp in sorted(p.glob("*.json")):
            try:
                with fp.open("r", encoding="utf-8") as f:
                    obj = json.load(f)
                if isinstance(obj, dict):
                    obj["__path"] = str(fp)
                items.append(obj)
            except Exception as e:
                items.append({"__path": str(fp), "__error": str(e)})
        return items

    # file
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def index_datasheet_ids(datasheets):
    """Return set of datasheet_id values."""
    ids = set()
    if isinstance(datasheets, dict):
        datasheets = [datasheets]
    for ds in datasheets or []:
        if isinstance(ds, dict):
            dsid = ds.get("datasheet_id")
            if dsid:
                ids.add(dsid)
    return ids

def build_sanitized_package_descriptor(datapackage_path: str):
    """
    Load datapackage.json and return a sanitized descriptor for Frictionless Package loading.

    We do NOT trust dataset-local profile files for package construction.
    The canonical profile is enforced separately by validate_profile().

    For Package(...) we only need a safe descriptor so that:
      - tabular resources can be read/validated
      - resources can be accessed by name
      - custom JSON entity resource profiles do not trigger remote resolution
    """
    with open(datapackage_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    desc = json.loads(json.dumps(raw))  # deep copy

    # Force canonical generic package profile for Frictionless parsing
    desc["profile"] = "data-package"

    for res in desc.get("resources", []):
        profile = res.get("profile")

        # Keep built-in tabular resources as-is
        if profile == "tabular-data-resource":
            continue

        # Any custom/local JSON resource profile gets normalized to generic data-resource
        # because JSON schema validation is handled separately by our validator.
        res["profile"] = "data-resource"

    return raw, desc

# ----------------------------
# Profile validation
# ----------------------------
def validate_profile(datapackage_path, profile_path, missing_resource_names=None):
    errors = []
    missing_resource_names = set(missing_resource_names or [])
    try:
        with open(datapackage_path, encoding="utf-8") as f:
            dp = json.load(f)
        with open(profile_path, encoding="utf-8") as f:
            schema = json.load(f)

        validator_cls = validator_for(schema)
        validator_cls.check_schema(schema)

        registry = build_registry()
        validator = validator_cls(schema=schema, registry=registry)

        for error in validator.iter_errors(dp):
            error_path = list(error.absolute_path)
            if (
                missing_resource_names
                and error_path == ["resources"]
                and error.validator in {"contains", "minItems"}
            ):
                continue
            errors.append(
                {
                    "message": f"[profile] {error.message}",
                    "path": error_path or ["<root>"],
                }
            )
    except Exception as e:
        errors.append(
            {
                "message": f"[profile] Failed to validate datapackage against profile: {e}",
                "path": ["<root>"],
            }
        )
    return errors


# ----------------------------
# JSON Schema validation
# ----------------------------
def validate_against_json_schema(data, schema_path, resource_label):
    with open(schema_path, encoding="utf-8") as f:
        schema = json.load(f)

    schema_dir = os.path.dirname(os.path.abspath(schema_path))
    base_uri = f"file://{schema_dir}/"

    def load_ref(uri):
        """
        Resolve refs strictly from local schema_dir.
        Remote fetching is intentionally disabled.
        """
        parsed = urlparse(uri)
        candidate_paths = []

        # file:// refs generated from local base URI
        if uri.startswith(base_uri):
            rel = uri.replace(base_uri, "", 1)
            candidate_paths.append(os.path.join(schema_dir, rel))

        # Relative refs like "contributor.schema.json"
        if parsed.scheme == "":
            candidate_paths.append(os.path.join(schema_dir, uri))

        # Absolute URL refs (e.g. from $id) are mapped to local schema_dir by path tail
        # so schemas remain self-contained and do not require network access.
        if parsed.scheme in {"http", "https", "file"}:
            path_tail = unquote(parsed.path.lstrip("/"))
            if path_tail:
                candidate_paths.append(os.path.join(schema_dir, path_tail))
                candidate_paths.append(os.path.join(schema_dir, os.path.basename(path_tail)))

        for candidate in candidate_paths:
            if os.path.exists(candidate):
                with open(candidate, encoding="utf-8") as ref_file:
                    return RefResource.from_contents(json.load(ref_file))

        raise FileNotFoundError(
            f"Unresolvable local ref '{uri}' from schema directory '{schema_dir}'"
        )

    registry = Registry(retrieve=load_ref)
    validator_cls = validator_for(schema)
    validator_cls.check_schema(schema)
    validator = validator_cls(
        schema, registry=registry,
        format_checker=FormatChecker() if schema.get("version") in {"3.2.0", "4.0.0"}
        and os.path.basename(schema_path) == "device.schema.json" else None,
    )

    errors = []

    def collect_errors(instance, idx=None):
        for error in validator.iter_errors(instance):
            errors.append(
                {
                    "message": f"[{resource_label}{f' row {idx+1}' if idx is not None else ''}] {error.message}",
                    "path": list(error.absolute_path) or ["<root>"],
                }
            )

    if isinstance(data, list):
        for i, item in enumerate(data):
            if isinstance(item, dict) and "__error" in item:
                errors.append(
                    {
                        "message": f"[{resource_label}] Failed to parse JSON at {item.get('__path')}: {item.get('__error')}",
                        "path": ["<root>"],
                    }
                )
                continue

            if isinstance(item, dict):
                item_clean = {k: v for k, v in item.items() if not k.startswith("__")}
            else:
                item_clean = item

            collect_errors(item_clean, i)

    elif isinstance(data, dict):
        data_clean = {k: v for k, v in data.items() if not str(k).startswith("__")}
        collect_errors(data_clean, None)

    else:
        errors.append(
            {
                "message": f"[{resource_label}] Top-level must be an object or array of objects",
                "path": ["<root>"],
            }
        )

    return errors


# ----------------------------
# Cross-resource checks
# ----------------------------
def validate_participant_ages(participant_table, schema_version):
    """Validate inclusive age bands without replacing them with point estimates."""
    if schema_version not in {"3.2.0", "4.0.0"}:
        return []
    errors = []
    for row_number, row in enumerate(participant_table.dicts(), start=1):
        value = row.get("participant_age")
        text = "" if value is None else str(value).strip()
        # Missing ages are reported by the canonical required constraint.
        if not text:
            continue
        match = re.fullmatch(r"([0-9]+)(?:\s*-\s*([0-9]+|inf))?", text)
        valid = bool(match)
        if match:
            try:
                lower = int(match.group(1))
                upper = match.group(2)
                valid = 0 <= lower <= 120
                if upper is not None and upper != "inf":
                    valid = valid and lower <= int(upper) <= 120
            except ValueError:
                valid = False
        if not valid:
            errors.append({
                "message": (f"[participants row {row_number}] Invalid participant_age {text!r}: "
                            "use an integer age (35), an inclusive integer range (26-30), "
                            "or an inclusive lower bound (65-inf, meaning age 65 or older). "
                            "Finite ages/endpoints must be between 0 and 120; lower must not exceed upper."),
                "path": ["participant_age"],
            })
    return errors


def validate_dataset_participant_ids(dataset_rows, participant_table):
    valid_ids = set(participant_table.cut("participant_internal_id").values("participant_internal_id"))
    errors = []
    for i, row in enumerate(dataset_rows, start=1):
        pid, failed_path = extract_nested_value_with_trace(row, ["dataset_crossref", "dataset_crossref_participant_id"])
        dataset_id, _ = extract_nested_value_with_trace(row, ["dataset_internal_id"])
        # For non-participant datasets (e.g., calibration), null participant ID is allowed.
        if pid is None:
            continue
        if pid not in valid_ids:
            errors.append(
                {
                    "message": f"[dataset {dataset_id or f'row {i}'}] Invalid participant ID: '{pid}'",
                    "path": failed_path or ["dataset_crossref", "dataset_crossref_participant_id"],
                }
            )
    return errors


def warn_unreferenced_participant_ids(dataset_rows, participant_table):
    declared_ids = {
        participant_id
        for participant_id in participant_table.cut("participant_internal_id").values("participant_internal_id")
        if participant_id
    }
    referenced_ids = set()

    rows = dataset_rows if isinstance(dataset_rows, list) else [dataset_rows]
    for row in rows:
        participant_id, _ = extract_nested_value_with_trace(
            row,
            ["dataset_crossref", "dataset_crossref_participant_id"],
        )
        if isinstance(participant_id, list):
            referenced_ids.update(value for value in participant_id if value)
        elif participant_id:
            referenced_ids.add(participant_id)

    unreferenced_ids = sorted(declared_ids - referenced_ids)
    if not unreferenced_ids:
        return []

    participant_label = "participant ID is" if len(unreferenced_ids) == 1 else "participant IDs are"
    formatted_ids = ", ".join(repr(participant_id) for participant_id in unreferenced_ids)
    return [
        {
            "message": (
                f"[participants] {len(unreferenced_ids)} declared {participant_label} not referenced "
                f"by any dataset: {formatted_ids}"
            ),
            "path": ["participant_internal_id"],
        }
    ]


def validate_dataset_timezones(dataset_rows, schema_version):
    """Validate schema 3 dataset and file-group timezone values against the IANA database."""
    if schema_version not in MODERN_SCHEMA_VERSIONS:
        return []

    try:
        ZoneInfo("UTC")
    except ZoneInfoNotFoundError:
        return [
            {
                "message": "[validator] IANA timezone database is unavailable",
                "path": ["schema_version"],
            }
        ]

    if schema_version == "4.0.0":
        return temporal.validate_metadata(dataset_rows)

    errors = []
    rows = dataset_rows if isinstance(dataset_rows, list) else [dataset_rows]
    for dataset_index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        dataset_id = row.get("dataset_internal_id") or f"row {dataset_index + 1}"
        timezone_value = row.get("dataset_timezone")
        if isinstance(timezone_value, str) and timezone_value:
            try:
                ZoneInfo(timezone_value)
            except ZoneInfoNotFoundError:
                errors.append(
                    {
                        "message": f"[dataset {dataset_id}] Invalid IANA timezone: '{timezone_value}'",
                        "path": ["dataset_timezone"],
                    }
                )

        file_groups = row.get("dataset_file", []) or []
        if not isinstance(file_groups, list):
            continue
        for file_group_index, file_group in enumerate(file_groups):
            if not isinstance(file_group, dict):
                continue
            file_timezone = file_group.get("dataset_file_timezone")
            if not isinstance(file_timezone, str) or not file_timezone:
                continue
            try:
                ZoneInfo(file_timezone)
            except ZoneInfoNotFoundError:
                errors.append(
                    {
                        "message": (
                            f"[dataset {dataset_id} file {file_group_index + 1}] "
                            f"Invalid IANA timezone: '{file_timezone}'"
                        ),
                        "path": ["dataset_file", file_group_index, "dataset_file_timezone"],
                    }
                )

    return errors


def validate_dataset_device_ids(dataset_rows, device_rows):
    valid_ids = {
        extract_nested_value_with_trace(d, ["device_internal_id"])[0]
        for d in device_rows
        if extract_nested_value_with_trace(d, ["device_internal_id"])[0]
    }
    errors = []
    for i, row in enumerate(dataset_rows, start=1):
        dataset_id, _ = extract_nested_value_with_trace(row, ["dataset_internal_id"])
        file_groups = row.get("dataset_file") if isinstance(row, dict) else None
        uses_file_group_device_ids = str(row.get("schema_version", "")).startswith(("3.", "4.")) or (
            isinstance(file_groups, list) and any(
                isinstance(group, dict) and "dataset_file_crossref_device_id" in group
                for group in file_groups
            )
        )
        if uses_file_group_device_ids:
            if not isinstance(file_groups, list):
                continue  # Invalid collection types are reported by the schema.
            for group_index, group in enumerate(file_groups):
                if not isinstance(group, dict):
                    continue
                did = group.get("dataset_file_crossref_device_id")
                if not did:
                    continue
                if did not in valid_ids:
                    errors.append(
                        {
                            "message": (
                                f"[dataset {dataset_id or f'row {i}'} file {group_index + 1}] "
                                f"Invalid device ID: '{did}'"
                            ),
                            "path": ["dataset_file", group_index, "dataset_file_crossref_device_id"],
                        }
                    )
            continue

        did, failed_path = extract_nested_value_with_trace(row, ["dataset_crossref", "dataset_crossref_device_id"])
        if did not in valid_ids:
            errors.append(
                {
                    "message": f"[dataset {dataset_id or f'row {i}'}] Invalid device ID: '{did}'",
                    "path": failed_path or ["dataset_crossref", "dataset_crossref_device_id"],
                }
            )
    return errors


def validate_dataset_study_ids(dataset_rows, study_rows):
    if isinstance(study_rows, dict):
        study_rows = [study_rows]

    valid_ids = {
        extract_nested_value_with_trace(s, ["study_internal_id"])[0]
        for s in (study_rows or [])
        if extract_nested_value_with_trace(s, ["study_internal_id"])[0]
    }

    errors = []
    for i, row in enumerate(dataset_rows, start=1):
        sid, failed_path = extract_nested_value_with_trace(row, ["dataset_crossref", "dataset_crossref_study_id"])
        dataset_id, _ = extract_nested_value_with_trace(row, ["dataset_internal_id"])
        if sid not in valid_ids:
            errors.append(
                {
                    "message": f"[dataset {dataset_id or f'row {i}'}] Invalid study ID: '{sid}'",
                    "path": failed_path or ["dataset_crossref", "dataset_crossref_study_id"],
                }
            )
    return errors

def validate_study_datasets_link(study_data, dataset_ids):
    """
    Ensure every entry in study.study_datasets exists in datasets[].dataset_internal_id
    """
    errors = []
    studies = study_data if isinstance(study_data, list) else [study_data]

    for i, s in enumerate(studies, start=1):
        if not isinstance(s, dict):
            continue

        study_id, _ = extract_nested_value_with_trace(s, ["study_internal_id"])
        study_datasets = s.get("study_datasets", []) or []

        for j, ds_id in enumerate(study_datasets):
            if ds_id not in dataset_ids:
                errors.append(
                    {
                        "message": f"[study {study_id or f'row {i}'}] Unknown dataset ID in study_datasets: '{ds_id}'",
                        "path": ["study_datasets", j],
                    }
                )

    return errors

def validate_study_group_datasets_link(study_data, dataset_ids):
    """
    Ensure group dataset IDs exist and each dataset belongs to at most one group per study.
    """
    errors = []
    studies = study_data if isinstance(study_data, list) else [study_data]

    for i, s in enumerate(studies, start=1):
        if not isinstance(s, dict):
            continue

        study_id, _ = extract_nested_value_with_trace(s, ["study_internal_id"])
        study_groups = s.get("study_groups", []) or []
        if not isinstance(study_groups, list):
            continue

        dataset_assignments = {}
        for group_index, group in enumerate(study_groups):
            if not isinstance(group, dict):
                continue

            group_name = group.get("study_group_name") or f"group {group_index + 1}"
            group_datasets = group.get("study_group_datasets", []) or []
            if not isinstance(group_datasets, list):
                continue

            for dataset_index, ds_id in enumerate(group_datasets):
                if ds_id not in dataset_ids:
                    errors.append(
                        {
                            "message": (
                                f"[study {study_id or f'row {i}'}, study group {group_name}] "
                                f"Unknown dataset ID in study_group_datasets: '{ds_id}'"
                            ),
                            "path": ["study_groups", group_index, "study_group_datasets", dataset_index],
                        }
                    )
                previous_assignment = dataset_assignments.get(ds_id)
                if previous_assignment and previous_assignment[0] != group_index:
                    previous_group_name = previous_assignment[1]
                    errors.append(
                        {
                            "message": (
                                f"[study {study_id or f'row {i}'}] Dataset '{ds_id}' is assigned to "
                                f"multiple study groups: '{previous_group_name}' and '{group_name}'"
                            ),
                            "path": ["study_groups", group_index, "study_group_datasets", dataset_index],
                        }
                    )
                elif not previous_assignment:
                    dataset_assignments[ds_id] = (group_index, group_name)

    return errors

def validate_summary_statistics_groups(study_data):
    """Resolve group-specific aggregate summaries within their own study."""
    errors = []
    studies = study_data if isinstance(study_data, list) else [study_data]
    for study in studies:
        if not isinstance(study, dict):
            continue
        groups = study.get("study_groups", [])
        names = [group.get("study_group_name") for group in groups if isinstance(group, dict)] if isinstance(groups, list) else []
        summaries = study.get("summary_statistics", [])
        if not isinstance(summaries, list):
            continue
        for index, summary in enumerate(summaries):
            if not isinstance(summary, dict) or summary.get("population") != "study_group":
                continue
            name = summary.get("study_group_name")
            if not isinstance(name, str):
                continue  # The schema reports missing or mistyped names.
            if names.count(name) != 1:
                errors.append({
                    "resource": "study",
                    "message": f"Summary statistic group '{name}' must identify exactly one study group in this study.",
                    "path": ["summary_statistics", index, "study_group_name"],
                })
    return errors


def validate_characteristics_links(characteristics_table, participant_table):
    valid_ids = set(participant_table.cut("participant_internal_id").values("participant_internal_id"))
    errors = []
    for i, row in enumerate(characteristics_table.dicts(), start=1):
        pid = row.get("participant_internal_id")
        id_label = row.get("characteristics_id") or f"row {i}"
        if pid not in valid_ids:
            errors.append(
                {
                    "message": f"[participant_characteristics {id_label}] Unknown participant ID: '{pid}'",
                    "path": ["participant_internal_id"],
                }
            )
    return errors


def validate_device_datasheet_ids(devices, known_datasheet_ids, device_field="device_datasheet_id"):
    errors = []
    dev_list = devices if isinstance(devices, list) else [devices]
    for i, dev in enumerate(dev_list, start=1):
        did, _ = extract_nested_value_with_trace(dev, [device_field])
        if not did or did not in known_datasheet_ids:
            errors.append(
                {
                    "message": f"[devices row {i}] Unknown {device_field}: '{did}'",
                    "path": [device_field],
                }
            )
    return errors


def validate_sensor_datasheet_ids(devices, known_datasheet_ids):
    errors = []
    dev_list = devices if isinstance(devices, list) else [devices]
    for i, dev in enumerate(dev_list, start=1):
        sensors = dev.get("device_sensors", []) or []
        for j, s in enumerate(sensors, start=1):
            sid = s.get("device_sensor_datasheet_id")
            if sid and sid not in known_datasheet_ids:
                errors.append(
                    {
                        "message": f"[devices row {i} sensor {j}] Unknown device_sensor_datasheet_id: '{sid}'",
                        "path": ["device_sensors", j - 1, "device_sensor_datasheet_id"],
                    }
                )
    return errors


def validate_primary_variables_subset(dataset_rows, warnings=None):
    """
    Ensure every dataset_file.primary_variables entry is a subset of the
    corresponding dataset_file_variables[*].dataset_file_variables_name values.
    """
    errors = []
    rows = dataset_rows if isinstance(dataset_rows, list) else [dataset_rows]

    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue

        dataset_id, _ = extract_nested_value_with_trace(row, ["dataset_internal_id"])
        dataset_label = dataset_id or f"row {i}"
        schema_version = row.get("schema_version")
        dataset_files = row.get("dataset_file", []) or []

        if not isinstance(dataset_files, list):
            errors.append(
                {
                    "message": f"[dataset {dataset_label}] dataset_file must be an array",
                    "path": ["dataset_file"],
                }
            )
            continue

        for j, file_obj in enumerate(dataset_files):
            if not isinstance(file_obj, dict):
                errors.append(
                    {
                        "message": f"[dataset {dataset_label} file {j+1}] dataset_file entry must be an object",
                        "path": ["dataset_file", j],
                    }
                )
                continue

            primary_variables = file_obj.get("primary_variables", [])
            file_variables = file_obj.get("dataset_file_variables", [])
            is_auxiliary = file_obj.get("dataset_file_auxiliary")
            file_role = file_obj.get("dataset_file_role")

            if primary_variables is None:
                primary_variables = []

            if not isinstance(primary_variables, list):
                errors.append(
                    {
                        "message": f"[dataset {dataset_label} file {j+1}] primary_variables must be an array",
                        "path": ["dataset_file", j, "primary_variables"],
                    }
                )
                continue

            if not isinstance(file_variables, list):
                errors.append(
                    {
                        "message": f"[dataset {dataset_label} file {j+1}] dataset_file_variables must be an array",
                        "path": ["dataset_file", j, "dataset_file_variables"],
                    }
                )
                continue

            requires_primary_variables = (
                file_role == "primary"
                if schema_version in MODERN_SCHEMA_VERSIONS
                else is_auxiliary is False
            )
            if requires_primary_variables and len(primary_variables) == 0:
                errors.append(
                    {
                        "message": (
                            f"[dataset {dataset_label} file {j+1}] primary_variables is required and must be non-empty "
                            + (
                                "when dataset_file_role is primary"
                                if schema_version in MODERN_SCHEMA_VERSIONS
                                else "when dataset_file_auxiliary is false"
                            )
                        ),
                        "path": ["dataset_file", j, "primary_variables"],
                    }
                )
                continue

            if (
                schema_version not in MODERN_SCHEMA_VERSIONS
                and is_auxiliary is True
                and "primary_variables" in file_obj
                and len(primary_variables) > 0
            ):
                errors.append(
                    {
                        "message": (
                            f"[dataset {dataset_label} file {j+1}] primary_variables must be absent for auxiliary files "
                            "(dataset_file_auxiliary is true)"
                        ),
                        "path": ["dataset_file", j, "primary_variables"],
                    }
                )
                continue

            valid_variable_names = {
                var.get("dataset_file_variables_name")
                for var in file_variables
                if isinstance(var, dict) and var.get("dataset_file_variables_name")
            }

            for k, primary_var in enumerate(primary_variables):
                if not isinstance(primary_var, str):
                    errors.append(
                        {
                            "message": f"[dataset {dataset_label} file {j+1}] primary_variables entries must be strings",
                            "path": ["dataset_file", j, "primary_variables", k],
                        }
                    )
                    continue
                if primary_var not in valid_variable_names:
                    errors.append(
                        {
                            "message": (
                                f"[dataset {dataset_label} file {j+1}] "
                                f"primary_variables entry '{primary_var}' is not present in "
                                "dataset_file_variables.dataset_file_variables_name"
                            ),
                            "path": ["dataset_file", j, "primary_variables", k],
                        }
                    )

    return errors


def validate_dataset_variable_terms(dataset_rows):
    """
    Validate that variable_term values are members of dataset_variable_terms
    (plus reserved fallback term 'other').
    """
    errors = []
    rows = dataset_rows if isinstance(dataset_rows, list) else [dataset_rows]

    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue

        dataset_id = row.get("dataset_internal_id") or f"row {i}"
        vocab_rows = row.get("dataset_variable_terms", [])
        dataset_files = row.get("dataset_file", []) or []

        if not isinstance(vocab_rows, list):
            errors.append(
                {
                    "message": f"[dataset {dataset_id}] dataset_variable_terms must be an array",
                    "path": ["dataset_variable_terms"],
                }
            )
            continue

        vocab_terms = set()
        for j, entry in enumerate(vocab_rows):
            if not isinstance(entry, dict):
                errors.append(
                    {
                        "message": f"[dataset {dataset_id}] dataset_variable_terms entry must be an object",
                        "path": ["dataset_variable_terms", j],
                    }
                )
                continue
            term = entry.get("term")
            if not isinstance(term, str) or not term.strip():
                errors.append(
                    {
                        "message": f"[dataset {dataset_id}] dataset_variable_terms.term must be a non-empty string",
                        "path": ["dataset_variable_terms", j, "term"],
                    }
                )
                continue
            vocab_terms.add(term.strip())

        allowed_terms = set(vocab_terms)
        allowed_terms.add("other")

        if not isinstance(dataset_files, list):
            errors.append(
                {
                    "message": f"[dataset {dataset_id}] dataset_file must be an array",
                    "path": ["dataset_file"],
                }
            )
            continue

        for j, file_obj in enumerate(dataset_files):
            if not isinstance(file_obj, dict):
                continue
            variables = file_obj.get("dataset_file_variables", []) or []
            if not isinstance(variables, list):
                continue
            for k, var_obj in enumerate(variables):
                if not isinstance(var_obj, dict):
                    continue
                term_obj = var_obj.get("dataset_file_variables_term")
                if not isinstance(term_obj, dict):
                    continue
                var_term = term_obj.get("variable_term")
                if not isinstance(var_term, str) or not var_term.strip():
                    continue
                var_term = var_term.strip()
                if var_term in allowed_terms:
                    continue

                suggestion = get_close_matches(var_term, sorted(allowed_terms), n=1, cutoff=0.75)
                maybe = f" Did you mean '{suggestion[0]}'?" if suggestion else ""
                errors.append(
                    {
                        "message": (
                            f"[dataset {dataset_id} file {j+1} variable {k+1}] "
                            f"Unknown variable_term '{var_term}'. "
                            "It must be declared in dataset_variable_terms (or be 'other')."
                            f"{maybe}"
                        ),
                        "path": ["dataset_file", j, "dataset_file_variables", k, "dataset_file_variables_term", "variable_term"],
                    }
                )

    return errors


# ----------------------------
# File-content validation (Phase 3)
# ----------------------------
def to_strptime_format(fmt: str):
    if not isinstance(fmt, str):
        return None
    py_fmt = fmt.strip()
    replacements = [
        ("YYYY", "%Y"),
        ("MM", "%m"),
        ("DD", "%d"),
        ("HH", "%H"),
        ("hh", "%H"),
        ("mm", "%M"),
        ("ss", "%S"),
    ]
    for src, dst in replacements:
        py_fmt = py_fmt.replace(src, dst)
    return py_fmt


def detect_delimiter(header_line: str):
    candidates = [",", ";", "\t", "|"]
    counts = {c: header_line.count(c) for c in candidates}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","


def detect_delimiter_from_lines(lines, declared_headers=None):
    candidates = [",", ";", "\t", "|"]
    # Decimal commas can outnumber field separators. Prefer a delimiter that
    # recovers at least two declared column names on the same header row.
    declared = set(declared_headers or [])
    if len(declared) >= 2:
        best_delimiter, best_matches = None, 1
        for delimiter in candidates:
            try:
                for row in csv.reader(lines, delimiter=delimiter):
                    matches = len(declared.intersection(cell.strip() for cell in row))
                    if matches > best_matches:
                        best_delimiter, best_matches = delimiter, matches
            except csv.Error:
                continue
        if best_delimiter is not None:
            return best_delimiter

    totals = {c: 0 for c in candidates}
    for line in lines:
        if not isinstance(line, str):
            continue
        for c in candidates:
            totals[c] += line.count(c)
    best = max(totals, key=totals.get)
    return best if totals[best] > 0 else ","


def normalize_header_name(value: str):
    if not isinstance(value, str):
        return ""
    return "".join(ch for ch in value.upper() if ch.isalnum())


def choose_header_row(tabular_rows, declared_headers, max_scan_rows=60):
    """
    Return the 0-based row index that best matches declared headers.
    Falls back to the first non-empty row when no declared headers are provided.
    """
    if not tabular_rows:
        return None

    normalized_declared = {
        normalize_header_name(h) for h in (declared_headers or []) if isinstance(h, str) and h.strip()
    }

    best_idx = None
    best_score = -1
    upper = min(len(tabular_rows), max_scan_rows)
    for idx in range(upper):
        row = tabular_rows[idx]
        if not row:
            continue
        row_norm = [normalize_header_name(str(c).strip()) for c in row if str(c).strip()]
        if not row_norm:
            continue
        unique_cells = set(row_norm)
        if len(unique_cells) < 2:
            continue

        if normalized_declared:
            overlap = len(unique_cells & normalized_declared)
            score = overlap
        else:
            score = len(unique_cells)

        if score > best_score:
            best_score = score
            best_idx = idx

    if best_idx is not None:
        return best_idx

    for idx, row in enumerate(tabular_rows):
        if any(str(c).strip() for c in row):
            return idx
    return 0


def read_tabular_file(
    file_path: str,
    format_hint: str,
    encoding_hint: str,
    delimiter_hint: str = None,
    max_rows: int = None,
    header_row_hint: int = None,
    declared_headers=None,
    row_width_issues=None,
):
    """
    Read tabular-like file and return (headers, rows_of_dicts, read_error_message_or_None).
    """
    fmt = (format_hint or "").strip().lower()
    encoding = encoding_hint or "utf-8"

    try:
        if fmt == "json" or file_path.lower().endswith(".json"):
            with open(file_path, "r", encoding=encoding) as f:
                data = json.load(f)
            if isinstance(data, dict):
                data = [data]
            if not isinstance(data, list):
                return [], [], "JSON file must contain an object or an array of objects"
            rows = [r for r in data if isinstance(r, dict)]
            headers = []
            seen = set()
            for row in rows:
                for k in row.keys():
                    if k not in seen:
                        headers.append(k)
                        seen.add(k)
            return headers, rows if max_rows is None else rows[:max_rows], None

        with open(file_path, "r", encoding=encoding, newline="") as f:
            raw_text_lines = f.readlines()
            if not raw_text_lines:
                return [], [], "File is empty"
            if delimiter_hint:
                delim = delimiter_hint
            elif isinstance(header_row_hint, int) and 1 <= header_row_hint <= len(raw_text_lines):
                delim = detect_delimiter(raw_text_lines[header_row_hint - 1])
            else:
                delim = detect_delimiter_from_lines(raw_text_lines[:60], declared_headers)
            raw_rows = list(csv.reader(raw_text_lines, delimiter=delim))

            if not raw_rows:
                return [], [], "File is empty"

            if isinstance(header_row_hint, int):
                if header_row_hint < 1 or header_row_hint > len(raw_rows):
                    return [], [], (
                        f"dataset_file_header_row={header_row_hint} is out of range "
                        f"(file has {len(raw_rows)} rows)"
                    )
                header_idx = header_row_hint - 1
            else:
                header_idx = choose_header_row(raw_rows, declared_headers)
                if header_idx is None:
                    return [], [], "Could not detect a header row"

            headers = [str(c).strip() for c in raw_rows[header_idx]]
            data_rows = raw_rows[header_idx + 1:]
            rows = []
            too_few_rows = []
            too_many_rows = []
            for i, row in enumerate(data_rows):
                if max_rows is not None and i >= max_rows:
                    break
                values = list(row)
                if len(values) < len(headers):
                    too_few_rows.append(header_idx + i + 2)
                    values.extend([""] * (len(headers) - len(values)))
                if len(values) > len(headers):
                    too_many_rows.append(header_idx + i + 2)
                    values = values[: len(headers)]
                rows.append(dict(zip(headers, values)))
            if isinstance(row_width_issues, list):
                if too_few_rows:
                    row_width_issues.append(
                        {
                            "kind": "too_few",
                            "count": len(too_few_rows),
                            "rows": too_few_rows,
                            "expected": len(headers),
                        }
                    )
                if too_many_rows:
                    row_width_issues.append(
                        {
                            "kind": "too_many",
                            "count": len(too_many_rows),
                            "rows": too_many_rows,
                            "expected": len(headers),
                        }
                    )
            return headers, rows, None
    except Exception as e:
        return [], [], str(e)


def parse_timestamps_from_rows(rows, datetime_metadata, field_prefix="dataset_datetime"):
    """
    Parse timestamps using column-based datetime metadata.
    Returns: (timestamps, parse_errors, checked_count, config_errors)
    """
    timestamps = []
    parse_errors = 0
    checked = 0
    config_errors = []

    if not isinstance(datetime_metadata, dict):
        config_errors.append(f"{field_prefix} must be an object")
        return timestamps, parse_errors, checked, config_errors

    date_key = f"{field_prefix}_date"
    date_format_key = f"{field_prefix}_dateformat"
    time_key = f"{field_prefix}_time"
    time_format_key = f"{field_prefix}_timeformat"
    date_col = datetime_metadata.get(date_key)
    date_fmt_raw = datetime_metadata.get(date_format_key)
    time_col = datetime_metadata.get(time_key)
    time_fmt_raw = datetime_metadata.get(time_format_key)

    if not isinstance(date_col, str) or not date_col:
        config_errors.append(f"{date_key} must be a non-empty string")
        return timestamps, parse_errors, checked, config_errors
    if not isinstance(date_fmt_raw, str) or not date_fmt_raw:
        config_errors.append(f"{date_format_key} must be a non-empty string")
        return timestamps, parse_errors, checked, config_errors

    date_fmt = to_strptime_format(date_fmt_raw)
    time_fmt = to_strptime_format(time_fmt_raw) if isinstance(time_fmt_raw, str) else None

    for row in rows:
        if not isinstance(row, dict):
            continue
        date_val = row.get(date_col)
        if date_val is None or str(date_val).strip() == "":
            continue
        date_val = str(date_val).strip()

        try:
            if time_col:
                time_val = row.get(time_col)
                if time_val is None or str(time_val).strip() == "":
                    continue
                time_val = str(time_val).strip()
                if not time_fmt:
                    parse_errors += 1
                    checked += 1
                    continue
                d = datetime.strptime(date_val, date_fmt)
                t = datetime.strptime(time_val, time_fmt)
                ts = datetime.combine(d.date(), t.time())
            else:
                ts = datetime.strptime(date_val, date_fmt)
            timestamps.append(ts)
        except Exception:
            parse_errors += 1
        finally:
            checked += 1

    return timestamps, parse_errors, checked, config_errors


def parse_collection_timestamp(datetime_metadata, field_prefix="dataset_file_datetime"):
    """Parse one fixed collection date/time value from file-group metadata."""
    timestamps = []
    config_errors = []
    if not isinstance(datetime_metadata, dict):
        return timestamps, 0, 0, [f"{field_prefix} must be an object"]

    date_key = f"{field_prefix}_date"
    date_format_key = f"{field_prefix}_dateformat"
    date_value = datetime_metadata.get(date_key)
    date_format = datetime_metadata.get(date_format_key)
    if not isinstance(date_value, str) or not date_value:
        config_errors.append(f"{date_key} must be a non-empty string")
    if not isinstance(date_format, str) or not date_format:
        config_errors.append(f"{date_format_key} must be a non-empty string")
    if config_errors:
        return timestamps, 0, 0, config_errors

    try:
        timestamps.append(datetime.strptime(date_value, to_strptime_format(date_format)))
        return timestamps, 0, 1, []
    except (TypeError, ValueError):
        return timestamps, 1, 1, []


def regularity_ratio(timestamps):
    """
    Compute dominant interval ratio for sorted timestamps.
    """
    if len(timestamps) < 3:
        return None
    ordered = sorted(timestamps)
    deltas = []
    for a, b in zip(ordered, ordered[1:]):
        delta = (b - a).total_seconds()
        if delta > 0:
            deltas.append(round(delta))
    if not deltas:
        return None
    cnt = Counter(deltas)
    return max(cnt.values()) / len(deltas)


def collect_candidate_data_dirs(package: Package, base_path: str):
    dirs = {base_path, os.path.join(base_path, "data")}
    for res in package.resources:
        desc = res.to_descriptor()
        p = desc.get("path")
        candidates = p if isinstance(p, list) else [p]
        for rel in candidates:
            if not isinstance(rel, str):
                continue
            full = resolve_local_path(base_path, rel)
            if os.path.isdir(full):
                dirs.add(full)
            else:
                dirs.add(os.path.dirname(full))
    return [d for d in dirs if d]


def resolve_dataset_file_path(base_path: str, file_name: str, candidate_dirs):
    if not isinstance(file_name, str) or not file_name.strip():
        return None
    file_name = file_name.strip()

    # absolute
    if os.path.isabs(file_name) and os.path.exists(file_name):
        return file_name

    # relative to base path first
    direct = resolve_local_path(base_path, file_name)
    if os.path.exists(direct):
        return direct

    for d in candidate_dirs:
        p = os.path.join(d, file_name)
        if os.path.exists(p):
            return p

    return None


def add_manifest_entry(entries, seen_paths, base_path, path_str, source, required=True):
    """Add one file/path entry to the validation manifest."""
    if not path_str:
        return

    abs_path = path_str if os.path.isabs(path_str) else resolve_local_path(base_path, path_str)
    abs_path = os.path.abspath(abs_path)

    # JSON metadata resources can point to a directory. Match the JSON loader's
    # non-recursive selection and fingerprint each submitted metadata file.
    if os.path.isdir(abs_path):
        for child in sorted(Path(abs_path).glob("*.json")):
            add_manifest_entry(entries, seen_paths, base_path, str(child), source, required)
        return

    if abs_path in seen_paths:
        return
    seen_paths.add(abs_path)

    rel_path = relpath_for_manifest(abs_path, base_path)
    entry = {
        "path": rel_path,
        "source": source,
        "required": bool(required),
        "exists": os.path.exists(abs_path),
        "is_file": os.path.isfile(abs_path),
        "sha256": None,
        "size_bytes": None,
    }

    if os.path.isfile(abs_path):
        entry["sha256"] = sha256_file(abs_path)
        entry["size_bytes"] = os.path.getsize(abs_path)

    entries.append(entry)


def add_manifest_path_value(entries, seen_paths, base_path, path_value, source, required=True):
    """Add a datapackage path value, which may be a string or list of strings."""
    if isinstance(path_value, str):
        add_manifest_entry(entries, seen_paths, base_path, path_value, source, required)
    elif isinstance(path_value, list):
        for item in path_value:
            if isinstance(item, str):
                add_manifest_entry(entries, seen_paths, base_path, item, source, required)


def build_file_manifest(
    datapackage_path: str,
    package: Package = None,
    raw_dp_descriptor: dict = None,
    datasets_data=None,
):
    """
    Build a manifest of files referenced by datapackage.json and datasets metadata.

    This records the exact files seen by the validator at this commit. Missing paths
    are included without a digest so the manifest is still useful when validation fails.
    """
    base_path = os.path.dirname(os.path.abspath(datapackage_path))
    entries = []
    seen_paths = set()

    add_manifest_entry(entries, seen_paths, base_path, datapackage_path, "datapackage", True)

    descriptor = raw_dp_descriptor or {}
    for res in descriptor.get("resources", []) or []:
        if not isinstance(res, dict):
            continue
        name = res.get("name") or "<unnamed>"
        add_manifest_path_value(
            entries,
            seen_paths,
            base_path,
            res.get("path"),
            f"datapackage.resources.{name}.path",
            True,
        )
        add_manifest_path_value(
            entries,
            seen_paths,
            base_path,
            res.get("schema"),
            f"datapackage.resources.{name}.schema",
            False,
        )
        add_manifest_path_value(
            entries,
            seen_paths,
            base_path,
            res.get("jsonSchema"),
            f"datapackage.resources.{name}.jsonSchema",
            False,
        )

    if datasets_data is not None:
        rows = datasets_data if isinstance(datasets_data, list) else [datasets_data]
        candidate_dirs = collect_candidate_data_dirs(package, base_path) if package else [base_path]

        for row_index, ds in enumerate(rows, start=1):
            if not isinstance(ds, dict):
                continue
            dataset_id = ds.get("dataset_internal_id") or f"row {row_index}"
            dataset_files = ds.get("dataset_file", []) or []
            if not isinstance(dataset_files, list):
                continue

            for group_index, file_group in enumerate(dataset_files, start=1):
                if not isinstance(file_group, dict):
                    continue
                file_names = file_group.get("dataset_file_names", []) or []
                if not isinstance(file_names, list):
                    continue
                for file_name in file_names:
                    if not isinstance(file_name, str):
                        continue
                    resolved = resolve_dataset_file_path(base_path, file_name, candidate_dirs)
                    source = f"datasets.{dataset_id}.dataset_file[{group_index}].dataset_file_names"
                    add_manifest_entry(
                        entries,
                        seen_paths,
                        base_path,
                        resolved or file_name,
                        source,
                        True,
                    )

    return {
        "schema_version": "1.0",
        "repo": os.getenv("GITHUB_REPOSITORY") or None,
        "commit_sha": os.getenv("GITHUB_SHA") or None,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "datapackage": datapackage_path,
        "files": sorted(entries, key=lambda e: e["path"]),
    }


def value_matches_declared_type(value, variable_type, factor_values=None):
    text = str(value).strip()
    if variable_type == "string":
        return True
    if variable_type == "boolean":
        return text.lower() in {"true", "false", "0", "1"}
    if variable_type == "numeric":
        # Normalize only a complete decimal-comma number in an already parsed cell.
        if "," in text:
            if not re.fullmatch(r"[+-]?\d+,\d+(?:[eE][+-]?\d+)?", text):
                return False
            text = text.replace(",", ".")
        try:
            return math.isfinite(float(text))
        except (TypeError, ValueError):
            return False
    if variable_type == "integer":
        return re.fullmatch(r"[+-]?\d+", text) is not None
    if variable_type == "factor":
        return text in (factor_values or set())
    return False


def validate_recording_metadata(dataset_rows, schema_version=None):
    """Checks about recording declarations that do not require recording bytes."""
    errors = []
    rows = dataset_rows if isinstance(dataset_rows, list) else [dataset_rows]
    for ds in rows:
        if not isinstance(ds, dict):
            continue
        dataset_id = ds.get("dataset_internal_id", "<unnamed>")
        groups = ds.get("dataset_file", [])
        for group_index, group in enumerate(groups if isinstance(groups, list) else []):
            if not isinstance(group, dict):
                continue
            prefix = ["dataset_file", group_index]
            variables = group.get("dataset_file_variables", [])
            for variable_index, variable in enumerate(variables if isinstance(variables, list) else []):
                if not isinstance(variable, dict) or variable.get("dataset_file_variables_type") != "factor":
                    continue
                levels = variable.get("dataset_file_variables_factor_levels", [])
                if not isinstance(levels, list):
                    continue  # Schema validation reports the invalid structure.
                values = [level.get("value") for level in levels if isinstance(level, dict)]
                if any(not isinstance(value, str) for value in values) or len(set(values)) != len(levels):
                    errors.append({
                        "message": f"[dataset {dataset_id}] Duplicate or invalid factor-level values",
                        "path": prefix + ["dataset_file_variables", variable_index, "dataset_file_variables_factor_levels"],
                    })
            datetime_metadata = group.get("dataset_file_datetime", {})
            if schema_version != "4.0.0" and isinstance(datetime_metadata, dict) and datetime_metadata.get("dataset_file_datetime_source") == "collection":
                _, parse_errors, _, config_errors = parse_collection_timestamp(datetime_metadata)
                if parse_errors or config_errors:
                    errors.append({
                        "message": f"[dataset {dataset_id}] Collection date does not match its declared format or has invalid metadata",
                        "path": prefix + ["dataset_file_datetime"],
                    })
    return errors


def recording_submission(dataset_rows, package, base_path, allow_metadata_only=False):
    """Classify declarations, never infer metadata-only from missing files."""
    rows = dataset_rows if isinstance(dataset_rows, list) else [dataset_rows]
    rows = [row for row in rows if isinstance(row, dict)]
    with_recordings = [bool(row.get("dataset_file")) for row in rows]
    errors = []
    scope = "metadata_only" if allow_metadata_only and rows and not any(with_recordings) else "metadata_and_data"
    files = []
    candidate_dirs = collect_candidate_data_dirs(package, base_path)
    for ds in rows:
        groups = ds.get("dataset_file", [])
        for group_index, group in enumerate(groups if isinstance(groups, list) else []):
            if not isinstance(group, dict):
                continue
            names = group.get("dataset_file_names", [])
            for name in names if isinstance(names, list) else []:
                if not isinstance(name, str):
                    continue
                resolved = resolve_dataset_file_path(base_path, name, candidate_dirs)
                present = bool(resolved and os.path.isfile(resolved))
                files.append({
                    "dataset_id": ds.get("dataset_internal_id"),
                    "file_group": group_index + 1,
                    "path": name,
                    "present": present,
                })
                if not present:
                    errors.append({
                        "message": f"[dataset {ds.get('dataset_internal_id')}] Referenced file does not exist or is not a regular file: '{name}'. Declared recordings are required, including when none are present.",
                        "path": ["dataset_file", group_index, "dataset_file_names"],
                    })
    paths = {item["path"] for item in files}
    present_paths = {item["path"] for item in files if item["present"]}
    coverage = {
        "metadata": "not_assessed", "recordings": "not_assessed",
        "declared_file_count": len(paths), "present_file_count": len(present_paths),
        "dataset_count": len(rows), "datasets_with_files": sum(with_recordings),
        "datasets_without_files": len(rows) - sum(with_recordings),
        "files": files,
    }
    return scope, coverage, errors


VALIDATION_LIMITS = (
    "Validation checks GLC metadata requirements and, where assessed, recording structure "
    "and declared value formats. It does not independently verify scientific accuracy, "
    "recalculate summary statistics, confirm preprocessing or calibration, verify usable "
    "recording duration or contiguity, or compare declared sampling intervals with observed timestamps."
)


WARNING_TYPES = {
    "uncalibrated_devices": "Uncalibrated devices",
    "empty_values": "Empty values",
    "row_width": "Rows with extra or missing cells",
    "extra_columns": "Columns not described in metadata",
    "unreferenced_participants": "Participants without linked datasets",
    "unchecked_resource": "Additional resources not assessed",
    "profile_override": "Declared profile replaced by canonical profile",
    "legacy_sampling": "Legacy sampling or file-classification notices",
    "other": "Other warnings",
}


def warn_uncalibrated_devices(devices):
    """Report the declared calibration limitation once per physical device."""
    rows = devices if isinstance(devices, list) else [devices]
    return [
        {
            "message": (
                f"Device {device.get('device_internal_id', '<unknown>')} is declared uncalibrated. "
                "No applicable calibration date was supplied. Under GLC policy, this includes "
                "devices whose calibration records are unavailable. Consider this limitation "
                "when assessing measurement accuracy."
            ),
            "path": [index, "device_calibration_date"],
        }
        for index, device in enumerate(rows)
        if isinstance(device, dict) and device.get("device_calibration_date") == "uncalibrated"
    ]


def warning_type(warning):
    message = warning.get("message", "") if isinstance(warning, dict) else str(warning)
    for text, category in (
        ("is declared uncalibrated", "uncalibrated_devices"),
        ("empty values", "empty_values"),
        ("cells than the", "row_width"),
        ("undeclared extra columns", "extra_columns"),
        ("not referenced by any dataset", "unreferenced_participants"),
        ("resource not validated", "unchecked_resource"),
        ("canonical validator profile is enforced", "profile_override"),
        ("appears irregular", "legacy_sampling"),
        ("appears highly regular", "legacy_sampling"),
        ("has very few rows", "legacy_sampling"),
    ):
        if text in message:
            return category
    return "other"


def summarize_warnings(warnings):
    counts = Counter(warning_type(warning) for warning in warnings)
    return [{"type": category, "label": WARNING_TYPES[category], "count": count}
            for category, count in counts.items()]


def write_validation_html(report, manifest, output_path):
    """Standalone, escaped report; fingerprints and validation outcomes stay distinct."""
    escape = lambda value: html.escape(str(value))
    coverage = report.get("coverage", {})
    def messages(items):
        return "<ul>" + "".join(f"<li>{escape(item.get('message', item))}</li>" for item in items) + "</ul>"
    grouped_warnings = "".join(
        f"<details><summary>{escape(group['label'])}: {group['count']} instance(s)</summary>"
        + messages([warning for warning in report["warnings"] if warning_type(warning) == group["type"]])
        + "</details>" for group in summarize_warnings(report["warnings"])
    )
    recording_rows = "".join(
        f"<tr><td>{escape(item.get('dataset_id'))}</td><td>{escape(item.get('file_group'))}</td>"
        f"<td>{escape(item.get('path'))}</td><td>{escape(item.get('outcome', 'not_assessed'))}</td></tr>"
        for item in coverage.get("files", [])
    )
    inventory_rows = "".join(
        f"<tr><td>{escape(item['path'])}</td><td>{escape(item['exists'])}</td>"
        f"<td>{escape(item.get('size_bytes'))}</td><td><code>{escape(item.get('sha256') or '—')}</code></td></tr>"
        for item in manifest.get("files", [])
    )
    document = f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>GLC validation report</title>
<style>body{{font:16px system-ui;max-width:1100px;margin:2rem auto;padding:1rem}}table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;border:1px solid #ccc;padding:.5rem}}code{{overflow-wrap:anywhere}}.notice{{background:#f4f4f4;padding:1rem}}</style>
<h1>GLC validation: {escape(report['status'])}</h1>
<p>Scope: {escape(report.get('validation_scope', 'not_determined'))}. Metadata: {escape(coverage.get('metadata'))}. Recordings: {escape(coverage.get('recordings'))}.</p>
<p>Dataset records listing recordings: {escape(coverage.get('datasets_with_files', 'not assessed'))}. Dataset records without recording lists: {escape(coverage.get('datasets_without_files', 'not assessed'))}. Recording results cover listed files only, not all data collected in the study.</p>
<p>Repository: {escape(report.get('repo'))} · Commit: {escape(report.get('commit_sha'))} · Validator: {escape(report.get('validator_version'))} · Schema: {escape(report.get('schema_version'))}</p>
<p class="notice">{escape(VALIDATION_LIMITS)}</p>
<h2>Recording coverage</h2><table><tr><th>Dataset</th><th>Group</th><th>File</th><th>Outcome</th></tr>{recording_rows}</table>
<h2>Errors</h2>{messages(report['errors'])}<h2 id="warnings">Warnings ({report['warning_count']})</h2>{grouped_warnings}
<h2>Submitted-file inventory</h2><p>Hashes identify submitted bytes, not successful validation. Unrelated repository files are outside this inventory and recording-validation scope.</p>
<table><tr><th>Path</th><th>Present</th><th>Bytes</th><th>SHA-256</th></tr>{inventory_rows}</table></html>'''
    Path(output_path).write_text(document, encoding="utf-8")


def validate_declared_column_values(
    data_rows, declared_variables, available_columns, file_name, label, variable_path, warnings, skip_types=()
):
    errors = []
    for variable_index, variable in enumerate(declared_variables):
        if not isinstance(variable, dict):
            continue
        column_name = variable.get("dataset_file_variables_name")
        variable_type = variable.get("dataset_file_variables_type")
        if variable_type in skip_types:
            continue
        if not isinstance(column_name, str) or not column_name or not variable_type:
            continue
        if column_name not in available_columns:
            continue

        factor_levels = variable.get("dataset_file_variables_factor_levels", []) or []
        factor_values = {
            level.get("value")
            for level in factor_levels
            if isinstance(level, dict) and isinstance(level.get("value"), str)
        }
        if variable_type == "factor" and len(factor_values) != len(factor_levels):
            errors.append(
                {
                    "message": (
                        f"{label} Variable '{column_name}' has duplicate or invalid factor-level values"
                    ),
                    "path": variable_path + [variable_index, "dataset_file_variables_factor_levels"],
                }
            )

        empty_count = 0
        invalid_count = 0
        invalid_examples = []
        for row_index, row in enumerate(data_rows, start=1):
            if not isinstance(row, dict):
                continue
            raw_value = row.get(column_name, "")
            text = "" if raw_value is None else str(raw_value).strip()
            if text == "":
                empty_count += 1
                continue
            if not value_matches_declared_type(text, variable_type, factor_values):
                invalid_count += 1
                if len(invalid_examples) < 5:
                    invalid_examples.append(f"row {row_index}: {text!r}")

        if empty_count:
            warnings.append(
                {
                    "message": (
                        f"{label} File '{file_name}' column '{column_name}' contains "
                        f"{empty_count}/{len(data_rows)} empty values"
                    ),
                    "path": variable_path + [variable_index],
                }
            )
        if invalid_count:
            examples = ", ".join(invalid_examples)
            errors.append(
                {
                    "message": (
                        f"{label} File '{file_name}' column '{column_name}' is declared as {variable_type} "
                        f"but contains {invalid_count}/{len(data_rows)} invalid non-empty values. "
                        f"Examples: {examples}"
                    ),
                    "path": variable_path + [variable_index, "dataset_file_variables_type"],
                }
            )
    return errors


def validate_dataset_file_content(dataset_rows, package: Package, base_path: str, warnings, outcomes=None):
    errors = []
    rows = dataset_rows if isinstance(dataset_rows, list) else [dataset_rows]
    candidate_dirs = collect_candidate_data_dirs(package, base_path)

    for i, ds in enumerate(rows, start=1):
        if not isinstance(ds, dict):
            continue

        dataset_id = ds.get("dataset_internal_id") or f"row {i}"
        schema_version = ds.get("schema_version")
        ds_datetime = ds.get("dataset_datetime", {})
        dataset_files = ds.get("dataset_file", []) or []

        if not isinstance(dataset_files, list):
            errors.append(
                {
                    "message": f"[dataset {dataset_id}] dataset_file must be an array",
                    "path": ["dataset_file"],
                }
            )
            continue

        for j, file_obj in enumerate(dataset_files):
            if not isinstance(file_obj, dict):
                errors.append(
                    {
                        "message": f"[dataset {dataset_id} file {j+1}] dataset_file entry must be an object",
                        "path": ["dataset_file", j],
                    }
                )
                continue

            file_names = file_obj.get("dataset_file_names", []) or []
            if not isinstance(file_names, list):
                errors.append(
                    {
                        "message": f"[dataset {dataset_id} file {j+1}] dataset_file_names must be an array",
                        "path": ["dataset_file", j, "dataset_file_names"],
                    }
                )
                continue

            declared_vars = file_obj.get("dataset_file_variables", []) or []
            if not isinstance(declared_vars, list):
                errors.append(
                    {
                        "message": f"[dataset {dataset_id} file {j+1}] dataset_file_variables must be an array",
                        "path": ["dataset_file", j, "dataset_file_variables"],
                    }
                )
                continue

            declared_col_names = []
            for k, v in enumerate(declared_vars):
                if not isinstance(v, dict):
                    errors.append(
                        {
                            "message": f"[dataset {dataset_id} file {j+1}] dataset_file_variables entry must be an object",
                            "path": ["dataset_file", j, "dataset_file_variables", k],
                        }
                    )
                    continue
                col_name = v.get("dataset_file_variables_name")
                if isinstance(col_name, str) and col_name:
                    declared_col_names.append(col_name)
                term_obj = v.get("dataset_file_variables_term")
                if not isinstance(term_obj, dict) or not term_obj.get("variable_term"):
                    errors.append(
                        {
                            "message": (
                                f"[dataset {dataset_id} file {j+1}] Missing or invalid dataset_file_variables_term "
                                f"for declared variable '{col_name}'"
                            ),
                            "path": ["dataset_file", j, "dataset_file_variables", k, "dataset_file_variables_term"],
                        }
                    )

            file_format = file_obj.get("dataset_file_format", "")
            encoding_list = file_obj.get("dataset_file_encoding", []) or []
            encoding_hint = encoding_list[0] if isinstance(encoding_list, list) and encoding_list else "utf-8"
            is_aux = file_obj.get("dataset_file_auxiliary")
            header_row_hint = file_obj.get("dataset_file_header_row")

            for f_idx, file_name in enumerate(file_names):
                error_start = len(errors)
                outcome = next((item for item in (outcomes or []) if
                    item["dataset_id"] == ds.get("dataset_internal_id")
                    and item["file_group"] == j + 1 and item["path"] == file_name), None)
                if outcome is not None:
                    outcome["outcome"] = "fail"  # A failed read/early exit cannot count as passing.
                resolved = resolve_dataset_file_path(base_path, file_name, candidate_dirs)
                label = f"[dataset {dataset_id} file {j+1}]"

                if not resolved:
                    errors.append(
                        {
                            "message": f"{label} Referenced file does not exist: '{file_name}'",
                            "path": ["dataset_file", j, "dataset_file_names", f_idx],
                        }
                    )
                    continue

                row_width_issues = []
                headers, data_rows, read_error = read_tabular_file(
                    resolved,
                    format_hint=file_format,
                    encoding_hint=encoding_hint,
                    header_row_hint=header_row_hint if isinstance(header_row_hint, int) else None,
                    declared_headers=declared_col_names,
                    row_width_issues=row_width_issues,
                )
                if read_error:
                    errors.append(
                        {
                            "message": f"{label} Failed reading file '{file_name}': {read_error}",
                            "path": ["dataset_file", j, "dataset_file_names", f_idx],
                        }
                    )
                    continue

                for issue in row_width_issues:
                    direction = "fewer" if issue["kind"] == "too_few" else "more"
                    handling = (
                        "missing trailing cells were treated as empty"
                        if issue["kind"] == "too_few"
                        else "surplus cells were ignored"
                    )
                    example_rows = issue["rows"][:10]
                    example_suffix = (
                        ""
                        if issue["count"] <= len(example_rows)
                        else f" (first {len(example_rows)} shown)"
                    )
                    warnings.append(
                        {
                            "message": (
                                f"{label} File '{file_name}' has {issue['count']} data row(s) with "
                                f"{direction} cells than the {issue['expected']}-column header; "
                                f"{handling}. Rows: {example_rows}{example_suffix}"
                            ),
                            "path": ["dataset_file", j, "dataset_file_names", f_idx],
                        }
                    )

                # Column checks
                missing_declared = [c for c in declared_col_names if c not in headers]
                if missing_declared:
                    errors.append(
                        {
                            "message": (
                                f"{label} File '{file_name}' is missing declared columns: {missing_declared}"
                            ),
                            "path": ["dataset_file", j, "dataset_file_variables"],
                        }
                    )

                extras = [c for c in headers if c not in declared_col_names]
                if extras:
                    warnings.append(
                        {
                            "message": f"{label} File '{file_name}' has undeclared extra columns: {extras}",
                            "path": ["dataset_file", j, "dataset_file_variables"],
                        }
                    )

                if schema_version in MODERN_SCHEMA_VERSIONS:
                    errors += validate_declared_column_values(
                        data_rows,
                        declared_vars,
                        headers,
                        file_name,
                        label,
                        ["dataset_file", j, "dataset_file_variables"],
                        warnings,
                        skip_types=temporal.TYPES if schema_version == "4.0.0" else (),
                    )

                if schema_version == "4.0.0":
                    errors += temporal.validate_values(data_rows, declared_vars, headers,
                        f"{label} File '{file_name}'", ["dataset_file", j, "dataset_file_variables"], warnings)
                    if outcome is not None:
                        outcome["outcome"] = "fail" if len(errors) > error_start else "pass"
                    continue

                # Datetime metadata checks
                uses_file_group_datetime = schema_version in MODERN_SCHEMA_VERSIONS
                dt_meta = (
                    file_obj.get("dataset_file_datetime", {})
                    if uses_file_group_datetime
                    else ds_datetime if isinstance(ds_datetime, dict) else {}
                )
                datetime_prefix = "dataset_file_datetime" if uses_file_group_datetime else "dataset_datetime"
                datetime_path = (
                    ["dataset_file", j, "dataset_file_datetime"]
                    if uses_file_group_datetime
                    else ["dataset_datetime"]
                )
                datetime_source = (
                    dt_meta.get("dataset_file_datetime_source")
                    if uses_file_group_datetime and isinstance(dt_meta, dict)
                    else "column"
                )
                date_col = dt_meta.get(f"{datetime_prefix}_date") if isinstance(dt_meta, dict) else None
                time_col = dt_meta.get(f"{datetime_prefix}_time") if isinstance(dt_meta, dict) else None
                if datetime_source == "column" and isinstance(date_col, str) and date_col and date_col not in headers:
                    errors.append(
                        {
                            "message": f"{label} File '{file_name}' missing datetime/date column '{date_col}'",
                            "path": datetime_path + [f"{datetime_prefix}_date"],
                        }
                    )
                if datetime_source == "column" and isinstance(time_col, str) and time_col and time_col not in headers:
                    errors.append(
                        {
                            "message": f"{label} File '{file_name}' missing time column '{time_col}'",
                            "path": datetime_path + [f"{datetime_prefix}_time"],
                        }
                    )

                if datetime_source == "collection":
                    timestamps, parse_errors, checked_count, config_errors = parse_collection_timestamp(
                        dt_meta,
                        field_prefix=datetime_prefix,
                    )
                else:
                    timestamps, parse_errors, checked_count, config_errors = parse_timestamps_from_rows(
                        data_rows,
                        dt_meta,
                        field_prefix=datetime_prefix,
                    )
                for ce in config_errors:
                    errors.append(
                        {
                            "message": f"{label} Datetime metadata config issue: {ce}",
                            "path": datetime_path,
                        }
                    )
                if checked_count > 0 and parse_errors > 0:
                    errors.append(
                        {
                            "message": (
                                f"{label} File '{file_name}' has {parse_errors}/{checked_count} "
                                "datetime values that do not match declared format"
                            ),
                            "path": datetime_path,
                        }
                    )

                # Legacy wearable-vs-auxiliary heuristic. Schema 3 role does not imply modality.
                reg = regularity_ratio(timestamps)
                if schema_version not in MODERN_SCHEMA_VERSIONS and is_aux is False:
                    if len(data_rows) < 2:
                        warnings.append(
                            {
                                "message": f"{label} Wearable file '{file_name}' has very few rows",
                                "path": ["dataset_file", j, "dataset_file_names", f_idx],
                            }
                        )
                    if reg is not None and reg < 0.6:
                        warnings.append(
                            {
                                "message": (
                                    f"{label} Wearable file '{file_name}' appears irregular in sampling "
                                    f"(dominant interval ratio={reg:.2f})"
                                ),
                                "path": ["dataset_file", j],
                            }
                        )
                elif schema_version not in MODERN_SCHEMA_VERSIONS and is_aux is True:
                    if reg is not None and reg >= 0.9 and len(timestamps) >= 20:
                        warnings.append(
                            {
                                "message": (
                                    f"{label} Auxiliary file '{file_name}' appears highly regular time-series; "
                                    "confirm dataset_file_auxiliary is correct"
                                ),
                                "path": ["dataset_file", j, "dataset_file_auxiliary"],
                            }
                        )

                if outcome is not None:
                    outcome["outcome"] = "fail" if len(errors) > error_start else "pass"

    return errors

# ----------------------------
# Canonical core schemas bundled in the validator image
# ----------------------------
VALIDATOR_ROOT = Path(__file__).parent.resolve()
CANONICAL_SCHEMAS_DIR = VALIDATOR_ROOT / "schemas"
SCHEMA_3_VERSIONS = {"3.0.0", "3.0.1", "3.0.2", "3.1.0", "3.2.0"}
MODERN_SCHEMA_VERSIONS = SCHEMA_3_VERSIONS | {"4.0.0"}
SUPPORTED_SCHEMA_VERSIONS = {"1.0.0", "2.0.0"} | MODERN_SCHEMA_VERSIONS

CORE_JSON_RESOURCES = {"study", "datasets", "devices", "device_datasheets"}
CORE_TABULAR_RESOURCES = {"participants", "participant_characteristics"}


def get_versioned_schema_dir(schema_version: str) -> Path:
    return CANONICAL_SCHEMAS_DIR / schema_version


def get_core_json_schema_path(resource_name: str, schema_version: str) -> Path:
    schema_dir = get_versioned_schema_dir(schema_version)
    mapping = {
        "study": schema_dir / "study.schema.json",
        "datasets": schema_dir / "dataset.schema.json",
        "devices": schema_dir / "device.schema.json",
        "device_datasheets": schema_dir / "device_datasheet.schema.json",
    }
    return mapping[resource_name]


def get_core_tabular_schema_path(resource_name: str, schema_version: str) -> Path:
    schema_dir = get_versioned_schema_dir(schema_version)
    mapping = {
        "participants": schema_dir / "participants.schema.json",
        "participant_characteristics": schema_dir / "participant_characteristics.schema.json",
    }
    return mapping[resource_name]


def get_profile_path(schema_version: str) -> Path:
    profile_filename = (
        "glc-dp-profile.json"
        if schema_version in MODERN_SCHEMA_VERSIONS
        else "gleam-dp-profile.json"
    )
    return get_versioned_schema_dir(schema_version) / profile_filename

# ----------------------------
# Main
# ----------------------------
CORE_REQUIRED = {"study", "participants", "datasets", "devices", "device_datasheets"}
CORE_OPTIONAL = {"participant_characteristics"}  # optional now
ALL_CORE = CORE_REQUIRED | CORE_OPTIONAL


def validate_crossrefs(datapackage_path: str):
    base_path = os.path.dirname(os.path.abspath(datapackage_path))

    errors = []
    warnings = []
    validation_scope = "not_determined"
    coverage = {"metadata": "not_assessed", "recordings": "not_assessed", "files": []}
    datasets_data = None

    report = {
        "status": "unknown",
        "repo": os.getenv("GITHUB_REPOSITORY") or None,
        "commit_sha": os.getenv("GITHUB_SHA") or None,
        "validator_version": get_validator_version(),
        "validator_image": os.getenv("VALIDATOR_IMAGE") or None,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "datapackage": datapackage_path,
        "core_schema_source": "container",
        "profile_source": "container",
        "warnings": [],
        "errors": []
    }
    # ---- Load package (error if datapackage missing or invalid)
    package = None
    raw_dp_descriptor = None
    schema_version = None
    has_valid_schema_bundle = False

    try:
        if not os.path.exists(datapackage_path):
            errors.append({
                "message": f"[datapackage] datapackage.json not found: {datapackage_path}",
                "path": ["<root>"]
            })
        else:
            raw_dp_descriptor, sanitized_dp_descriptor = build_sanitized_package_descriptor(datapackage_path)
            package = Package(sanitized_dp_descriptor, basepath=base_path)

    except Exception as e:
        errors.append({
            "message": f"[datapackage] Failed to load datapackage.json: {e}",
            "path": ["<root>"]
        })

    if package: 

        dp_descriptor = raw_dp_descriptor or package.to_descriptor()
        declared_profile = dp_descriptor.get("profile")
        schema_version = dp_descriptor.get("schema_version")
        report["schema_version"] = schema_version
        missing_required_resources = {
            resource_name
            for resource_name in CORE_REQUIRED
            if not get_resource_safe(package, resource_name)
        }

        if not schema_version:
            errors.append(
                {
                    "message": "[datapackage] Missing required field: schema_version",
                    "path": ["schema_version"],
                }
            )
        elif schema_version not in SUPPORTED_SCHEMA_VERSIONS:
            errors.append(
                {
                    "message": f"[datapackage] Unsupported schema version: {schema_version}",
                    "path": ["schema_version"],
                }
            )
        else:
            versioned_schema_dir = get_versioned_schema_dir(schema_version)
            if not versioned_schema_dir.exists():
                errors.append(
                    {
                        "message": f"[datapackage] Schema version folder does not exist: {versioned_schema_dir}",
                        "path": ["schema_version"],
                    }
                )
            else:
                has_valid_schema_bundle = True

        allowed_profiles = {"data-package"}
        if schema_version:
            profile_filename = (
                "glc-dp-profile.json"
                if schema_version in MODERN_SCHEMA_VERSIONS
                else "gleam-dp-profile.json"
            )
            allowed_profiles.add(f"schemas/{schema_version}/{profile_filename}")
            allowed_profiles.add(profile_filename)

        if declared_profile and declared_profile not in allowed_profiles:
            warnings.append(
                {
                    "message": (
                        f"[profile] Dataset declares profile '{declared_profile}', "
                        "but canonical validator profile is enforced"
                    ),
                    "path": ["profile"],
                }
            )
        # ---- Profile validation using canonical bundled profile
        profile_path = str(get_profile_path(schema_version)) if has_valid_schema_bundle else None
        if profile_path and os.path.exists(profile_path):
            errors += validate_profile(
                datapackage_path,
                profile_path,
                missing_resource_names=missing_required_resources,
            )
        elif has_valid_schema_bundle:
            errors.append(
                {
                    "message": f"[profile] Canonical profile missing inside validator image: {profile_path or '<unknown>'}",
                    "path": ["<root>"],
                }
            )

        # ---- Helper: require a resource exists
        def require_resource(name: str):
            res = get_resource_safe(package, name)
            if not res:
                errors.append({"message": f"[{name}] Required resource is missing", "path": ["resources"]})
                return None
            return res

        # ---- Load core resources via package.get_resource
        study_res = require_resource("study")
        participants_res = require_resource("participants")
        datasets_res = require_resource("datasets")
        devices_res = require_resource("devices")
        datasheets_res = require_resource("device_datasheets")

        # Optional
        characteristics_res = get_resource_safe(package, "participant_characteristics")

        # ----------------------------
        # Phase 1: Validate resources (tabular + JSON)
        # ----------------------------
        def validate_tabular_resource(res):
            """
            Validate a tabular resource.

            Core tabular resources use canonical schemas bundled in the validator image.
            Additional tabular resources may use dataset-declared schemas.
            """
            desc = res.to_descriptor()
            name = res.name
            dataset_schema_decl = desc.get("schema")
            path_rel = desc.get("path")

            # These resources are validated together later so foreign keys can be checked.
            if name in {"participants", "participant_characteristics"}:
                return

            if not path_rel:
                errors.append({"message": f"[{name}] Missing 'path' in resource descriptor", "path": ["resources"]})
                return

            data_path = resolve_local_path(base_path, path_rel)
            data_exists = os.path.exists(data_path)

            if not data_exists:
                errors.append(
                    {
                        "message": f"[{name}] Data path does not exist: {data_path}",
                        "path": ["resources"],
                    }
                )
                return

            # ---- Core tabular resources: ignore dataset schema, force canonical schema
            if name in CORE_TABULAR_RESOURCES:
                if not has_valid_schema_bundle:
                    errors.append(
                        {
                            "message": f"[{name}] Cannot resolve canonical schema without a valid datapackage schema_version",
                            "path": ["schema_version"],
                        }
                    )
                    return

                forced_schema_path = str(get_core_tabular_schema_path(name, schema_version))

                if not os.path.exists(forced_schema_path):
                    errors.append(
                        {
                            "message": f"[{name}] Canonical Table Schema missing inside validator image: {forced_schema_path}",
                            "path": ["resources"],
                        }
                    )
                    return

                try:
                    desc_override = dict(desc)
                    desc_override["path"] = path_rel

                    # Load canonical schema contents directly so Frictionless does not
                    # reject an absolute schema path as "unsafe"
                    with open(forced_schema_path, "r", encoding="utf-8") as sf:
                        desc_override["schema"] = json.load(sf)

                    forced_pkg = Package({"resources": [desc_override]}, basepath=base_path)
                    forced_res = forced_pkg.resources[0]
                    fr_report = forced_res.validate()

                    for task in fr_report.to_dict().get("tasks", []):
                        for err in task.get("errors", []):
                            errors.append(
                                {
                                    "message": f"[{name}] {err['message']}",
                                    "path": err.get("fieldName", "<row>"),
                                }
                            )

                except Exception as e:
                    errors.append(
                        {
                            "message": f"[{name}] Failed validating core tabular resource with canonical schema: {e}",
                            "path": ["resources"],
                        }
                    )
                return

            # ---- Additional tabular resources: use dataset-declared schema
            if dataset_schema_decl:
                fr_report = res.validate()
                for task in fr_report.to_dict().get("tasks", []):
                    for err in task.get("errors", []):
                        errors.append(
                            {
                                "message": f"[{name}] {err['message']}",
                                "path": err.get("fieldName", "<row>"),
                            }
                        )
            else:
                if name in ALL_CORE:
                    errors.append(
                        {
                            "message": f"[{name}] Core tabular resource is missing 'schema'",
                            "path": ["resources"],
                        }
                    )
                else:
                    (errors if schema_version in {"3.1.0", "3.2.0", "4.0.0"} else warnings).append(
                        {
                            "message": (f"[{name}] Missing required schema for declared additional tabular resource"
                                        if schema_version in {"3.1.0", "3.2.0", "4.0.0"} else
                                        f"[{name}] No Table Schema declared; additional tabular resource not validated"),
                            "path": ["resources", name],
                        }
                    )

        def validate_json_entity_resource(res, label_fallback=None):
            """
            Validate a JSON entity resource.

            Core JSON resources use canonical schemas bundled in the validator image.
            Additional JSON resources may use dataset-declared jsonSchema.
            Supports path to file or directory (directory => validate each *.json).
            """
            if not res:
                return None

            desc = res.to_descriptor()
            name = res.name
            path_rel = desc.get("path")
            schema_rel = desc.get("jsonSchema")

            if not path_rel:
                errors.append({"message": f"[{name}] Missing 'path' in resource descriptor", "path": ["resources"]})
                return None

            data_path = resolve_local_path(base_path, path_rel)
            data_exists = os.path.exists(data_path)

            if not data_exists:
                errors.append(
                    {
                        "message": f"[{name}] Data path does not exist: {data_path}",
                        "path": ["resources"],
                    }
                )
                return None

            # ---- Core JSON resources: ignore dataset jsonSchema, force canonical schema
            if name in CORE_JSON_RESOURCES:
                if not has_valid_schema_bundle:
                    errors.append(
                        {
                            "message": f"[{name}] Cannot resolve canonical schema without a valid datapackage schema_version",
                            "path": ["schema_version"],
                        }
                    )
                    return None

                schema_path = str(get_core_json_schema_path(name, schema_version))

                if not os.path.exists(schema_path):
                    errors.append(
                        {
                            "message": f"[{name}] Canonical JSON Schema missing inside validator image: {schema_path}",
                            "path": ["resources"],
                        }
                    )
                    return None

            else:
                # ---- Additional JSON resources: use dataset-declared schema
                if not schema_rel:
                    if name in ALL_CORE:
                        errors.append(
                            {
                                "message": f"[{name}] Core JSON resource is missing 'jsonSchema'",
                                "path": ["resources"],
                            }
                        )
                    else:
                        (errors if schema_version in {"3.1.0", "3.2.0", "4.0.0"} else warnings).append(
                            {
                                "message": (f"[{name}] Missing required jsonSchema for declared additional JSON resource"
                                            if schema_version in {"3.1.0", "3.2.0", "4.0.0"} else
                                            f"[{name}] No JSON Schema declared; additional JSON resource not validated"),
                                "path": ["resources", name],
                            }
                        )
                    return None

                if schema_rel.startswith(("http://", "https://", "file://")):
                    errors.append(
                        {
                            "message": f"[{name}] Remote jsonSchema is not supported by this validator: {schema_rel}",
                            "path": ["resources"],
                        }
                    )
                    return None

                schema_path = resolve_local_path(base_path, schema_rel)

                if not os.path.exists(schema_path):
                    errors.append(
                        {
                            "message": f"[{name}] Declares jsonSchema but schema file does not exist: {schema_path}",
                            "path": ["resources"],
                        }
                    )
                    return None

            data = load_json_resource_from_path(data_path)
            errors_local = validate_against_json_schema(data, schema_path, label_fallback or name)
            errors.extend(errors_local)
            return data

        def validate_core_tabular_bundle():
            """
            Validate core tabular resources that need package context
            (e.g. foreign keys from participant_characteristics -> participants).
            """
            bundle_resources = []

            for res_name in ["participants", "participant_characteristics"]:
                if not has_valid_schema_bundle:
                    errors.append(
                        {
                            "message": "[tabular bundle] Cannot resolve canonical schemas without a valid datapackage schema_version",
                            "path": ["schema_version"],
                        }
                    )
                    return

                res = get_resource_safe(package, res_name)
                if not res:
                    continue

                desc = res.to_descriptor()
                path_rel = desc.get("path")

                if not path_rel:
                    errors.append(
                        {
                            "message": f"[{res_name}] Missing 'path' in resource descriptor",
                            "path": ["resources"],
                        }
                    )
                    continue

                data_path = resolve_local_path(base_path, path_rel)
                if not os.path.exists(data_path):
                    errors.append(
                        {
                            "message": f"[{res_name}] Data path does not exist: {data_path}",
                            "path": ["resources"],
                        }
                    )
                    continue

                schema_path = get_core_tabular_schema_path(res_name, schema_version)
                if not os.path.exists(schema_path):
                    errors.append(
                        {
                            "message": f"[{res_name}] Canonical Table Schema missing inside validator image: {schema_path}",
                            "path": ["resources"],
                        }
                    )
                    continue

                desc_override = dict(desc)
                desc_override["path"] = path_rel

                with open(schema_path, "r", encoding="utf-8") as sf:
                    desc_override["schema"] = json.load(sf)

                bundle_resources.append(desc_override)

            if not bundle_resources:
                return

            try:
                bundle_pkg = Package({"resources": bundle_resources}, basepath=base_path)
                bundle_report = bundle_pkg.validate()

                for task in bundle_report.to_dict().get("tasks", []):
                    task_name = task.get("name") or "tabular"
                    for err in task.get("errors", []):
                        errors.append(
                            {
                                "message": f"[{task_name}] {err['message']}",
                                "path": err.get("fieldName", "<row>"),
                            }
                        )
            except Exception as e:
                errors.append(
                    {
                        "message": f"[tabular bundle] Failed validating core tabular resources together: {e}",
                        "path": ["resources"],
                    }
                )

        # Validate each resource according to what it is + what it declares
        participants_table = None
        characteristics_table = None
        study_data = None
        datasets_data = None
        devices_data = None
        datasheets_data = None

        try:
            for res in package.resources:
                desc = res.to_descriptor()
                is_tabular = getattr(res, "tabular", False)

                if is_tabular:
                    validate_tabular_resource(res)

                else:
                    # Only validate non-core JSON resources here
                    if res.name not in CORE_JSON_RESOURCES:
                        validate_json_entity_resource(res, res.name)

            # Validate core tabular resources that require package context
            validate_core_tabular_bundle()

            # Load some objects for cross-resource checks if available
            if participants_res and resource_data_file_exists(participants_res, base_path):
                participants_table = participants_res.to_petl()
                errors += validate_participant_ages(participants_table, schema_version)

            if characteristics_res and resource_data_file_exists(characteristics_res, base_path):
                # Only meaningful if tabular and exists; if missing, stays None
                characteristics_table = characteristics_res.to_petl()

            # Load validated core JSON data again via helper (so we get the returned data objects)
            study_data = validate_json_entity_resource(study_res, "study")
            datasets_data = validate_json_entity_resource(datasets_res, "datasets")
            devices_data = validate_json_entity_resource(devices_res, "devices")
            datasheets_data = validate_json_entity_resource(datasheets_res, "device_datasheets")

        except Exception as e:
            errors.append({"message": f"[validator] Failed during validation pipeline: {e}", "path": ["<root>"]})

        # ----------------------------
        # Phase 2: Cross-resource validations (only if inputs exist)
        # ----------------------------
        if devices_data is not None and schema_version in {"3.2.0", "4.0.0"}:
            warnings += warn_uncalibrated_devices(devices_data)

        if datasets_data is not None and participants_table is not None:
            errors += validate_dataset_participant_ids(datasets_data, participants_table)
            warnings += warn_unreferenced_participant_ids(datasets_data, participants_table)

        if datasets_data is not None and devices_data is not None:
            errors += validate_dataset_device_ids(datasets_data, devices_data)

        if datasets_data is not None and study_data is not None:
            errors += validate_dataset_study_ids(datasets_data, study_data)
        
        if study_data is not None and schema_version in {"3.1.0", "3.2.0", "4.0.0"}:
            errors += validate_summary_statistics_groups(study_data)

        # Study to datasets cross-reference
        if study_data is not None and datasets_data is not None:
            dataset_ids = {
                extract_nested_value_with_trace(d, ["dataset_internal_id"])[0]
                for d in (datasets_data if isinstance(datasets_data, list) else [datasets_data])
                if isinstance(d, dict) and extract_nested_value_with_trace(d, ["dataset_internal_id"])[0]
            }
            errors += validate_study_datasets_link(study_data, dataset_ids)
            errors += validate_study_group_datasets_link(study_data, dataset_ids)

        # Optional participant_characteristics cross-ref check
        if characteristics_table is not None and participants_table is not None:
            errors += validate_characteristics_links(characteristics_table, participants_table)

        # Datasheet cross-checks (only if we successfully loaded datasheets + devices)
        if devices_data is not None and datasheets_data is not None:
            datasheet_ids = index_datasheet_ids(datasheets_data)
            errors += validate_device_datasheet_ids(devices_data, datasheet_ids)
            errors += validate_sensor_datasheet_ids(devices_data, datasheet_ids)

        if datasets_data is not None:
            errors += validate_dataset_timezones(datasets_data, schema_version)
            errors += validate_dataset_variable_terms(datasets_data)
            errors += validate_primary_variables_subset(datasets_data, warnings)
            errors += validate_recording_metadata(datasets_data, schema_version)

        coverage["metadata"] = "fail" if errors else "pass"
        metadata_outcome = coverage["metadata"]
        if datasets_data is not None and not errors:
            validation_scope, coverage, presence_errors = recording_submission(
                datasets_data, package, base_path, allow_metadata_only=schema_version in {"3.1.0", "3.2.0", "4.0.0"},
            )
            coverage["metadata"] = metadata_outcome
            errors += presence_errors

        # ----------------------------
        # Phase 3: File-content validation (run only after metadata passes)
        # ----------------------------
        if not errors and datasets_data is not None and validation_scope == "metadata_and_data":
            errors += validate_dataset_file_content(
                dataset_rows=datasets_data,
                package=package,
                base_path=base_path,
                warnings=warnings,
                outcomes=coverage["files"],
            )
            coverage["recordings"] = "fail" if errors else "pass"
        else:
            for item in coverage["files"]:
                item["outcome"] = "missing" if not item["present"] else "not_assessed"

    if package is None and not errors:
        errors.append({"message": "[datapackage] Package not loaded", "path": ["<root>"]})

    # ----------------------------
    # Report
    # ----------------------------
    # Attach warnings/errors to report
    report["warnings"] = warnings
    report["errors"] = errors

    # Add counts 
    report["error_count"] = len(errors)
    report["warning_count"] = len(warnings)
    report["warning_groups"] = summarize_warnings(warnings)
    for warning in warnings:
        if isinstance(warning, dict):
            warning["type"] = warning_type(warning)
    if coverage["metadata"] == "not_assessed" and errors:
        coverage["metadata"] = "fail"
    report["validation_scope"] = validation_scope
    report["coverage"] = coverage
    report["validation_limits"] = VALIDATION_LIMITS

    # Try to populate commit SHA locally if missing
    if not report["commit_sha"]:
        try:
            import subprocess
            report["commit_sha"] = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip()
        except Exception:
            pass

    manifest = build_file_manifest(
        datapackage_path=datapackage_path,
        package=package,
        raw_dp_descriptor=raw_dp_descriptor,
        datasets_data=datasets_data if "datasets_data" in locals() else None,
    )
    if not manifest.get("commit_sha"):
        manifest["commit_sha"] = report.get("commit_sha")

    manifest_files = manifest.get("files", [])
    report["file_manifest"] = {
        "path": os.getenv("VALIDATION_MANIFEST") or os.path.join("validation_out", "validated-files-manifest.json"),
        "file_count": len(manifest_files),
        "missing_count": len([f for f in manifest_files if not f.get("exists")]),
        "hashed_count": len([f for f in manifest_files if f.get("sha256")]),
    }

    # Decide status
    if errors:
        report["status"] = "fail"
        exit_code = 1
    else:
        report["status"] = "pass"
        exit_code = 0

    # Write JSON report
    out_path = os.getenv("VALIDATION_JSON") or os.path.join("validation_out", "validation.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    manifest_path = os.getenv("VALIDATION_MANIFEST") or os.path.join(
        os.path.dirname(out_path), "validated-files-manifest.json"
    )
    os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    write_validation_html(report, manifest, Path(out_path).with_suffix(".html"))

    # Console output
    if warnings:
        print("Warnings:")
        for w in warnings:
            if isinstance(w, dict):
                print(f" - {w['message']} (at path: {w.get('path', ['<root>'])})")
            else:
                print(f" - {w}")

    if errors:
        print("Validation errors:")
        for e in errors:
            print(f" - {e['message']} (failed at path: {e['path']})")
    else:
        print(f"Validation passed — {validation_scope}. Recording checks: {coverage['recordings']}.")

    return exit_code


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Validate GLC Data Package cross-references and nested schemas.")
    parser.add_argument("datapackage", help="Path to datapackage.json")
    args = parser.parse_args()
    sys.exit(validate_crossrefs(args.datapackage))


if __name__ == "__main__":
    main()
