#!/usr/bin/env python3
"""Check current schema 4.0.0 copies, including the deployed viewer reference."""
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
        name = source.name.replace('.schema.json', '').replace('.json', '')
        viewer_name = 'participant' if name == 'participants' else name
        viewer_file = 'glc-dp-profile.json' if name == 'glc-dp-profile' else viewer_name + '_schema.json'
        assert json.loads((ROOT / 'viewer/_data' / viewer_file).read_text()) == expected, viewer_file
        assert json.loads(archive.read('example/schemas/4.0.0/' + source.name)) == expected, source
print('Checked canonical, builder, viewer, fixture and downloadable 4.0.0 schema copies')
