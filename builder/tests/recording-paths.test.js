const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app.js', 'utf8');
function declaration(name) {
  const start = source.search(new RegExp(`(?:async )?function ${name}\\(`));
  assert(start >= 0, `Missing ${name}`);
  const next = /\n(?:async )?function /.exec(source.slice(start + 1));
  return source.slice(start, next ? start + 1 + next.index : undefined);
}
const context = vm.createContext({
  fields: {schemaVersion: {value: '3.2.0'}},
  GlcDatetimeMetadata: {applyFileDatetimeToGroup() {}, buildFileDatetimeFromGroup: () => ({})},
  mergeTermsWithVariables: () => [], variableStateFromSchema: () => ({}),
  getVariableMetadata: () => [], hasAnyValue: () => false,
  fileGroupRequiresDevice: () => false, fileGroupAllowsDevice: () => false,
  suggestDatetimeColumn: () => '', getPrimaryVariables: () => [], getDatasetVariableTerms: () => [],
  validationIssue: (section, message) => ({section, message}),
  readFileHeader: async file => ({fileName: file.name, columns: ['value'], delimiter: ',', headerRow: 1}),
  seedVariableState: () => ({}), syncControlsFromActiveGroup() {}, renderFileGroups() {},
  renderVariables() {}, updatePreview() {}, fileSummary: {}, fileWarning: {}, recordingPathsInput: {value: ''},
});
vm.runInContext(source.slice(0, source.indexOf('const FALLBACK_TIME_ZONES')), context);
for (const name of ['isBlank', 'pathBasename', 'fileGroupFromSchema', 'datasetFilePaths',
  'recordingPathIssues', 'buildDatasetFile', 'buildDatasetRecordDraft', 'formatDelimiter', 'handleFileSelection',
  'handleRecordingPathsInput', 'resetRecordingPaths', 'normalizeProjectDataset']) {
  vm.runInContext(declaration(name), context);
}
const json = value => JSON.parse(JSON.stringify(value));
const exportedPaths = record => json(context.buildDatasetRecordDraft(record).dataset_file[0].dataset_file_names);
function record(id, group) {
  return {datasetId: id, participantId: id, fileGroups: [group], latitude: '', longitude: ''};
}

// Imported full paths (including root files) survive actual metadata export twice.
for (const paths of [['data/recordings/S02/light.csv'], ['light.csv'], ['data/S02/a.csv', 'data/S02/b.csv']]) {
  let group = context.fileGroupFromSchema({dataset_file_names: paths}, [], 'Light');
  assert.deepEqual(exportedPaths(record('S02', group)), paths);
  group = context.fileGroupFromSchema(context.buildDatasetRecordDraft(record('S02', group)).dataset_file[0], [], 'Light');
  assert.deepEqual(exportedPaths(record('S02', group)), paths);
}

(async () => {
  const datasets = [];
  for (const id of ['S02', 'S03']) {
    const group = context.fileGroupFromSchema({dataset_file_names: ['old/other.csv']}, [], 'Light');
    context.activeGroup = () => group;
    await context.handleFileSelection({target: {files: [{name: 'light.csv'}]}});
    datasets.push(record(id, group));
    assert.deepEqual(exportedPaths(datasets.at(-1)), [`data/recordings/${id}/light.csv`]);
  }
  assert.equal(context.recordingPathIssues(datasets).length, 0);
  const custom = datasets[0];
  context.activeGroup = () => custom.fileGroups[0];
  context.recordingPathsInput.value = 'files/S02/light.csv\nfiles/S02/light-night.csv';
  context.handleRecordingPathsInput();
  const customPaths = ['files/S02/light.csv', 'files/S02/light-night.csv'];
  assert.deepEqual(exportedPaths(custom), customPaths);
  assert.deepEqual(exportedPaths(context.normalizeProjectDataset(json(custom))), customPaths,
    'Custom paths survive draft normalization');
  await context.handleFileSelection({target: {files: [{name: 'light.csv'}, {name: 'light-night.csv'}]}});
  assert.deepEqual(exportedPaths(custom), customPaths, 'Reselecting matching files keeps custom paths');
  context.resetRecordingPaths();
  assert.deepEqual(exportedPaths(custom), ['data/recordings/S02/light.csv', 'data/recordings/S02/light-night.csv']);
  // Return to a single file for the remaining default-path checks.
  custom.fileGroups[0].files = ['light.csv'];
  for (const path of ['/Users/example/light.csv', '../light.csv', 'files/../light.csv', 'C:\\light.csv', 'https://example.com/light.csv']) {
    const group = context.fileGroupFromSchema({dataset_file_names: [path]}, [], 'Light');
    assert.equal(context.recordingPathIssues([record('S02', group)]).length, 1, path);
  }
  // Older browser drafts with basenames also gain distinct paths.
  assert.deepEqual(exportedPaths(record('S04', {...datasets[0].fileGroups[0], filePathsArePackageRelative: undefined})),
    ['data/recordings/S04/light.csv']);
  const a = record('A/B', datasets[0].fileGroups[0]);
  const b = record('A%2FB', datasets[0].fileGroups[0]);
  assert.deepEqual(exportedPaths(a), ['data/recordings/A%2FB/light.csv']);
  assert.notDeepEqual(exportedPaths(a), exportedPaths(b));
  assert.deepEqual(exportedPaths(record('..', datasets[0].fileGroups[0])), ['data/recordings/%2E%2E/light.csv']);
  a.participantAssociated = false;
  assert.deepEqual(exportedPaths(a), ['data/recordings/A%2FB/light.csv']);
  const imported = ['data/datasets/light.csv', './data/datasets//light.csv'].map((path, i) =>
    record(`S${i}`, context.fileGroupFromSchema({dataset_file_names: [path]}, [], 'Light')));
  assert.equal(context.recordingPathIssues(imported).length, 1, 'Warn about flattened imported paths');
  imported[1].includeRecordings = false;
  assert.equal(context.recordingPathIssues(imported).length, 0, 'Ignore omitted recordings');
  assert(source.includes('...recordingPathIssues(datasetsWithContent)'), 'Include collisions in export review');
  console.log('Recording path import, selection, export, and collision checks passed.');
})().catch(error => {console.error(error); process.exitCode = 1;});
