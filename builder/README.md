# GLC metadata builder

<img src="assets/GLC_Logo.png" alt="Global Light Commons logo" width="320">

A browser-based metadata builder for creating GLC metadata packages without hand-editing JSON and CSV files.

Open the hosted builder here:

```text
https://builder.globallightcommons.org/
```

The builder runs in the browser. Files selected by users are read locally by the browser and are not uploaded to a server.

## What it does

The builder helps data owners create a draft GLC metadata package by guiding them through:

- project setup
- study metadata
- participants and participant characteristics
- devices
- device and sensor datasheets
- reusable dataset templates (optional)
- participant-level datasets
- dataset file groups and variables
- export and soft validation

It creates packages using the current schema release, `4.0.0`.

## What it exports

The builder can download individual metadata files:

- `datapackage.json`
- `study.json`
- `participants.csv`
- `participant_characteristics.csv`, when rows are present
- `devices.json`
- `device_datasheet.json`
- `datasets.json`

It can also download a metadata package `.zip`.

The zip contains:

- generated metadata files
- the selected schema bundle referenced by `datapackage.json`
- a short `README.txt`

The zip does not include the original data files selected in the dataset file assistant. Those files still need to be added to the exported package before running the full validator.

Newly selected recordings are referenced under `data/recordings/<dataset ID>/<filename>`
(the dataset ID is URL-encoded as one folder name). Copy the original files to
those exported paths before validation. Identical filenames in different datasets
therefore remain separate. Imported recording paths are preserved exactly when
metadata are exported again, including paths directly at the package root.
Use **Recording paths in the package** in each file group to enter custom paths,
one per line (for example, `files/S02/light.csv`). Paths must stay inside the
package and use forward slashes. **Use default recording paths** restores the
dataset-specific layout. Custom paths survive saved drafts and metadata imports;
reselecting files with matching filenames keeps their custom paths. Reusable
templates omit these participant-specific paths.
The builder warns when a recording path is referenced more than once; review
whether it is intentionally a shared file or needs a distinct path. Older drafts
that retained only filenames receive the same dataset-specific folders on export;
already flattened paths imported from metadata require correction at the source.

## Required resources

The GLC datapackage profile requires these core resources:

- `study`
- `participants`
- `datasets`
- `devices`
- `device_datasheets`

The recognized optional resource is:

- `participant_characteristics`

Additional supporting resources, such as scripts, README files, raw-data folders, or codebooks, are allowed by the profile but are not yet exposed in this builder UI.

## Key features

For a metadata-only 4.0.0 package, turn off **Describe recording files for this dataset**
for every dataset. The builder omits `dataset_file` and its variable-term
vocabulary from metadata, while preserving file-group edits in local drafts.
Every listed recording must be added at its exported path before validator
submission. Some dataset records may omit recording lists while others list
files; recording results cover only the files listed. The metadata zip does
not contain original recordings. No access labels or validation-mode fields
are exported.

- The current builder exports schema `4.0.0`; older packages are migrated on import
- Existing packages and builder drafts migrate into the `4.0.0` workflow, preserving original import data in backups
- Required fields marked with red asterisks
- Hover help from local schema descriptions
- JSON/CSV/TSV imports where practical
- Cross-reference dropdowns for study, participant, device, and datasheet IDs
- Multiple dataset records per study
- Dataset file groups with independent modality, device, location, temporal-resolution, datetime, collection, role, and processing metadata
- Header detection for selected CSV/TXT/TSV dataset files
- Auto-detected dataset variables from file headers
- File-group-level variable terms, labels, units, calibration notes, semantic-term dropdowns, and primary-variable selection
- Concise variable labels with an optional description field for full questionnaire prompts, source wording, instructions, and interpretation
- Variable units are required for `numeric` and `integer` variables and omitted for `string`, `boolean`, `factor`, `datetime`, `date` and `time` variables. The builder suggests common UCUM codes while permitting a precise custom unit; placeholder values such as `N/A` and `Unknown` are rejected.
- Soft validation panel on the Export page
- Browser-local draft autosave with resume and start-over controls
- Downloadable and re-importable builder drafts (`glc-builder-project.json`)
- Individual metadata downloads and zip export

Autosave remains on the current device in the browser's local storage. Saved
builder drafts preserve metadata entries, detected headers, and selected file names,
but do not contain or retain browser access to the original measurement files.

## Device calibration declarations

In Device Inventory, explicitly select **Provide calibration date** or
**Uncalibrated / calibration date unavailable**. Supply the most recent
calibration date applicable to the measurements, or select uncalibrated when
no applicable date can be provided, including unavailable historical records.
A blank date is not silently converted. The exported `device_calibration_date`
contains a real `YYYY-MM-DD` date or the exact string `uncalibrated`.

An uncalibrated declaration produces a warning in the full validator's JSON and
HTML reports; an otherwise valid package can pass. This declaration does not
establish that the device was never calibrated. Invented or impossible dates,
`unknown`, null, and missing declarations are invalid. This requires schema
3.2.0 and validator 0.7.0 or later. Older imported dates are preserved.

## Dataset model

