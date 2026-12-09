"""Schema 4 temporal metadata and content checks (no implicit localization)."""
from datetime import datetime
from functools import lru_cache
from calendar import isleap
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re

V = 'dataset_file_variables_'
D = 'dataset_file_datetime_'
TYPES = {'date', 'datetime', 'time'}


def strptime_format(fmt):
    if not isinstance(fmt, str) or not fmt.strip():
        raise ValueError('A non-empty temporal format is required')
    for token, directive in [('YYYY', '%Y'), ('MM', '%m'), ('DD', '%d'), ('HH', '%H'), ('hh', '%H'), ('mm', '%M'), ('ss', '%S')]:
        fmt = fmt.replace(token, directive)
    return fmt


def checked_format(fmt, kind):
    # Validate/normalize before caching so malformed non-string inputs still
    # produce the intended validation error. Formats repeat across millions
    # of rows; rebuilding TimeRE (including locale data) per value is costly.
    return _checked_format(strptime_format(fmt), kind)


@lru_cache(maxsize=256)
def _checked_format(fmt, kind):
    directives = set(re.findall(r'%(?:[-_0^#]*)([A-Za-z%])', fmt))
    date = bool(directives & set('YymdjbBaAwUWGVuxc'))
    clock = bool(directives & set('HIMSpfXc'))
    complete_date = bool(directives & set('Yy')) and ('j' in directives or ('m' in directives or bool(directives & set('bB'))) and 'd' in directives)
    complete_time = bool(directives & set('HI')) and 'M' in directives
    if kind in {'date', 'datetime'} and not complete_date:
        raise ValueError('Date formats must supply a year, month and day (or year and day of year)')
    if kind in {'time', 'datetime'} and not complete_time:
        raise ValueError('Time formats must supply hours and minutes')
    if kind == 'date' and (clock or directives & set('zZ')):
        raise ValueError('A date-only format must not contain time or timezone components')
    if kind == 'time' and date:
        raise ValueError('A time-only format must not contain date components')
    if 'Z' in directives:
        raise ValueError('Use %z for numeric offsets; timezone abbreviations (%Z) are ambiguous')
    # Detect unsupported directives even when no data bytes are available.
    try:
        _format_pattern(fmt)
    except (KeyError, IndexError, re.error) as exc:
        raise ValueError(f'Unsupported temporal format: {fmt}') from exc
    return fmt


@lru_cache(maxsize=256)
def _format_pattern(fmt):
    import _strptime
    return _strptime.TimeRE().compile(fmt)


def check_zone(zone):
    if not isinstance(zone, str) or not zone:
        raise ValueError('A non-empty IANA timezone is required')
    try:
        return ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f'Invalid IANA timezone: {zone}') from exc


def parse_value(value, fmt, kind):
    raw = str(value).strip()
    fmt = checked_format(fmt, kind)
    parsed = datetime.strptime(raw, fmt)
    if '%j' in fmt:
        components = _format_pattern(fmt).fullmatch(raw).groupdict()
        if components.get('j'):
            if components.get('Y'):
                year = int(components['Y'])
            else:
                year = int(components['y'])
                year += 1900 if year >= 69 else 2000
            if int(components['j']) > (366 if isleap(year) else 365):
                raise ValueError('Day of year is out of range for the declared year')
    return parsed


def check_offset(value, zone):
    tz = check_zone(zone)
    if value.utcoffset() is not None and value.astimezone(tz).utcoffset() != value.utcoffset():
        raise ValueError(f'Embedded UTC offset does not agree with timezone {zone} at this instant')


def collection_value(meta):
    kind = meta.get(D+'type')
    if kind not in ('date', 'datetime'):
        raise ValueError('Collection type must be date or datetime')
    value = parse_value(meta.get(D+'date', ''), meta.get(D+'dateformat'), kind)
    if kind == 'datetime':
        check_offset(value, meta.get(D+'timezone'))
    return value


