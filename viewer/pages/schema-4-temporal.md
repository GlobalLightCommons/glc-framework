---
layout: default
title: Schema 4.0.0 preview — temporal variables
permalink: /schema-4-temporal/
---

# Schema 4.0.0 development preview

This version adds temporal variable metadata and retains participant age-band support. It
requires validator 0.8.0. The current published reference remains 3.2.0 until the
new validator is published and verified.

[Download the 4.0.0 schema bundle]({{ '/assets/downloads/glc-schemas-4.0.0.zip' | relative_url }})

| Variable | Type | Format | Timezone | Date reference |
| --- | --- | --- | --- | --- |
| bed_date | date | YYYY-MM-DD | — | — |
| bedtime | time (paired) | HH:mm | Europe/Berlin | bed_date |
| wake_date | date | YYYY-MM-DD | — | — |
| wake_time | time (paired) | HH:mm%z | America/New_York | wake_date |
| usual_bedtime | time (standalone) | HH:mm | optional | — |
| completed_at | datetime | YYYY-MM-DDTHH:mm:ss%z | UTC | — |

Use `dataset_file_variables_format` and `dataset_file_variables_timezone` on
variables. Times explicitly declare `dataset_file_variables_time_standalone`;
false requires `dataset_file_variables_date_column`. References pair values in
the same row. One timezone applies throughout a column. Embedded offsets do not
remove the timezone requirement and must agree with the named timezone.

The main timestamp continues to reference one datetime/date column or date/time
pair. Its formats and timezone now come from the variables. Alternatively, a
fixed collection value remains inside `dataset_file_datetime` with its format,
new `dataset_file_datetime_type`, and, for datetimes, required
`dataset_file_datetime_timezone`. Date-only collection values omit timezone.
Other temporal columns may coexist with that fixed anchor.

Dataset/file timezone fields are removed. Builder defaults are conveniences for
populating variable fields, not duplicate exported metadata. Age bands such as
`26-30` and `65-inf` retain their meaning without midpoint conversion.

[Full contract and migration/release notes](https://github.com/GlobalLightCommons/glc-framework/blob/main/validator/docs/schema-4.0.0-release.md)