User-facing guidance is available in [Organizing datasets and file groups](https://globallightcommons.github.io/glc-framework/docs/organizing-datasets/).

For participant-associated data, the builder normally treats one dataset record as the collection of file groups associated with one participant in the relevant study period.

Use a new dataset record when the participant or the relevant study period or measurement context changes. Non-participant data can be represented explicitly by setting the participant association to false.

Use separate file groups when files differ in structure, modality, device association, device location, temporal resolution, datetime representation, collection method, processing state, or analytical role. Device metadata belong to the applicable file group rather than the dataset as a whole.

Examples:

- Head, wrist, and chest sensor data for one participant can be file groups in the same participant dataset, with each sensor group linked to its corresponding device.
- A wear log can be a supporting file group in that participant dataset. Link it to a device only when the complete file group unambiguously concerns one device.
- Questionnaires and diaries can be separate file groups in the participant dataset, with no device link when they concern no device or concern multiple devices collectively.

## Soft validation

The Export page includes a soft validation panel. It does not block downloads.

The panel currently checks for common issues, including:

- missing required study fields
- missing required participants
- missing required device fields
- missing required datasheet fields
- missing dataset IDs and cross-references
- missing dataset file groups, files, columns, datetime metadata, and primary variables
- duplicate dataset IDs
- cross-reference mismatches between datasets, participants, devices, and study

The Python validator remains the authoritative validation step.

## Schema bundle

A local copy of the current schema bundle is included at:

```text
schemas/4.0.0/
```

This lets the builder show schema descriptions as hover help and lets users download schema files directly from the UI.

## Development

For local development, serve the static files from this repository:

```bash
python3 -m http.server 8766
```

Then open:

```text
http://localhost:8766
```

If changes do not appear immediately, hard refresh the browser.
## Dataset templates

Start on **Datasets** after Devices and configure one dataset with its file groups. If other participants use the same structure, enter a template name under **Reuse this dataset for other participants (optional)** and select **Save and download template**. The builder downloads a standalone `.glc-template.json` file, keeps your configured dataset, and takes you to participant selection. If you do not need a template, proceed directly to Export.

The **Create datasets from a template** section appears only after you save or load a template. Saving takes you there automatically. On **Datasets**, select the saved template under that heading, check the participants, and select **Create dataset records from template**. One linked record is created per selected participant. If an example already represents the first participant, select only the remaining participants. Leaving all participants unchecked creates one unassigned record.

Templates reuse shared metadata, including file-group structure and variable definitions. Dataset IDs, participant IDs, filenames, and fixed collection dates/times are not copied. Complete a unique dataset ID, select the recording files for each group, supply any fixed collection dates/times, and review device references and other participant-specific differences. When selecting a file, the builder looks for the template's existing header before falling back to automatic header detection.

Select **Manage saved templates** on Datasets to edit a saved template. Templates are a dataset tool, not a separate numbered step. **Update selected template** applies inherited changes to linked records while preserving local overrides and excluded groups. On **Datasets**, an excluded group can be restored and a record can be detached from its template. Detaching keeps its metadata but stops later template updates.

To reuse only a template later, use the highlighted **Load a dataset template** card directly on **Datasets** and choose the downloaded template JSON file. It adds the shared structure without replacing your current study, participants, devices, or dataset records. Select participants to create new records, then fill in their IDs, filenames, collection dates/times, and other differences. The imported structure uses the current study ID; device references absent from the current inventory are cleared and must be reviewed. Repeated imports receive distinct template IDs and names.

**Download selected template (.json)** downloads the saved template again. When editing a template, use **Update selected template** before downloading if you want those shared edits included. Template files contain shared metadata and variable definitions, without source study/participant/dataset IDs, filenames, or fixed collection dates/times. They do not include device inventories or original recordings.

Browser autosave and **Save builder draft (.json)** still preserve the entire editable project, including saved templates, links, exclusions, and unfinished template editor work. Restore a whole project under **Project setup**; use the Datasets template loader for template-only reuse. Scientific metadata and the exported metadata ZIP contain only generated records, without builder template state.

### Template regression checks

From `builder/`, run `node tests/dataset-templates.test.js` for generation, inheritance, exclusions, draft persistence, legacy backups, and invalid-import checks, including standalone template portability. To run desktop and mobile browser journeys:

```sh
npm install --no-save --package-lock=false playwright@1.57.0
npx playwright install chromium
TEMPLATE_TEST_OUTPUT=/tmp/glc-template-browser node tests/dataset-templates.browser.js
```

From the repository root, using a Python environment with `validator/requirements.txt` installed, validate both browser-exported ZIPs with their synthetic recording files:

```sh
python builder/tests/validate-template-export.py /tmp/glc-template-browser
```

These checks also run in framework CI. The browser tests use 20 synthetic participants with separate light and activity groups and check template saving, file selection, updates, overrides, exclusions/restoration, detaching, refresh recovery, portable backups, malformed backups, and ZIP export. Implementation notes are in `docs/dataset-template-backlog.md`.

## Schema 4.0.0 temporal metadata

New projects default to **4.0.0**, with per-variable
`datetime`, `date`, and `time` metadata. Validator 0.8.0 is required. The default
is 4.0.0; older schema bundles remain available for validation.

The common temporal settings above each file group's timestamp controls populate
empty variable fields. Check individual variables and select **Apply defaults to
checked temporal variables** to replace their settings. Editing a common setting
alone preserves existing values. A paired time requires a date-column selection.
Every datetime and paired time requires an IANA timezone, even with embedded
offsets. Fixed collection values have their own date/datetime type and timezone.

Older imports and restored templates migrate together so linked overrides are preserved.
Migration converts the declared main timestamp only; additional timestamp
strings require explicit classification. Original imported metadata and legacy
state are preserved in project backups. Review export warnings before generating
a package. Age bands are supported in 3.2.0 and 4.0.0; keep original bands rather than estimating ages.

Run `node tests/temporal-metadata.test.js` and `node tests/temporal.browser.js`.
The latter tests desktop/mobile controls, migration, defaults, pairing, backup,
reload and ZIP exports. See `validator/docs/schema-4.0.0-release.md` for the
metadata contract and publication sequence.