def validate_metadata(datasets):
    errors = []
    for ds in datasets if isinstance(datasets, list) else [datasets]:
        if not isinstance(ds, dict):
            continue
        groups = ds.get('dataset_file', [])
        if not isinstance(groups, list):
            continue  # The JSON schema reports the malformed collection.
        for gi, group in enumerate(groups):
            if not isinstance(group, dict):
                continue
            prefix = ['dataset_file', gi]
            label = f"[dataset {ds.get('dataset_internal_id', '?')} file {gi+1}]"
            def error(message, path):
                errors.append({'message': f'{label} {message}', 'path': prefix + path})
            variables = group.get('dataset_file_variables', [])
            by_name = {}
            for i, v in enumerate(variables if isinstance(variables, list) else []):
                if not isinstance(v, dict):
                    continue
                name = v.get(V+'name')
                if not isinstance(name, str):
                    continue  # The schema reports invalid names.
                if name in by_name:
                    error(f'Duplicate variable name: {name}', ['dataset_file_variables', i, V+'name'])
                by_name[name] = v
            for i, v in enumerate(variables if isinstance(variables, list) else []):
                if not isinstance(v, dict):
                    continue
                kind = v.get(V+'type')
                if not isinstance(kind, str) or kind not in TYPES:
                    continue
                try:
                    checked_format(v.get(V+'format'), kind)
                    if kind == 'datetime' or kind == 'time' and v.get(V+'time_standalone') is False or V+'timezone' in v:
                        check_zone(v.get(V+'timezone'))
                    if kind == 'time' and v.get(V+'time_standalone') is False:
                        ref = v.get(V+'date_column')
                        if not isinstance(ref, str) or by_name.get(ref, {}).get(V+'type') != 'date':
                            raise ValueError('Paired time must reference a date variable in this file group')
                except (ValueError, TypeError) as exc:
                    error(f"Variable {v.get(V+'name')}: {exc}", ['dataset_file_variables', i])
            meta = group.get('dataset_file_datetime', {})
            if not isinstance(meta, dict):
                continue
            try:
                if meta.get(D+'source') == 'collection':
                    collection_value(meta)
                elif meta.get(D+'source') == 'column':
                    date_name = meta.get(D+'date')
                    anchor = by_name.get(date_name, {}) if isinstance(date_name, str) else {}
                    if anchor.get(V+'type') not in ('date', 'datetime'):
                        raise ValueError('Main date/datetime reference must identify a date or datetime variable')
                    if D+'time' in meta:
                        time_name = meta[D+'time']
                        time = by_name.get(time_name, {}) if isinstance(time_name, str) else {}
                        if anchor.get(V+'type') != 'date' or time.get(V+'type') != 'time' or time.get(V+'time_standalone') is not False or time.get(V+'date_column') != date_name:
                            raise ValueError('Main time reference must be a paired time referencing the main date variable')
            except (ValueError, TypeError) as exc:
                error(str(exc), ['dataset_file_datetime'])
    return errors


def validate_values(rows, variables, headers, label, prefix, warnings):
    errors = []
    by_name = {v.get(V+'name'): v for v in variables if isinstance(v, dict)}
    for i, v in enumerate(variables):
        if not isinstance(v, dict) or v.get(V+'type') not in TYPES:
            continue
        name, kind = v.get(V+'name'), v[V+'type']
        path = prefix + [i]
        if name not in headers:
            # The caller reports missing declared physical columns.
            continue
        empty, invalid = 0, []
        invalid_count = 0
        for ri, row in enumerate(rows, start=2):
            raw = row.get(name)
            if raw is None or str(raw).strip() == '':
                empty += 1
                continue
            try:
                value = parse_value(raw, v.get(V+'format'), kind)
                if kind == 'datetime':
                    check_offset(value, v.get(V+'timezone'))
                elif kind == 'time' and v.get(V+'time_standalone') is False:
                    ref = v.get(V+'date_column')
                    date_raw = row.get(ref)
                    if date_raw is None or str(date_raw).strip() == '':
                        continue  # The date column emits the missing-value warning.
                    date_var = by_name.get(ref, {})
                    date = parse_value(date_raw, date_var.get(V+'format'), 'date')
                    combined = datetime.combine(date.date(), value.timetz())
                    check_offset(combined, v.get(V+'timezone'))
            except (ValueError, TypeError) as exc:
                invalid_count += 1
                if len(invalid) < 5:
                    invalid.append(f'row {ri}: {exc}')
        if empty:
            warnings.append({'message': f"{label} Column '{name}' contains {empty}/{len(rows)} empty values", 'path': path})
        if invalid_count:
            errors.append({'message': f"{label} Column '{name}' has {invalid_count}/{len(rows)} invalid temporal values. " + '; '.join(invalid), 'path': path})
    return errors
