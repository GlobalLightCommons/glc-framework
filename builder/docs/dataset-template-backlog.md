# Dataset template implementation and verification

Dataset templates are a builder-only convenience feature. They are not part of the GLC scientific metadata schema and must not appear in `datasets.json`, `datapackage.json`, or validator output.

Templates were previously disabled while the schema workflow and builder persistence were being stabilized. The current schema 3.2.0 implementation enables the optional template page and dataset controls. Historical branch names and schema 3.0.2 release conditions from the original backlog no longer describe this implementation.

## Intended workflow

- Users may skip templates and create dataset records manually.
- Users may create a reusable dataset and file-group structure on a separate template page.
- A saved template may generate linked dataset records for selected participants.
- Template updates propagate inherited values to linked datasets.
- Dataset-specific overrides remain unchanged when a template is updated.
- An inherited file group may be excluded from one dataset and restored later.
- A dataset may be detached so subsequent template updates no longer affect it.

## Persistence

- Standalone version 1.0.0 `.glc-template.json` files preserve one reusable structure. Saving downloads the file; Datasets can import it into an existing project without replacing records or inventories. Imports use the current study, create fresh template/group IDs, disambiguate names, clear unavailable device references, and reject malformed or unsupported files. Whole-project backups remain separate.
- Browser autosave and the portable `glc-builder-project.json` include saved templates, dataset links, overrides, exclusions, the active template editor, its unfinished draft, and the template name being entered.
- Template-only work counts as meaningful content and survives refresh.
- Project imports warn before replacing existing work. Unsupported versions, invalid template references, duplicate template IDs and malformed dataset/file-group structures are rejected before replacing the project.
- Older version 1.0.0 and 2.0.0 builder backups without template editor fields remain importable. The new optional fields do not change the project version.
- Original recordings must still be supplied separately. Browser storage is a convenience; the downloaded builder draft is the portable copy.

## Interface

- The main flow goes from Devices to Datasets to Export. Templates are an optional dataset tool, not a numbered step. Configure a dataset, save its reusable structure, then select the remaining participants. Manage saved templates is available after saving a template.
- Saving a configured dataset as a template is the primary template workflow. The creation panel is hidden until a template exists.
- Datasets exposes participant selection and generation, restoration of excluded groups, and detaching a record.
- Generation replaces an untouched initial placeholder, but retains configured example datasets. When an example represents the first participant, select only the other participants.
- The template preview shows the current template structure. Template creation is also available for metadata-only records.
- Selecting recordings prefers a known template header over same-width device preambles. Column-count detection remains the fallback for unfamiliar structures.
- Record buttons remain mounted during unchanged input-blur renders so switching records does not lose a click.

## Automated verification

- `tests/dataset-templates.test.js` checks 20-participant generation, independent records, cleared filenames/collection dates, inheritance, local overrides, excluded groups, detaching, unfinished editor backups, legacy project versions, malformed imports, and known-header detection.
- `tests/dataset-templates.browser.js` runs the 20-participant light/activity workflow at desktop and mobile viewport sizes. It imports normal metadata, saves a template, generates records, selects recordings, checks updates/overrides/exclusions/restoration/detaching, refreshes, imports a portable backup in a fresh browser context, rejects a malformed backup, and downloads the actual package ZIP.
- `tests/validate-template-export.py` adds synthetic recordings to those ZIPs and runs the canonical validator against the exported packages. Each package contains 20 participants, 20 dataset records, and 40 file groups/recordings.
- Framework CI runs the function checks, browser journeys and exported-package validation and retains screenshots/reports as artifacts. See the builder README for local commands.

## Scientific export boundary

Templates and their relationships belong only in the builder draft. `datasets.json` contains the completed dataset records and file groups, without template IDs or exclusion state. The metadata ZIP excludes the builder draft and original recordings. Schema 2.0.0 imports continue to be upgraded into the current 3.2.0 workflow.
