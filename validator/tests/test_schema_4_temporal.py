import contextlib
import copy
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from jsonschema import Draft7Validator
import glc_validator as glc
import temporal as t

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixtures/schema-4.0.0/pass'
SCHEMA = ROOT / 'schemas/4.0.0/dataset.schema.json'
V, D = t.V, t.D

class TemporalTests(unittest.TestCase):
    def setUp(self):
        self.dataset = json.loads((FIXTURE/'data/datasets.json').read_text())[0]
        self.group = self.dataset['dataset_file'][0]
        self.vars = self.group['dataset_file_variables']
        self.vschema = json.loads(SCHEMA.read_text())['properties']['dataset_file']['items']['properties']['dataset_file_variables']['items']

    def metadata_errors(self):
        return glc.validate_against_json_schema([self.dataset], str(SCHEMA), 'datasets') + t.validate_metadata([self.dataset])

    def test_valid_metadata(self):
        self.assertEqual(self.metadata_errors(), [])

    def test_format_checks_reuse_compilation_without_relaxing_type_checks(self):
        import _strptime
        t._checked_format.cache_clear()
        t._format_pattern.cache_clear()
        with patch.object(_strptime, 'TimeRE', wraps=_strptime.TimeRE) as compiler:
            for _ in range(10):
                t.checked_format('YYYY-MM-DD HH:mm:ss', 'datetime')
            self.assertEqual(compiler.call_count, 1)
            with self.assertRaises(ValueError):
                t.checked_format('YYYY-MM-DD HH:mm:ss', 'date')
            with self.assertRaises(ValueError):
                t.checked_format([], 'datetime')

    def test_required_and_forbidden_variable_fields(self):
        cases = [(0,'timezone'),(0,'format'),(3,'time_standalone'),(3,'date_column'),(3,'timezone')]
        for index, key in cases:
            with self.subTest(index=index,key=key):
                v=copy.deepcopy(self.vars[index]);v.pop(V+key)
                self.assertTrue(list(Draft7Validator(self.vschema).iter_errors(v)))
        for index, key, value in [(0,'time_standalone',True),(0,'date_column','bed_date'),(2,'timezone','UTC'),(6,'date_column','bed_date'),(1,'format','HH:mm'),(1,'timezone','UTC'),(3,'units','h')]:
            v=copy.deepcopy(self.vars[index]);v[V+key]=value
            self.assertTrue(list(Draft7Validator(self.vschema).iter_errors(v)), (index,key))

    def test_date_references_and_anchor(self):
        self.vars[3][V+'date_column']='missing';self.assertTrue(self.metadata_errors())
        self.vars[3][V+'date_column']='illuminance';self.assertTrue(self.metadata_errors())
        self.vars[3][V+'date_column']='bed_date'
        self.group['dataset_file_datetime']={D+'source':'column',D+'date':'bed_date',D+'time':'bedtime'}
        self.assertEqual(self.metadata_errors(),[])
        self.group['dataset_file_datetime'][D+'date']='wake_date';self.assertTrue(self.metadata_errors())

    def test_duplicates_and_zone_names(self):
        self.vars.append(copy.deepcopy(self.vars[0]));self.assertTrue(t.validate_metadata([self.dataset]))
        self.vars.pop();self.vars[0][V+'timezone']='bad/zone';self.assertTrue(self.metadata_errors())

    def test_malformed_temporal_metadata_reports_errors(self):
        self.vars[0][V+'type'] = ['datetime']
        self.assertTrue(self.metadata_errors())
        self.vars[0][V+'type'] = 'datetime'
        self.vars[0][V+'name'] = ['timestamp']
        self.assertTrue(self.metadata_errors())

    def test_primitive_error_path_retains_original_variable_index(self):
        errors = glc.validate_declared_column_values(
            [{'timestamp':'2026-12-01 10:00:00','illuminance':'invalid'}], self.vars,
            ['timestamp','illuminance'], 'file.csv', 'test', ['variables'], [], skip_types=t.TYPES)
        self.assertEqual(errors[0]['path'], ['variables',1,V+'type'])

    def test_collection_alternatives(self):
        self.group['dataset_file_datetime']={D+'source':'collection',D+'date':'2026-12-01',D+'dateformat':'YYYY-MM-DD',D+'type':'date'}
        self.assertEqual(self.metadata_errors(),[])
        self.group['dataset_file_datetime'][D+'timezone']='UTC';self.assertTrue(self.metadata_errors())
        self.group['dataset_file_datetime'].update({D+'type':'datetime',D+'date':'2026-12-01T22:30:00+01:00',D+'dateformat':'YYYY-MM-DDTHH:mm:ss%z',D+'timezone':'Europe/Berlin'})
        self.assertEqual(self.metadata_errors(),[])
        self.group['dataset_file_datetime'][D+'time']='bedtime';self.assertTrue(self.metadata_errors())
        del self.group['dataset_file_datetime'][D+'time'];del self.group['dataset_file_datetime'][D+'timezone'];self.assertTrue(self.metadata_errors())

    def test_offsets_winter_summer_and_pair(self):
        for raw in ['2026-12-01T22:30:00+01:00','2026-07-01T22:30:00+02:00']:
            t.check_offset(t.parse_value(raw,'YYYY-MM-DDTHH:mm:ss%z','datetime'),'Europe/Berlin')
        for raw in ['2026-12-01T22:30:00+02:00','2026-07-01T22:30:00+01:00']:
            with self.assertRaises(ValueError):t.check_offset(t.parse_value(raw,'YYYY-MM-DDTHH:mm:ss%z','datetime'),'Europe/Berlin')
        headers=[v[V+'name'] for v in self.vars]
        row={h:'' for h in headers};row.update(wake_date='2026-12-02',wake_time='07:00-05:00')
        self.assertEqual(t.validate_values([row],self.vars,headers,'test',[],[]),[])
        row['wake_time']='07:00+01:00';self.assertTrue(t.validate_values([row],self.vars,headers,'test',[],[]))
        row['wake_date']='';warnings=[]
        self.assertEqual(t.validate_values([row],self.vars,headers,'test',[],warnings),[]);self.assertTrue(warnings)

    def test_invalid_calendar_and_incomplete_formats(self):
        for raw,fmt,kind in [('2026-02-30','YYYY-MM-DD','date'),('25:00','HH:mm','time'),('12-01','MM-DD','date'),('2026-12-01','YYYY-MM-DD','datetime'),('2026-12-01 10:00','YYYY-MM-DD HH:mm','date')]:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):t.parse_value(raw,fmt,kind)

    def package(self, change=None):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp);package=directory/'package';shutil.copytree(FIXTURE,package)
            if change:change(package)
            report=directory/'report.json'
            with patch.dict(os.environ, {'VALIDATION_JSON':str(report),'VALIDATION_MANIFEST':str(directory/'manifest.json')}),contextlib.redirect_stdout(io.StringIO()):
                code=glc.validate_crossrefs(str(package/'datapackage.json'))
            return code,json.loads(report.read_text())

    def test_incompatible_format_components(self):
        for fmt, kind in [('%b %H:%M', 'time'), ('%A %H:%M', 'time'),
                          ('%U %H:%M', 'time'), ('%G %H:%M', 'time'),
                          ('%Y-%m-%d %f', 'date'), ('%Y-%m-%d %X', 'date')]:
            with self.subTest(fmt=fmt, kind=kind), self.assertRaises(ValueError):
                t.checked_format(fmt, kind)

    def test_ordinal_dates_do_not_roll_into_the_next_year(self):
        for value in ('2025-366', '2026-366'):
            with self.assertRaises(ValueError):
                t.parse_value(value, '%Y-%j', 'date')
            meta = {D+'source':'collection', D+'type':'date', D+'date':value, D+'dateformat':'%Y-%j'}
            with self.assertRaises(ValueError):
                t.collection_value(meta)
        self.assertEqual(t.parse_value('2024-366', '%Y-%j', 'date').isoformat(), '2024-12-31T00:00:00')
        self.assertEqual(t.parse_value('2025-365', '%Y-%j', 'date').isoformat(), '2025-12-31T00:00:00')
        with self.assertRaises(ValueError):
            t.parse_value('25-366', '%y-%j', 'date')
        variables = [{V+'name':'day', V+'type':'date', V+'format':'%Y-%j'},
                     {V+'name':'clock', V+'type':'time', V+'format':'%H:%M',
                      V+'timezone':'UTC', V+'time_standalone':False, V+'date_column':'day'}]
        self.assertTrue(t.validate_values([{'day':'2025-366','clock':'10:00'}], variables, ['day','clock'], 'test', [], []))

    def test_malformed_file_groups_produce_schema_errors_without_crashing(self):
        for value in (1, 'files', {}, None):
            def change(p):
                file = p/'data/datasets.json'
                data = json.loads(file.read_text())
                data[0]['dataset_file'] = value
                file.write_text(json.dumps(data))
            with self.subTest(value=value):
                code, report = self.package(change)
                self.assertEqual(code, 1, report)
                self.assertTrue(report['errors'])

    def test_full_package(self):
        code,report=self.package();self.assertEqual(code,0,report['errors'])
        self.assertEqual(report['validation_scope'],'metadata_and_data')

    def test_metadata_only_and_calibration_retained(self):
        def change(p):
            data=json.loads((p/'data/datasets.json').read_text());data[0].pop('dataset_file');data[0].pop('dataset_variable_terms');(p/'data/datasets.json').write_text(json.dumps(data))
            devices=json.loads((p/'data/devices.json').read_text());devices[0]['device_calibration_date']='uncalibrated';(p/'data/devices.json').write_text(json.dumps(devices))
        code,report=self.package(change);self.assertEqual(code,0,report['errors']);self.assertEqual(report['validation_scope'],'metadata_only');self.assertTrue(any(w['type']=='uncalibrated_devices' for w in report['warnings']))

    def test_real_content_offset_failure(self):
        def change(p):
            f=p/'data/datasets/light.csv';f.write_text(f.read_text().replace('07:00-05:00','07:00+01:00'))
        code,report=self.package(change);self.assertNotEqual(code,0);self.assertTrue(any('offset' in e['message'] for e in report['errors']))

if __name__ == '__main__':unittest.main()
