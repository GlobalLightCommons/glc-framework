#!/usr/bin/env python3
"""Check staged 4.0.0 copies without changing the published schema reference."""
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
canonical = ROOT / 'validator/schemas/4.0.0'
with zipfile.ZipFile(ROOT / 'viewer/assets/downloads/glc-schemas-4.0.0.zip') as archive:
    for source in canonical.glob('*.json'):
        expected = json.loads(source.read_text())
        assert expected['version'] == '4.0.0', source
        for folder in ['builder/schemas/4.0.0','viewer/example/schemas/4.0.0','validator/tests/fixtures/schema-4.0.0/pass/schemas/4.0.0']:
            target = ROOT / folder / source.name
            assert json.loads(target.read_text()) == expected, target
        assert json.loads(archive.read('example/schemas/4.0.0/' + source.name)) == expected, source
print('Checked canonical, builder, viewer, fixture and downloadable 4.0.0 schema copies')
