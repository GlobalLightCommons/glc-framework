"""Validate actual schema 4 browser ZIP exports with their source recording bytes."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'validator'))
import glc_validator


def main():
    output = Path(sys.argv[1]).resolve()
    for viewport in ('desktop','mobile'):
        package = output / f'{viewport}-package'
        with zipfile.ZipFile(output/f'{viewport}-package.zip') as archive:
            archive.extractall(package)
        datasets = json.loads((package/'data/datasets.json').read_text())
        assert len(datasets) == 1
        assert datasets[0]['schema_version'] == '4.0.0'
        assert 'dataset_timezone' not in datasets[0]
        for group in datasets[0]['dataset_file']:
            assert 'dataset_file_timezone' not in group
            for name in group['dataset_file_names']:
                target = package/name;target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes((ROOT/'validator/tests/fixtures/schema-4.0.0/pass'/name).read_bytes())
        os.environ['VALIDATION_JSON'] = str(output/f'{viewport}-validation.json')
        os.environ['VALIDATION_MANIFEST'] = str(output/f'{viewport}-manifest.json')
        with contextlib.redirect_stdout(io.StringIO()):
            code = glc_validator.validate_crossrefs(str(package/'datapackage.json'))
        report = json.loads((output/f'{viewport}-validation.json').read_text())
        assert code == 0, report['errors']
        assert report['coverage']['recordings'] == 'pass', report
        print(f'{viewport}: actual builder ZIP passed schema 4.0.0 and complete recording checks')

if __name__ == '__main__':main()
