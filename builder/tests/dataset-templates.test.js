const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app.js', 'utf8');
function declaration(name) {
  const start = source.indexOf(`function ${name}(`);
  assert(start >= 0, `Missing ${name}`);
  const next = /\n(?:async )?function /.exec(source.slice(start + 1));
  return source.slice(start, next ? start + 1 + next.index : undefined);
}
const context = vm.createContext({
  GlcTemporal: require('../temporal-metadata.js'),
  console, fields: {schemaVersion: {value: '3.2.0'}}, PROJECT_FIELD_KEYS: [],
  document: {querySelector: () => ({scrollIntoView() {}})},
  downloadText: () => {}, getDeviceIds: () => ['D001'],
  state: {activeStep: 'templates', datasets: [], datasetTemplates: [], activeDatasetIndex: 0, activeGroupIndex: 0,
    studyGroups: [], summaryStatistics: [], contributors: [], participants: [], characteristics: [], devices: [], datasheets: [], datasheetImportedFiles: []},
  datasetTemplateName: {value: 'Light and activity'}, datasetTemplateSelect: {value: ''},
  datasetTemplateStatus: {}, datasetTemplateSaveStatus: {},
  datasetTemplateParticipants: {querySelectorAll: () => Array.from({length: 20}, (_, i) => ({value: `P${i + 1}`}))},
  syncActiveDatasetFromControls: () => {}, syncControlsFromActiveDataset: () => {},
  renderTemplateEditorControls: () => {}, renderDatasetTemplateTools: () => {}, renderDatasetRecords: () => {},
  renderAllMetadataSections: () => {}, updateCrossrefOptions: () => {}, loadSchemaHelp: () => {},
  syncControlsFromActiveGroup: () => {}, renderTerms: () => {}, renderFileGroups: () => {}, renderVariables: () => {},
  setStep: step => { context.state.activeStep = step; }, updatePreview: () => {},
  getStudyId: () => 'STUDY', restoringDraft: false,
});
vm.runInContext(source.slice(0, source.indexOf('const FALLBACK_TIME_ZONES')), context);
for (const name of ['activeDataset', 'syncDatasetControlsIfNeeded', 'isBlank', 'hasAnyValue',
  'fileGroupHasUserContent', 'datasetHasUserContent', 'builderHasMeaningfulContent', 'projectSnapshotHasMeaningfulContent',
  'reusableTemplateSnapshot', 'propagateTemplateValue', 'applyTemplateUpdateToDataset',
  'saveActiveDatasetAsTemplate', 'createLinkedDatasetFromTemplate', 'detachActiveDatasetFromTemplate',
  'removeFileGroup',
  'buildDatasetTemplateFile', 'downloadDatasetTemplate', 'datasetTemplateFromFile', 'validateTemplateFieldTypes',
  'normalizeBuilderSchemaVersion', 'normalizeProjectDataset', 'buildBuilderProject', 'restoreBuilderProject']) {
  vm.runInContext(declaration(name), context);
}
const run = code => vm.runInContext(code, context);
const json = value => JSON.parse(JSON.stringify(value));
run(`state.templateDraft = createDatasetRecord();
  state.templateDraft.studyId = 'STUDY';
  state.templateDraft.fileGroups = ['light', 'accelerometry'].map(modality => ({...createFileGroup(),
    modalities: [modality], role: 'primary', dataState: 'raw', columns: ['timestamp', 'value'],
    files: ['original.csv'], datetimeSource: 'collection', collectionDatetime: '2026-01-01'}));
  saveActiveDatasetAsTemplate();
  datasetTemplateSelect.value = state.datasetTemplates[0].templateId;
  state.datasets = [createDatasetRecord()]; state.datasets[0].studyId = 'STUDY';
  createLinkedDatasetFromTemplate();`);
assert.equal(context.state.datasets.length, 20, 'Replace only the untouched placeholder');
assert.equal(new Set(context.state.datasets.map(d => d.participantId)).size, 20);
for (const dataset of context.state.datasets) {
  assert.equal(dataset.fileGroups.length, 2);
  assert(dataset.fileGroups.every(group => group.files.length === 0 && group.collectionDatetime === ''));
}
context.state.datasets[0].fileGroups[0].instructions = 'Local override';
context.state.datasets[0].fileGroups[0].files = ['P1-light.csv'];
context.state.datasets[0].fileGroups[0].filePathsArePackageRelative = true;
assert.equal(context.state.datasets[1].fileGroups[0].files.length, 0, 'Generated records must be independent');
run(`var previous = cloneJson(state.datasetTemplates[0]); var updated = cloneJson(previous);
  updated.dataset.fileGroups[0].instructions = 'Shared update';
  state.datasets.forEach(d => applyTemplateUpdateToDataset(d, previous, updated));`);
