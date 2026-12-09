import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('manchester_migration', ROOT / 'scripts/migrate_manchester_4.py')
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class MigrationDestinationTests(unittest.TestCase):
    def test_source_and_nested_destinations_are_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / 'source'
            source.mkdir()
            for destination in (source, source / 'migrated'):
                with self.assertRaisesRegex(ValueError, 'outside the source'):
                    migration.migrate(source, destination)
            self.assertEqual(list(source.iterdir()), [])

    def test_alias_to_source_is_also_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / 'source'
            source.mkdir()
            alias = Path(temporary) / 'alias'
            alias.symlink_to(source, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'outside the source'):
                migration.migrate(source, alias / 'migrated')
            self.assertEqual(list(source.iterdir()), [])
