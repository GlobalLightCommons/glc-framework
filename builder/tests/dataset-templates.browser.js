// Run from builder/: node tests/dataset-templates.browser.js
// Requires playwright; optionally set CHROME_EXECUTABLE and TEMPLATE_TEST_OUTPUT.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const http = require('node:http');
const {chromium} = require('playwright');

async function main() {
  const root = path.resolve(__dirname, '..');
  const output = process.env.TEMPLATE_TEST_OUTPUT || await fs.mkdtemp(path.join(os.tmpdir(), 'glc-template-browser-'));
  await fs.mkdir(output, {recursive: true});
  const fixture = path.resolve(root, '../validator/tests/fixtures/schema-3.2.0/pass');
  const seed = path.join(output, 'seed');
  await fs.cp(fixture, seed, {recursive: true});
  const read = async name => JSON.parse(await fs.readFile(path.join(seed, name), 'utf8'));
  const write = (name, value) => fs.writeFile(path.join(seed, name), JSON.stringify(value, null, 2));
  const datasets = await read('data/datasets.json');
  const activity = structuredClone(datasets[0].dataset_file[0]);
  activity.dataset_file_modality = ['accelerometry'];
  activity.dataset_file_crossref_device_id = 'D002';
  activity.dataset_file_names = ['data/datasets/P001_activity.csv'];
  activity.dataset_file_variables[1].dataset_file_variables_name = 'acceleration';
  activity.dataset_file_variables[1].dataset_file_variables_labels = 'Acceleration';
  activity.dataset_file_variables[1].dataset_file_variables_units = 'm/s2';
  activity.dataset_file_variables[1].dataset_file_variables_term.variable_name = 'acceleration';
  activity.primary_variables = ['acceleration'];
  datasets[0].dataset_file[0].dataset_file_names = ['data/datasets/P001_light.csv'];
  datasets[0].dataset_file.push(activity);
  await write('data/datasets.json', datasets);
  const lightCsv = await fs.readFile(path.join(seed, 'data/datasets/light.csv'), 'utf8');
  const activityCsv = lightCsv.replaceAll('illuminance', 'acceleration');
  await fs.writeFile(path.join(seed, 'data/datasets/P001_light.csv'), lightCsv);
  await fs.writeFile(path.join(seed, 'data/datasets/P001_activity.csv'), activityCsv);
  const devices = await read('data/devices.json');
  devices.push({...structuredClone(devices[0]), device_internal_id: 'D002', device_datasheet_id: 'activity-v1'});
  await write('data/devices.json', devices);
  const datasheets = await read('data/device_datasheets.json');
  const activitySheet = {...structuredClone(datasheets[0]), datasheet_id: 'activity-v1',
    datasheet_sensor_modality: ['accelerometer'], datasheet_type: 'Accelerometer'};
  activitySheet.datasheet_channel = [{datasheet_channel_nr: 1, datasheet_channel_name: 'acceleration', datasheet_channel_unit: 'm/s2'}];
  datasheets.push(activitySheet);
  await write('data/device_datasheets.json', datasheets);
  const study = await read('data/study.json');
  delete study[0].study_groups;
  study[0].study_sample = '20 synthetic participants';
  await write('data/study.json', study);
  await fs.writeFile(path.join(seed, 'data/participants.csv'),
    'participant_internal_id,participant_age,participant_sex,participant_gender\n'
    + Array.from({length: 20}, (_, i) => `P${String(i + 1).padStart(3, '0')},34,female,woman\n`).join(''));
  const secondSeed = path.join(output, 'second-project');
  await fs.cp(seed, secondSeed, {recursive: true});
  const secondStudy = structuredClone(study);
  secondStudy[0].study_internal_id = 'CURRENT-STUDY';
  const secondDatasets = structuredClone(datasets);
  secondDatasets[0].dataset_crossref.dataset_crossref_study_id = 'CURRENT-STUDY';
  await fs.writeFile(path.join(secondSeed, 'data/study.json'), JSON.stringify(secondStudy));
  await fs.writeFile(path.join(secondSeed, 'data/datasets.json'), JSON.stringify(secondDatasets));

  const server = http.createServer(async (req, res) => {
    try {
      const url = new URL(req.url, 'http://localhost');
      const filename = path.resolve(root, '.' + decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname));
      if (!filename.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
      const mime = {'.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.css': 'text/css', '.png': 'image/png'};
      res.setHeader('Content-Type', mime[path.extname(filename)] || 'application/octet-stream');
      res.end(await fs.readFile(filename));
    } catch { res.writeHead(404).end(); }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const url = `http://127.0.0.1:${server.address().port}`;
  let browser;
  const results = [];
  try {
    browser = await chromium.launch({headless: true, ...(process.env.CHROME_EXECUTABLE ? {executablePath: process.env.CHROME_EXECUTABLE} : {})});
    for (const [name, viewport] of [['desktop', {width: 1440, height: 1000}], ['mobile', {width: 390, height: 844}]]) {
      const context = await browser.newContext({viewport, acceptDownloads: true});
      const page = await context.newPage();
      page.setDefaultTimeout(12000);
      const errors = [];
      page.on('pageerror', error => errors.push(error.stack));
      page.on('dialog', dialog => dialog.accept());
      const step = async id => {
        if (id === 'templates') {
          await page.locator('[data-step-link="datasets"]').click();
          await page.locator('#manage-dataset-templates').click();
        } else await page.locator(`[data-step-link="${id}"]`).click();
      };
      const check = async (fn, message) => assert(await page.evaluate(fn), message);
      const download = async (selector, filename) => {
        const pending = page.waitForEvent('download');
        await page.locator(selector).click();
        const result = await pending;
        const target = path.join(output, `${name}-${filename}`);
        await result.saveAs(target);
        return target;
      };
      try {
        await page.goto(url);
        await page.waitForFunction(() => !!state.entitySchemas.dataset);
        assert.equal(await page.locator('[data-step-link="templates"]').count(), 0, 'Templates are not a separate workflow step');
        await step('datasets');
        assert(await page.locator('#dataset-template-import').isVisible(), 'Template loading is visible without expanding a section');
        assert(await page.getByRole('heading', {name: 'Load a dataset template', exact: true}).isVisible());
        assert(await page.getByRole('heading', {name: 'Import existing dataset records', exact: true}).isVisible());
        assert(!(await page.locator('#dataset-template-tools').isVisible()), 'Configure a dataset before offering template generation');
        await page.locator('[data-step="datasets"] [data-next-step="export"]').click();
        await check(() => state.activeStep === 'export', 'Export is reachable without templates');
        assert(await page.locator('#create-linked-dataset').isDisabled(), 'No-template state must disable generation');
        await step('project');
        await page.locator('#package-folder-import').setInputFiles(seed);
        await page.locator('#import-package-folder-button').click();
        await page.waitForFunction(() => state.participants.length === 20 && state.datasets[0].fileGroups.length === 2);
        await step('devices');
        await page.locator('[data-step="devices"] [data-next-step="datasets"]').click();
        await check(() => state.activeStep === 'datasets', 'Devices leads directly to Datasets');
        await check(() => buildDatasetDraft()[0].dataset_file[0].dataset_file_names[0] === 'data/datasets/P001_light.csv',
          'Imported recording paths survive export');
        await page.locator('#dataset-template-name').fill('Light and activity');
        const templateFile = await download('#save-dataset-template', 'template.json');
        const portableTemplate = JSON.parse(await fs.readFile(templateFile, 'utf8'));
        assert.equal(portableTemplate.builder_template_version, '1.0.0');
        assert.equal(portableTemplate.dataset.studyId, '');
        assert(portableTemplate.dataset.fileGroups.every(group => !group.files.length));
        await check(() => state.datasetTemplates.length === 1, 'Save a configured dataset as a template');
        for (let i = 2; i <= 20; i++) await page.locator(`#dataset-template-participants input[value="P${String(i).padStart(3, '0')}"]`).check();
        await page.locator('#create-linked-dataset').click();
        await check(() => state.datasets.length === 20 && state.datasets.every(d => d.fileGroups.length === 2), '20 datasets / 40 file groups');
        await check(() => state.datasets.slice(1).every(d => !d.datasetId && d.fileGroups.every(g => !g.files.length)), 'Participant filenames and dataset IDs are not copied');
        await page.locator('#dataset-template-tools').screenshot({path: path.join(output, `${name}-create-datasets.png`)});

        // Fill the participant-specific values through the same file picker users use.
        for (let i = 2; i <= 20; i++) {
          await page.locator('#dataset-records-list .file-group-button').nth(i - 1).click();
          await page.locator('#dataset-id').fill(`DS${String(i).padStart(3, '0')}`);
          for (const [j, kind, csv] of [[0, 'light', lightCsv], [1, 'activity', activityCsv]]) {
            await page.locator('#file-groups-list .file-group-button').nth(j).click();
            await page.locator('#file-input').setInputFiles({name: `${kind}.csv`, mimeType: 'text/csv', buffer: Buffer.from(csv)});
            await page.waitForFunction(expected => activeGroup().files[0] === expected,
              `${kind}.csv`);
          }
        }
        await page.locator('#dataset-records-list .file-group-button').nth(1).click();
        await page.locator('#file-groups-list .file-group-button').first().click();
        assert.equal(await page.locator('#recording-paths').inputValue(), 'data/recordings/DS002/light.csv');
        await page.locator('#recording-paths').fill('../light.csv');
        await check(() => validateDatasetsForExport().some(issue => issue.message.includes('must be relative')),
          'Review warns about paths outside the package');
        await page.locator('#recording-paths').fill('files/P002/light.csv');
        await check(() => buildDatasetDraft()[1].dataset_file[0].dataset_file_names[0] === 'files/P002/light.csv',
          'Custom paths reach metadata export');
        await page.locator('#reset-recording-paths').click();
        assert.equal(await page.locator('#recording-paths').inputValue(), 'data/recordings/DS002/light.csv');
        await page.locator('#recording-paths').fill('files/P002/light.csv');
        await page.locator('#instructions').fill('P002 local override');
        await page.locator('#dataset-records-list .file-group-button').nth(2).click();
        await page.locator('#file-groups-list .remove-file-group').nth(1).click();
        await step('templates');
        const templateId = await page.evaluate(() => state.datasetTemplates[0].templateId);
        await page.locator('#template-editor-select').selectOption(templateId);
        await page.locator('#instructions').fill('Updated shared instructions');
        await page.locator('#dataset-template-name').fill('Unfinished new template name');
        await page.waitForFunction(() => JSON.parse(localStorage.getItem(DRAFT_STORAGE_KEY))?.template_draft?.fileGroups[0]?.instructions === 'Updated shared instructions');
        const backup = await download('#download-builder-project-header', 'project.json');
        await page.reload();
        await page.waitForFunction(() => state.activeStep === 'templates' && state.datasets.length === 20);
        await check(() => buildDatasetDraft()[1].dataset_file[0].dataset_file_names[0] === 'files/P002/light.csv',
          'Custom paths survive browser draft restoration');
        assert.equal(await page.locator('#instructions').inputValue(), 'Updated shared instructions');
        assert.equal(await page.locator('#template-editor-select').inputValue(), templateId);
        assert.equal(await page.locator('#dataset-template-name').inputValue(), 'Unfinished new template name');
        assert.equal(await page.locator('#file-groups-list .file-group-button').count(), 2);

        // Restore the portable backup in a fresh browser context, with no browser storage.
        const fresh = await browser.newContext({viewport, acceptDownloads: true});
        const restored = await fresh.newPage();
        restored.on('pageerror', error => errors.push(error.message));
        restored.on('dialog', dialog => dialog.accept());
        await restored.goto(url);
        await restored.locator('[data-step-link="project"]').click();
        await restored.locator('#builder-project-import').setInputFiles(backup);
        await restored.waitForFunction(() => state.activeStep === 'templates' && state.datasets.length === 20);
        assert.equal(await restored.evaluate(() => buildDatasetDraft()[1].dataset_file[0].dataset_file_names[0]),
          'files/P002/light.csv', 'Custom paths survive portable backup restoration');
        assert.equal(await restored.locator('#instructions').inputValue(), 'Updated shared instructions');
        assert.equal(await restored.locator('#template-editor-select').inputValue(), templateId);
        await restored.locator('[data-step-link="project"]').click();
        await restored.locator('#builder-project-import').setInputFiles({name: 'invalid-project.json', mimeType: 'application/json',
          buffer: Buffer.from(JSON.stringify({builder_project_version: '2.0.0', datasets: [{}], dataset_templates: []}))});
        await restored.waitForFunction(() => document.querySelector('#builder-project-import-status').textContent.includes('Could not restore'));
        assert.equal(await restored.evaluate(() => state.datasets.length), 20, 'Malformed backup leaves current work intact');
        await restored.locator('[data-step-link="datasets"]').click();
        await restored.locator('#manage-dataset-templates').click();
        assert.equal(await restored.locator('#instructions').inputValue(), 'Updated shared instructions');
        await fresh.close();

        await page.locator('#update-dataset-template').click();
        await check(() => state.datasets[0].fileGroups[0].instructions === 'Updated shared instructions'
          && state.datasets[1].fileGroups[0].instructions === 'P002 local override'
          && state.datasets[2].fileGroups.length === 1, 'Preserve overrides and exclusions on update');
        await step('datasets');
        await page.locator('#dataset-records-list .file-group-button').nth(2).click();
        await page.locator('#restore-template-group').click();
        await page.locator('#file-groups-list .file-group-button').nth(1).click();
        await page.locator('#file-input').setInputFiles({name: 'P003_activity.csv', mimeType: 'text/csv', buffer: Buffer.from(activityCsv)});
        await page.waitForFunction(() => activeGroup().files[0] === 'P003_activity.csv');
        await page.locator('#dataset-records-list .file-group-button').nth(3).click();
        await page.locator('#detach-dataset-template').click();
        await check(() => !state.datasets[3].templateId && state.datasets[3].fileGroups.every(g => !g.templateGroupId), 'Detach a dataset');
        await step('templates');
        await page.locator('#dataset-template-save-tools').screenshot({path: path.join(output, `${name}-save-template.png`)});
        await page.screenshot({path: path.join(output, `${name}-templates.png`), fullPage: true});
        await step('export');
        await check(() => !JSON.stringify(buildDatasetDraft()).match(/templateId|templateGroupId|excludedTemplateGroupIds/), 'Scientific metadata contain no builder template fields');
        const issues = await page.evaluate(() => validateDatasetsForExport());
        assert.deepEqual(issues, [], 'All participant-specific dataset metadata are complete');
        await download('#download-package-zip', 'package.zip');

        // Load only the template into a different project, without restoring a project backup.
        const reuseContext = await browser.newContext({viewport, acceptDownloads: true});
        const reusePage = await reuseContext.newPage();
        reusePage.on('pageerror', error => errors.push(error.stack));
        reusePage.on('dialog', dialog => dialog.accept());
        await reusePage.goto(url);
        await reusePage.locator('[data-step-link="project"]').click();
        await reusePage.locator('#package-folder-import').setInputFiles(secondSeed);
        await reusePage.locator('#import-package-folder-button').click();
        await reusePage.waitForFunction(() => fields.studyInternalId.value === 'CURRENT-STUDY' && state.participants.length === 20);
        await reusePage.locator('[data-step-link="datasets"]').click();
        const projectBefore = await reusePage.evaluate(() => JSON.stringify({study: fields.studyInternalId.value,
          participants: state.participants, devices: state.devices, datasets: state.datasets}));
        await reusePage.locator('#dataset-template-import').setInputFiles(templateFile);
        await reusePage.waitForFunction(() => state.datasetTemplates.length === 1);
        assert.equal(await reusePage.evaluate(() => JSON.stringify({study: fields.studyInternalId.value,
          participants: state.participants, devices: state.devices, datasets: state.datasets})), projectBefore,
          'Template import must keep the current study, participants, devices and datasets');
        assert(await reusePage.evaluate(() => state.datasetTemplates[0].dataset.studyId === 'CURRENT-STUDY'));
        await reusePage.locator('#dataset-template-participants input[value="P002"]').check();
        await reusePage.locator('#create-linked-dataset').click();
        assert(await reusePage.evaluate(() => state.datasets.length === 2 && state.datasets[1].participantId === 'P002'
          && state.datasets[1].studyId === 'CURRENT-STUDY' && state.datasets[1].fileGroups.length === 2
          && state.datasets[1].fileGroups.every(group => !group.files.length)));
        const invalidTemplate = {name: 'Invalid', builder_template_version: '999.0.0'};
        await reusePage.locator('#dataset-template-import').setInputFiles({name: 'invalid.json', mimeType: 'application/json',
          buffer: Buffer.from(JSON.stringify(invalidTemplate))});
        await reusePage.waitForFunction(() => document.querySelector('#dataset-template-import-status').textContent.includes('Could not load'));
        assert(await reusePage.evaluate(() => state.datasetTemplates.length === 1 && state.datasets.length === 2));
        await reusePage.locator('#dataset-template-import').setInputFiles(templateFile);
        await reusePage.waitForFunction(() => state.datasetTemplates.length === 2);
        assert(await reusePage.evaluate(() => state.datasetTemplates[1].name === 'Light and activity (2)'
          && state.datasetTemplates[0].templateId !== state.datasetTemplates[1].templateId && state.datasets.length === 2));
        await reusePage.locator('#dataset-template-tools').screenshot({path: path.join(output, `${name}-loaded-template.png`)});
        await reuseContext.close();

        // A global template deletion must differ from a participant exclusion.
        await step('templates');
        await page.locator('#file-groups-list .remove-file-group').nth(1).click();
        await page.locator('#update-dataset-template').click();
        await check(() => state.datasetTemplates[0].dataset.fileGroups.length === 1
          && state.datasets.every((d, i) => d.fileGroups.length === (i === 3 ? 2 : 1)),
          'Template group deletion propagates while detached records remain unchanged');

        // Templates remain optional and also support records with no recordings.
        const metadataContext = await browser.newContext({viewport});
        const metadataPage = await metadataContext.newPage();
        metadataPage.on('pageerror', error => errors.push(error.stack));
        metadataPage.on('dialog', dialog => dialog.accept());
        await metadataPage.goto(url);
        await metadataPage.locator('[data-step-link="datasets"]').click();
        await metadataPage.locator('#dataset-id').fill('Metadata-example');
        await metadataPage.locator('#include-recordings').uncheck();
        await metadataPage.locator('#dataset-template-name').fill('Metadata only');
        await metadataPage.locator('#save-dataset-template').click();
        await metadataPage.waitForFunction(() => JSON.parse(localStorage.getItem(DRAFT_STORAGE_KEY))?.dataset_templates?.length === 1);
        await metadataPage.locator('#manage-dataset-templates').click();
        await metadataPage.waitForFunction(() => JSON.parse(localStorage.getItem(DRAFT_STORAGE_KEY))?.active_step === 'templates');
        await metadataPage.reload();
        await metadataPage.waitForFunction(() => state.datasetTemplates.length === 1 && state.activeStep === 'templates');
        assert.equal(await metadataPage.locator('#template-editor-select option:checked').textContent(), 'Metadata only');
        await metadataPage.locator('[data-step-link="datasets"]').click();
        await metadataPage.locator('#dataset-template-select').selectOption({label: 'Metadata only'});
        await metadataPage.locator('#create-linked-dataset').click();
        assert(await metadataPage.evaluate(() => state.datasets.length === 2
          && state.datasets[0].datasetId === 'Metadata-example'
          && state.datasets.every(d => d.includeRecordings === false && !d.participantId)
          && buildDatasetDraft().every(d => !Object.hasOwn(d, 'dataset_file'))));
        await metadataContext.close();
        assert.deepEqual(errors, [], 'No browser script errors');
        results.push({viewport: name, status: 'pass', datasets: 20, file_groups: 40});
        console.log(`${name}: template generation, file selection, update, overrides, exclusions, restore, detach, reload, portable backup and ZIP export passed`);
      } catch (error) {
        await fs.writeFile(path.join(output, `${name}-failure-state.json`), await page.evaluate(() => JSON.stringify(state, (key, value) => value === undefined ? '__undefined__' : value, 2)));
        await page.screenshot({path: path.join(output, `${name}-failure.png`), fullPage: true});
        console.error('Browser errors:', errors);
        throw error;
      } finally { await context.close(); }
    }
    await fs.writeFile(path.join(output, 'browser-results.json'), JSON.stringify(results, null, 2));
    console.log(`Artifacts: ${output}`);
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