assert.equal(context.state.datasets[0].fileGroups[0].instructions, 'Local override');
assert.equal(context.state.datasets[0].fileGroups[0].files[0], 'P1-light.csv');
assert.equal(context.state.datasets[0].fileGroups[0].filePathsArePackageRelative, true,
  'Template updates must preserve imported-path semantics with participant files');
assert.equal(context.state.datasets[1].fileGroups[0].instructions, 'Shared update');
run(`var deleted = propagateTemplateValue({timestamp: {primary: true}}, {timestamp: {primary: false}}, {});`);
assert.deepEqual(json(context.deleted), {}, 'Preserve a locally removed variable without creating undefined metadata');
run(`var excluded = cloneJson(state.datasets[1]);
  excluded.excludedTemplateGroupIds = [excluded.fileGroups[1].templateGroupId];
  excluded.fileGroups.pop(); applyTemplateUpdateToDataset(excluded, previous, updated);`);
assert.equal(context.excluded.fileGroups.length, 1);
run(`state.templateDraft = cloneJson(previous.dataset); state.templateDraft.templateId = previous.templateId;
  state.fileGroups = state.templateDraft.fileGroups; removeFileGroup(1);
  var reducedTemplate = reusableTemplateSnapshot(state.templateDraft, previous);`);
assert.equal(context.reducedTemplate.fileGroups.length, 1, 'Removing a group in the template editor must remove it from the template');
assert.equal(context.state.templateDraft.excludedTemplateGroupIds.length, 0, 'A template edit is not a participant exclusion');
run(`var addedTemplate = cloneJson(previous); addedTemplate.dataset.fileGroups.push({...createFileGroup(), templateGroupId: 'new-group'});
  var linked = cloneJson(state.datasets[1]); applyTemplateUpdateToDataset(linked, previous, addedTemplate);`);
assert.equal(context.linked.fileGroups.length, 3, 'New inherited groups propagate');
run(`var removedTemplate = {...previous, dataset: reducedTemplate}; applyTemplateUpdateToDataset(linked, addedTemplate, removedTemplate);`);
assert.equal(context.linked.fileGroups.length, 1, 'Removed inherited groups are removed from linked records');
run(`state.activeStep = 'datasets'; state.activeDatasetIndex = 2; detachActiveDatasetFromTemplate();`);
assert.equal(context.state.datasets[2].templateId, '');
assert(context.state.datasets[2].fileGroups.every(group => !group.templateGroupId));

let syncCount = 0;
context.syncActiveDatasetFromControls = () => { syncCount++; };
run(`state.activeStep = 'templates'; state.templateDraft.instructions = 'Unsaved editor change';
  datasetTemplateName.value = 'Unsaved name'; var backup = buildBuilderProject();`);
assert.equal(syncCount, 1, 'Backups must synchronize template controls');
assert.equal(context.backup.template_draft.instructions, 'Unsaved editor change');
assert.equal(context.backup.template_name_draft, 'Unsaved name');
run(`state.templateDraft = createDatasetRecord(); state.activeTemplateEditorId = '';
  state.datasetTemplates = []; state.datasets = []; restoreBuilderProject(backup);`);
assert.equal(context.state.datasets.length, 20);
assert.equal(context.state.templateDraft.instructions, 'Unsaved editor change');
assert.equal(context.state.datasets[0].fileGroups[0].filePathsArePackageRelative, true,
  'Draft backups must preserve imported-path semantics');
assert.equal(context.state.activeTemplateEditorId, context.backup.active_template_editor_id);
assert.equal(context.state.fileGroups, context.state.templateDraft.fileGroups);
assert.equal(context.datasetTemplateName.value, 'Unsaved name');

for (const version of ['1.0.0', '2.0.0']) {
  context.legacy = {...json(context.backup), builder_project_version: version};
  delete context.legacy.template_draft;
  delete context.legacy.active_template_editor_id;
  run('restoreBuilderProject(legacy)');
  assert.equal(context.state.datasets.length, 20);
}
const unchanged = json(context.state);
for (const invalid of [
  {...json(context.backup), builder_project_version: '999.0.0'},
  {...json(context.backup), datasets: [{}]},
  {...json(context.backup), template_draft: {fileGroups: []}},
  {...json(context.backup), active_template_editor_id: 'missing'},
  {...json(context.backup), dataset_templates: [...json(context.backup.dataset_templates), ...json(context.backup.dataset_templates)]},
  {...json(context.backup), participants: {}},
]) {
  context.invalid = invalid;
  assert.throws(() => run('restoreBuilderProject(invalid)'));
  assert.deepEqual(json(context.state), unchanged, 'Invalid imports must leave current work intact');
}
run(`state.datasets = [createDatasetRecord()]; state.datasetTemplates = [];
  state.templateDraft = createDatasetRecord(); state.templateDraft.fileGroups[0].modalities = ['light'];`);
