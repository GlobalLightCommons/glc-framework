---
layout: tables
title: Schemas
permalink: /schemas/
toc: true
---

The GLC 4.0.0 schemas define the structure, constraints, and relationships of
metadata used to describe light-exposure and optical-measurement studies.
The schemas are maintained in the
[GLC framework repository](https://github.com/GlobalLightCommons/glc-framework).
Tabular resources use
[Frictionless Table Schema](https://specs.frictionlessdata.io/table-schema/);
structured resources use JSON Schema. The tables below show required fields
(`*`), permitted values, descriptions, and cross-resource references.

Resources marked with `*` are required.

`participant_age` accepts an integer age (`35`), an inclusive integer range
(`26-30`, including ages 26 and 30), or a one-sided inclusive range (`65-inf`,
meaning age 65 or older). Finite ages/endpoints must be integers from 0 to 120,
with the lower endpoint no greater than the upper endpoint. Use lowercase `inf`
only as the upper endpoint. Preserve age bands without estimating midpoints.
Use validator 0.8.0 or later for packages containing age ranges.
[Get the 0.8.0 validation workflow]({{ '/validate/#workflow' | relative_url }}).

<a class="glc-download-button" href="{{ '/assets/downloads/glc-schemas-4.0.0.zip' | relative_url }}" download>
  Download the GLC 4.0.0 schema bundle (.zip)
</a>

[How to prepare and validate a data package]({{ '/validate/#prepare' | relative_url }}).

Before filling in dataset metadata, read
[Step 5 of the tutorial](https://docs.globallightcommons.org/docs/tutorial/#decide-what-belongs-together)
to decide which recordings belong in each record and which files can share metadata.

<details markdown="1">
<summary>Package requirements and validation coverage</summary>

**GLC prioritises openly shared recordings.** Metadata-only packages are accepted
where ethical, consent-related or legal constraints prevent public sharing. These
entries support study discovery but do not provide openly reusable recordings.
They are labelled **Metadata only — recordings not provided**, and validation
covers metadata requirements only. Registry inclusion requires maintainer review.

The same five core metadata resources are required in either case: **study,
participants, datasets, devices, and device datasheets**. Participant
characteristics are optional.

- **Metadata and recordings:** list the files you are supplying under
  `dataset_file`, with complete file-group metadata. Every listed file must be
  included at its specified path. `dataset_variable_terms` is required when a
  dataset record contains file groups.
- **Metadata-only exceptions:** in each dataset record, omit `dataset_file` or
  leave it as an empty list (`[]`). You do not need filenames or variable
  descriptions for recordings you are not supplying.

Dataset records without recording lists may coexist with records that list
files. Validation checks all metadata and the listed recordings; it does not
establish completeness of all data collected in a study. A missing listed file
is an error, even if none of the listed files are supplied. An incomplete group
such as `dataset_file: [{}]` is not an empty recording list.

The validator reports its scope automatically. Contributors do not add access
levels or a metadata-only flag to their metadata. An orange **Metadata only**
registry badge means recording contents were not assessed, not that the
metadata failed validation.

These submission rules apply to schema 4.0.0 with validator 0.8.0 or later.

</details>

[Temporal types, date references and timezone rules]({{ '/schema-4-temporal/' | relative_url }}).

Age ranges remain supported in schema 3.2.0 with validator 0.7.1 or later.

## Resource schemas
