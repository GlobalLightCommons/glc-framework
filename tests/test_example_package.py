"""Keep the example download synchronized with the current published package."""
import json
from pathlib import Path
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]


class ExamplePackageTests(unittest.TestCase):
    def test_download_matches_current_example(self):
        example = ROOT / 'viewer/example'
        package = json.loads((example / 'datapackage.json').read_text())
        current_schema = json.loads((ROOT / 'validator/schemas/4.0.0/glc-dp-profile.json').read_text())
        self.assertEqual(package['schema_version'], current_schema['version'])
        version = package['schema_version']
        expected = {
            'example/' + path.relative_to(example).as_posix(): path.read_bytes()
            for path in example.rglob('*')
            if path.is_file() and (
                'schemas' not in path.relative_to(example).parts
                or version in path.relative_to(example).parts
            )
        }
        with zipfile.ZipFile(ROOT / 'viewer/assets/downloads/glc-example-package.zip') as archive:
            self.assertEqual(set(archive.namelist()), set(expected))
            for name, content in expected.items():
                self.assertEqual(archive.read(name), content, name)