assert(run('builderHasMeaningfulContent()'), 'Template-only work must be autosaved');
assert(run('projectSnapshotHasMeaningfulContent(buildBuilderProject())'));
run(`state.activeStep = 'templates'; state.templateDraft = createDatasetRecord(); state.templateDraft.includeRecordings = false;
  datasetTemplateName.value = 'Metadata only'; saveActiveDatasetAsTemplate();
  datasetTemplateSelect.value = state.datasetTemplates.at(-1).templateId;
  state.datasets = [createDatasetRecord()];`);
context.datasetTemplateParticipants.querySelectorAll = () => [];
run('createLinkedDatasetFromTemplate()');
assert.equal(context.state.datasets.length, 1, 'No selected participant creates one unassigned record');
assert.equal(context.state.datasets[0].participantId, '');
assert.equal(context.state.datasets[0].includeRecordings, false, 'Metadata-only templates retain their recording choice');

run(`var templateFile = buildDatasetTemplateFile(previous); state.datasetTemplates.push(cloneJson(previous));`);
assert.equal(context.templateFile.dataset.studyId, '', 'Portable templates do not keep a source study ID');
assert(context.templateFile.dataset.fileGroups.every(group => !group.files.length && !group.collectionDatetime));
const originalDatasets = json(context.state.datasets);
const originalTemplates = json(context.state.datasetTemplates);
context.getStudyId = () => 'CURRENT-STUDY';
run(`templateFile.dataset.fileGroups[0].deviceId = 'D001';
  templateFile.dataset.fileGroups[1].deviceId = 'MISSING';
  var importedTemplate = datasetTemplateFromFile(templateFile);`);
assert.equal(context.importedTemplate.dataset.studyId, 'CURRENT-STUDY');
assert.equal(context.importedTemplate.dataset.fileGroups[0].deviceId, 'D001');
assert.equal(context.importedTemplate.dataset.fileGroups[1].deviceId, '');
assert.notEqual(context.importedTemplate.templateId, context.state.datasetTemplates.at(-1).templateId);
assert.notEqual(context.importedTemplate.dataset.fileGroups[0].templateGroupId, context.state.datasetTemplates.at(-1).dataset.fileGroups[0].templateGroupId);
assert.equal(context.importedTemplate.name, `${context.templateFile.name} (2)`);
assert.deepEqual(json(context.state.datasets), originalDatasets, 'Parsing a standalone template keeps dataset records');
assert.deepEqual(json(context.state.datasetTemplates), originalTemplates, 'Parsing does not mutate existing templates');
for (const invalid of [
  {}, {...json(context.templateFile), builder_template_version: '9.0.0'},
  {...json(context.templateFile), schema_version: '2.0.0'},
  {...json(context.templateFile), name: ''},
  {...json(context.templateFile), dataset: {fileGroups: [{columns: [null]}]}},
  {...json(context.templateFile), dataset: {fileGroups: [{preprocessingDesc: 42}]}},
  {...json(context.templateFile), dataset: {fileGroups: [{variableState: {timestamp: null}}]}},
]) {
  context.invalidTemplate = invalid;
  assert.throws(() => run('datasetTemplateFromFile(invalidTemplate)'));
}
console.log('Standalone template portability, reference handling, duplicate isolation and invalid-file checks passed.');
console.log('Template generation, overrides, exclusions, detach, draft recovery and invalid-import checks passed.');

for (const name of ['escapeRegExp', 'detectDelimiter', 'parseDelimitedLine', 'normalizeHeader', 'findHeaderRow']) {
  vm.runInContext(declaration(name), context);
}
vm.runInContext(source.slice(source.indexOf('async function readFileHeader('), source.indexOf('async function handleFileSelection(')), context);
context.file = {text: async () => 'Device export,Example\nGenerated,test\ntimestamp,light\n2026-01-01,123\n'};
vm.runInContext("readFileHeader(file, ['timestamp', 'light'])", context).then(header => {
  assert.equal(header.headerRow, 3);
  assert.deepEqual(json(header.columns), ['timestamp', 'light']);
  console.log('Template header matching skips same-width device preambles.');
}).catch(error => {console.error(error); process.exitCode = 1;});

