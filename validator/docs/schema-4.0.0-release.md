# GLC schema 4.0.0 / validator 0.8.0 — staged release

Status: implemented in source; not published. The builder defaults to released
3.2.0 and offers 4.0.0 explicitly as a development preview. Published validator
pins and the active viewer schema reference remain unchanged until publication.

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

## Release sequence

1. Review/integrate source changes and run CI (including browser ZIP validation).
   Keep pre-existing tutorial/hosting changes distinct in release review.
2. Publish validator **0.8.0** from the reviewed source using `publish-image.yml`.
   Record its source revision and immutable digest from `validator-release.json`.
3. Run the 4.0.0 fixture and old-version regression packages using that exact
   published image, including a metadata-only package and offset-mismatch case.
4. Substitute the verified immutable image into
   `templates/github-actions/4.0.0/reusable-validate.yml.in` and install the
   reusable workflow. Tag the verified image-pin commit `validator-v0.8.0`, then
   activate `validate-glc-dataset.yml.in` as the dataset workflow template.
   Replace deployment pins only after verification. Never invent
   a digest or use the old 0.7.0 pin for 4.0.0 data.
5. Switch builder default/reset/import-upgrade targets and the current-schema
   pill to 4.0.0, update current viewer `_data` to the canonical 4.0.0 bundle,
   update the current download/reference and general tutorial default together.
   Retain historical bundles/downloads. Extend active-copy checks accordingly.
6. Migrate/revalidate dependent dataset packages separately; preserve originals.

No existing remote package or deployed service is modified by this source work.
