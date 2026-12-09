"""Migrate the reviewed Manchester package without rewriting observations.

Usage: python scripts/migrate_manchester_4.py SOURCE NEW_DESTINATION
The destination must not exist. Source files are never modified.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
V = 'dataset_file_variables_'
D = 'dataset_file_datetime_'
RENAMES = {'data/mctq.csv': 'data/MCTQ.csv', 'data/psqi.csv': 'data/PSQI.csv'}


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def exact_path(root, relative):
    current = root
    for part in Path(relative).parts:
        if part in ('..', '/') or part not in {p.name for p in current.iterdir()}:
            raise ValueError(f'Missing path or incorrect case: {relative}')
        current /= part
    if not current.is_file():
        raise ValueError(f'Not a file: {relative}')


def migrate(source, destination):
    source, destination = source.resolve(), destination.resolve()
    if destination == source or destination.is_relative_to(source):
        raise ValueError("Destination must be outside the source directory")
    package = read(source / 'datapackage.json')
    assert package['name'] == 'didikoglu-et-al-manchester-uk-wearable-light-dataset'
    assert package['schema_version'] == '3.2.0'
    if destination.exists():
        raise ValueError('Destination already exists; choose a new directory')
    shutil.copytree(source, destination)
    for old, new in RENAMES.items():
        temporary = destination / (old + '.case-rename')
        (destination / old).rename(temporary)
        temporary.rename(destination / new)
    legacy = destination / 'provenance/pre-4.0.0'
    legacy.mkdir()
    for relative in ['datapackage.json', 'README.md', 'schemas', 'validation_out',
                     'provenance/variable-dictionary.json', 'provenance/variable-dictionaries']:
        src = source / relative
        target = legacy / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, target)
        else:
            shutil.copy2(src, target)
    # Historical reports and schemas remain only in the labelled archive.
    shutil.rmtree(destination / 'validation_out')
    shutil.rmtree(destination / 'schemas')
    shutil.copytree(ROOT / 'validator/schemas/4.0.0', destination / 'schemas/4.0.0')
    package['schema_version'] = '4.0.0'
    package['profile'] = 'schemas/4.0.0/glc-dp-profile.json'
    for resource in package['resources']:
        resource['path'] = RENAMES.get(resource['path'], resource['path'])
        for key in ('schema', 'jsonSchema'):
            if isinstance(resource.get(key), str):
                resource[key] = resource[key].replace('schemas/3.2.0/', 'schemas/4.0.0/')
    write(destination / 'datapackage.json', package)
    for file in sorted((destination / 'data').glob('*.json')):
        shutil.copy2(file, legacy / file.name)
        data = read(file)
        for record in data if isinstance(data, list) else [data]:
            assert record['schema_version'] == '3.2.0'
            record['schema_version'] = '4.0.0'
        write(file, data)

    datasets = read(destination / 'data/datasets.json')
    counts = Counter()
    definitions = {}
    for dataset in datasets:
        dataset.pop('dataset_timezone')
        for group in dataset['dataset_file']:
            zone = group.pop('dataset_file_timezone')
            assert zone == 'Europe/London'
            anchor = group['dataset_file_datetime']
            assert anchor[D+'source'] == 'column'
            date_name = anchor[D+'date']
            date_format = anchor.pop(D+'dateformat')
            time_name = anchor.get(D+'time')
            time_format = anchor.pop(D+'timeformat', None)
            names = {v[V+'name'] for v in group['dataset_file_variables']}
            if 'wake_datetime' in names:
                table = 'sleep'
                assert date_name == 'Date' and date_format == 'YYYY-MM-DD' and not time_name
            elif 'Datetime' in names:
                table = 'light'
                assert date_name == 'Datetime' and date_format == 'YYYY-MM-DD HH:mm:ss' and not time_name
            else:
                table = 'kss'
                assert date_name == 'Date' and time_name == 'Time'
                assert date_format == 'YYYY-MM-DD' and time_format == 'HH:mm:ss'
            counts[table] += len(group['dataset_file_names'])
            for variable in group['dataset_file_variables']:
                name = variable[V+'name']
                changes = None
                if name == date_name:
                    changes = {'type': 'datetime' if table == 'light' else 'date', 'format': date_format}
                elif name == time_name:
                    changes = {'type': 'time', 'format': time_format, 'time_standalone': False, 'date_column': date_name}
                elif table == 'sleep' and name in ('wake_datetime', 'bedtime_datetime'):
                    # These explicitly documented event datetimes already include dates.
                    changes = {'type': 'datetime', 'format': 'YYYY-MM-DD HH:mm:ss'}
                if changes:
                    assert variable[V+'type'] == 'string'
                    if changes['type'] != 'date':
                        changes['timezone'] = zone
                    for key in ('units', 'factor_levels'):
                        assert V+key not in variable
                    variable.update({V+k: v for k, v in changes.items()})
                    definitions[table, name] = changes
    write(destination / 'data/datasets.json', datasets)

    # Keep the human-readable dictionaries consistent with the new contract.
    dictionary_path = destination / 'provenance/variable-dictionary.json'
    dictionary = read(dictionary_path)
    for table, entry in dictionary['tables'].items():
        if 'files' in entry:
            entry['files'] = [RENAMES.get(path, path) for path in entry['files']]
        for column in entry['columns']:
            if (table, column['column']) in definitions:
                column.update(definitions[table, column['column']])
        single = destination / f'provenance/variable-dictionaries/{table}.json'
        if single.exists():
            old = read(single)
            if 'files' in old:
                old['files'] = [RENAMES.get(path, path) for path in old['files']]
            for column in old['columns']:
                if (table, column['column']) in definitions:
                    column.update(definitions[table, column['column']])
            write(single, old)
    write(dictionary_path, dictionary)

    paths = [package['profile']]
    for resource in package['resources']:
        paths.append(resource['path'])
        paths.extend(resource[k] for k in ('schema', 'jsonSchema') if isinstance(resource.get(k), str))
    for dataset in datasets:
        for group in dataset['dataset_file']:
            paths.extend(group['dataset_file_names'])
    for relative in paths:
        exact_path(destination, relative)
    unchanged = {}
    for file in sorted(source.rglob('*')):
        if file.is_file() and (file.suffix.lower() == '.csv' or file.is_relative_to(source / 'source-originals')):
            relative = file.relative_to(source).as_posix()
            value = digest(file)
            target_relative = RENAMES.get(relative, relative)
            assert value == digest(destination / target_relative), target_relative
            unchanged[target_relative] = value
    provenance = {
        'source_schema_label': '3.2.0; age ranges supported by released validator 0.7.1',
        'target_schema_version': '4.0.0',
        'release_status': 'Migrated to development schema 4.0.0; validation and publication pending',
        'participant_count': len(datasets), 'recording_counts': dict(counts),
        'timezone_basis': 'Existing file-level Europe/London metadata; no UTC conversion',
        'case_check': {'status': 'pass', 'checked_references': len(paths), 'renames_applied': RENAMES,
                       'note': 'Packaged MCTQ.csv and PSQI.csv use the uppercase upstream names as requested for return to the author; active references match exactly. Historical backups remain unchanged.'},
        'temporal_columns': {f'{table}.{name}': value for (table, name), value in definitions.items()},
        'unchanged_files_sha256': unchanged,
        'validator_source_sha256': {f'validator/{name}': digest(ROOT/'validator'/name) for name in ['VERSION', 'glc_validator.py', 'temporal.py', 'requirements.txt']},
        'schema_sha256': {f.name: digest(f) for f in (destination/'schemas/4.0.0').glob('*.json')},
    }
    write(destination/'provenance/migration-4.0.0.json', provenance)
    readme = (source/'README.md').read_text().split('## Run GLC validation')[0]
    readme = readme.replace(
        '- `validation_out/validation.json` records the validation run using the local GLC validator with age-range support.',
        '- `provenance/pre-4.0.0/` preserves the old metadata, schemas and validation report.\n'
        '- `provenance/migration-4.0.0.json` documents this migration and unchanged observation-file hashes.')
    readme += '''## Schema 4.0.0 migration

This package targets development schema 4.0.0. Age bands remain supported as
in schema 3.2.0 with released validator 0.7.1; the temporal metadata requires
4.0.0. The previous package metadata and report are archived separately.

Temporal columns now declare their types, formats and applicable Europe/London
timezone individually. KSS Time explicitly references Date. Sleep bedtime and
wake columns already contain full datetimes. Main anchors are preserved; no
observations, age values or timestamps are rewritten or converted to UTC.
See migration-4.0.0.json for the complete column mapping and case audit.

The package paths data/MCTQ.csv and data/PSQI.csv exactly match the uppercase
files, preserving upstream naming as requested for return to the author.
Historical copies retain their original paths.

## Validation required before release

Run the development validator 0.8.0 from the framework repository against this
package's datapackage.json. This migration script does not itself run validation.
Do not use the older 0.7.1 workflow. Before publishing, rerun with the released,
verified 0.8.0 validator and its immutable image pin.
'''
    (destination/'README.md').write_text(readme)
    shutil.copy2(__file__, destination/'provenance/migrate_manchester_4.py')
    print(json.dumps({k: v for k, v in provenance.items() if not k.endswith('sha256')}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    migrate(args.source.resolve(), args.destination.resolve())
