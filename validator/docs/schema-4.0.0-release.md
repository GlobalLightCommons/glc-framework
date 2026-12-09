# GLC schema 4.0.0 / validator 0.8.0

Schema 4.0.0 is the default for new and imported builder projects and the
current viewer/schema reference. Validator 0.8.0 is published and verified on
AMD64 and ARM64. Historical schema bundles and 3.2.0 age-range support remain
available without changing their published definitions.

## Metadata contract

Temporal columns use `dataset_file_variables_type` = `datetime`, `date`, or
`time`. All require `dataset_file_variables_format`. Use the existing notation
(`YYYY-MM-DD`, `HH:mm:ss`, `YYYY-MM-DD HH:mm:ss`); `%z` represents a numeric UTC
offset, e.g. format `YYYY-MM-DDTHH:mm:ss%z` for `2026-12-01T22:30:00+01:00`.
Calendar dates must supply year/month/day (or year/day-of-year); clock formats
must supply hours/minutes. `%Z` timezone abbreviations are rejected. Readers
perform any conversion to language-specific classes such as R POSIXct.

`dataset_file_variables_timezone` is a single IANA zone for the whole column.
It is required for datetimes and paired times even with offsets, prohibited on
dates, and optional on standalone times. UTC is accepted; no data conversion is
performed. Numeric offsets must agree with the named zone at the represented
instant. A standalone time lacks a date, so date-dependent offset agreement
cannot be checked. General ambiguous/nonexistent-local-time checks are not added.

Every time requires boolean `dataset_file_variables_time_standalone`. When
false, `dataset_file_variables_date_column` must name a `date` variable in the
same file group; when true the reference is prohibited. Pair values in the same
row. Missing values retain the existing warning policy, with no fabricated date
or automatic day increment. Several time variables may share one date column.
Temporal fields do not apply to numeric/string/boolean/factor variables, and
units/factor levels do not apply to temporal variables.

The main `dataset_file_datetime` retains `dataset_file_datetime_source`:

* `column`: `dataset_file_datetime_date` names a date or datetime variable. The
  optional `dataset_file_datetime_time` must name a paired time whose date
  reference agrees with the main date. Formats and zones come from variables.
* `collection`: `dataset_file_datetime_date` holds the fixed value;
  `dataset_file_datetime_dateformat` is its format;
  `dataset_file_datetime_type` is `date` or `datetime`. A datetime requires
  `dataset_file_datetime_timezone`; a date prohibits it. Time-column references
  are prohibited. Other temporal columns may coexist with a collection anchor.

Remove `dataset_timezone` and `dataset_file_timezone`. Column-based anchors no
longer carry formats. No row-specific timezone sources are supported.

The complete executable example package is
`validator/tests/fixtures/schema-4.0.0/pass`: it contains Berlin bedtime,
New York wake time with an offset, separate date references, a standalone usual
bedtime, UTC completion time and a main timestamp. This is the contract/example
for LightLogR; external reader implementation is not part of this repository.

## Builder and migration

Top-level file-group defaults populate empty temporal variable fields. Explicit
application to checked variables replaces their applicable fields with non-empty
defaults. Edits to defaults alone do not overwrite individual values. Defaults
are persisted in project backups/templates, never exported as dataset metadata.

Selecting 4.0.0 migrates legacy main timestamp declarations using the file-group
timezone, not the dataset timezone. Supported formats determine date/datetime;
missing or ambiguous information requires correction. Additional strings are
not reclassified automatically. Original imported metadata and pre-migration
state are retained in builder backups. Original package files are not changed.

Age bands (`26-30`, `65-inf`) remain supported in schema 3.2.0 with validator
0.7.1 and are also supported in 4.0.0. Preserve published older bundles and their
validation behavior. Do not replace age bands with midpoint estimates. The
4.0.0 validator retains existing metadata-only, calibration, participant
association and recording checks.

## Publication evidence

- Published validator source: `4e78a4d45225b44f1c02191f03f0e635e5e511ff`.
- [Image publication](https://github.com/GlobalLightCommons/glc-framework/actions/runs/48338935094).
- [Published-image verification on both architectures](https://github.com/GlobalLightCommons/glc-framework/actions/runs/48356133373).
- Immutable image: `ghcr.io/globallightcommons/glc-validator@sha256:849ef3b0c805daa54d4ac87e81906bbb4198d81d021f38387bf732fd94fec74e`.
- Dataset workflow: `GlobalLightCommons/glc-framework/.github/workflows/validate.yml@validator-v0.8.0`.
- Machine-readable identity: [validator-0.8.0-release.json](validator-0.8.0-release.json).

Verification covers all 175 validator tests and complete 3.0.2, 3.1.0, 3.2.0 and
4.0.0 packages using the published container entrypoint. The tests include
metadata-only checks, offset disagreements, malformed temporal metadata and
calendar bounds. Desktop/mobile builder exports also pass full content validation.

The builder, current viewer reference, registry lifecycle and workflow template
switch together after published-image verification. Historical bundles and the
previous validator tags remain available. Existing datasets are not silently
rewritten; migrate and revalidate each package separately. The Manchester 4.0.0
copy passes the published image with zero errors and six existing missing-value
warnings. Its original data and uppercase MCTQ.csv/PSQI.csv filenames are preserved.

The unrelated local tutorial rewrite and design/hosting edits are not included
in this release; only the tutorial's current-schema instructions are updated.