// Temporal templates must be portable without leaking archived participant values.
run(`var temporalDataset = cloneJson(previous.dataset);
  temporalDataset.temporalImportOriginal = {dataset_id: 'P007', files: ['private-P007.csv']};
  temporalDataset.fileGroups[0].temporalVersion = 4;
  temporalDataset.fileGroups[0].temporalMigrationOriginal = {files: ['private-P007.csv'], collectionDatetime: '2026-01-07'};
  temporalDataset.fileGroups[0].variableState = {
    day: {type: 'date', format: 'YYYY-MM-DD', primary: false},
    paired: {type: 'time', format: 'HH:mm', timeStandalone: false, dateColumn: 'day', timezone: 'UTC', primary: false},
    usual: {type: 'time', format: 'HH:mm', timeStandalone: true, primary: false}
  };
  var temporalTemplate = {name: 'Temporal test', dataset: temporalDataset};
  var temporalFile = buildDatasetTemplateFile(temporalTemplate);
  var temporalImported = datasetTemplateFromFile(temporalFile);`);
assert.equal(context.temporalFile.schema_version, '4.0.0');
assert.equal(context.temporalImported.dataset.fileGroups[0].variableState.paired.timeStandalone, false);
assert.equal(context.temporalImported.dataset.fileGroups[0].variableState.usual.timeStandalone, true);
assert(!JSON.stringify(context.temporalFile).includes('private-P007.csv'));
assert(!JSON.stringify(context.temporalFile).includes('2026-01-07'));
assert(context.temporalDataset.temporalImportOriginal, 'Source archive remains available to project backups');
assert(context.temporalDataset.fileGroups[0].temporalMigrationOriginal);
for (const invalid of ['false', 0, null]) {
  context.badTemporal = json(context.temporalFile);
  context.badTemporal.dataset.fileGroups[0].variableState.paired.timeStandalone = invalid;
  assert.throws(() => run('datasetTemplateFromFile(badTemporal)'));
}
console.log('Schema-4 temporal templates retain booleans and exclude original participant archives.');

// A restored legacy project's template baselines and overrides migrate atomically.
run(`var legacyGroup = {...createFileGroup(), templateGroupId: 'legacy-group',
  columns: ['timestamp'], datetimeSource: 'column', datetimeDate: 'timestamp',
  datetimeDateformat: 'YYYY-MM-DD HH:mm:ss', fileTimezone: 'Europe/Berlin',
  variableState: {timestamp: {type: 'string', primary: false}}};
  var legacyBase = {...createDatasetRecord(), fileGroups: [legacyGroup]};
  var legacyLinked = cloneJson(legacyBase);
  legacyLinked.templateId = 'legacy-template';
  legacyLinked.fileGroups[0].fileTimezone = 'UTC';
  var legacyProject = {...cloneJson(backup), schema_version: '3.2.0',
    active_template_editor_id: '', active_dataset_index: 0, active_group_index: 0,
    active_step: 'datasets', datasets: [legacyLinked], template_draft: cloneJson(legacyBase),
    dataset_templates: [{templateId:'legacy-template', name:'Legacy', dataset:legacyBase}]};`);
const originalLegacyProject = json(context.legacyProject);
run('restoreBuilderProject(legacyProject)');
assert.deepEqual(json(context.legacyProject), originalLegacyProject, 'Do not mutate the source backup');
assert.equal(context.state.datasets[0].fileGroups[0].variableState.timestamp.timezone, 'UTC');
assert.equal(context.state.datasetTemplates[0].dataset.fileGroups[0].variableState.timestamp.timezone, 'Europe/Berlin');
assert.equal(context.state.templateDraft.fileGroups[0].variableState.timestamp.type, 'datetime');
run(`var oldLegacyTemplate = cloneJson(state.datasetTemplates[0]);
  var changedLegacyTemplate = cloneJson(oldLegacyTemplate);
  changedLegacyTemplate.dataset.fileGroups[0].instructions = 'Updated instructions';
  applyTemplateUpdateToDataset(state.datasets[0], oldLegacyTemplate, changedLegacyTemplate);`);
assert.equal(context.state.datasets[0].fileGroups[0].variableState.timestamp.timezone, 'UTC');
assert.equal(context.state.datasets[0].fileGroups[0].instructions, 'Updated instructions');
run(`var standaloneLegacy = buildDatasetTemplateFile({name:'Legacy import', dataset:legacyBase});
  var migratedStandalone = datasetTemplateFromFile(standaloneLegacy);`);
assert.equal(context.migratedStandalone.dataset.fileGroups[0].temporalVersion, 4);
assert.equal(context.migratedStandalone.dataset.fileGroups[0].variableState.timestamp.timezone, 'Europe/Berlin');
console.log('Legacy backup/template migrations preserve linked timezone overrides.');
