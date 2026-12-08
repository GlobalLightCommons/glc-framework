// Run from builder/: node tests/temporal.browser.js (requires Playwright).
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const http = require('node:http');
const os = require('node:os');
const {chromium} = require('playwright');
(async () => {
  const root=path.resolve(__dirname,'..');
  const output=process.env.TEMPORAL_TEST_OUTPUT || await fs.mkdtemp(path.join(os.tmpdir(),'glc-temporal-'));
  await fs.mkdir(output,{recursive:true});
  const server=http.createServer(async(req,res)=>{try {const name=path.resolve(root,'.'+decodeURIComponent(new URL(req.url,'http://localhost').pathname==='/' ? '/index.html' : new URL(req.url,'http://localhost').pathname)); if(!name.startsWith(root+path.sep))throw Error();res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.json':'application/json','.css':'text/css'})[path.extname(name)]||'application/octet-stream');res.end(await fs.readFile(name));}catch{res.writeHead(404).end();}});
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  let browser;
  try {
    browser=await chromium.launch({headless:true,...(process.env.CHROME_EXECUTABLE?{executablePath:process.env.CHROME_EXECUTABLE}:{})});
    for (const [name,viewport] of [['desktop',{width:1440,height:1000}],['mobile',{width:390,height:844}]]) {
      const context=await browser.newContext({viewport,acceptDownloads:true});const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(String(e)));page.on('console',m=>{if(m.type()==='warning')console.log(m.text());});page.on('dialog',d=>d.accept());
      await page.goto(`http://127.0.0.1:${server.address().port}/index.html`);
      await page.waitForFunction(()=>state.entitySchemas.dataset);
      await page.locator('[data-step-link="project"]').click();
      await page.locator('#package-folder-import').setInputFiles(path.resolve(root,'../validator/tests/fixtures/schema-4.0.0/pass'));
      await page.locator('#import-package-folder-button').click();
      await page.waitForFunction(()=>fields.schemaVersion.value==='4.0.0' && state.datasets[0].fileGroups[0].columns.includes('wake_time'));
      await page.locator('[data-step-link="datasets"]').click();
      assert(await page.locator('#temporal-defaults').isVisible());
      assert(!(await page.locator('#dataset-timezone').isVisible()));
      assert.equal(await page.locator('.type-select[data-column="bedtime"]').inputValue(),'time');
      const row=column=>page.locator('.variable-row').filter({has:page.locator(`.type-select[data-column="${column}"]`)});
      assert.equal(await row('wake_time').locator('.temporal-date').inputValue(),'wake_date');
      await page.locator('#temporal-defaults').screenshot({path:path.join(output,`${name}-defaults.png`)});
      await row('wake_time').locator('.temporal-variable-panel').screenshot({path:path.join(output,`${name}-paired-time.png`)});
      await page.locator('#common-timezone').fill('UTC');
      await page.locator('#common-timezone').press('Tab');
      assert.equal(await row('wake_time').locator('.temporal-zone').inputValue(),'America/New_York');
      await row('bedtime').locator('.temporal-apply').check();
      await page.locator('#apply-temporal-defaults').click();
      assert.equal(await row('bedtime').locator('.temporal-zone').inputValue(),'UTC');
      assert.equal(await row('wake_time').locator('.temporal-zone').inputValue(),'America/New_York');
      await row('bedtime').locator('.temporal-zone').fill('Europe/Berlin');await row('bedtime').locator('.temporal-zone').press('Tab');
      await row('wake_time').locator('.temporal-standalone').selectOption('true');
      assert(!(await row('wake_time').locator('.temporal-date').isVisible()));
      await row('wake_time').locator('.temporal-standalone').selectOption('false');
      assert(await page.evaluate(()=>validateDatasetsForExport().some(i=>i.message.includes('select a date variable'))));
      await row('wake_time').locator('.temporal-date').selectOption('wake_date');
      const original=await page.evaluate(()=>buildDatasetDraft());
      assert(!('dataset_timezone' in original[0]));assert(!('dataset_file_timezone' in original[0].dataset_file[0]));
      assert.deepEqual(original[0].dataset_file[0].dataset_file_datetime,{dataset_file_datetime_source:'column',dataset_file_datetime_date:'timestamp'});
      await page.evaluate(()=>restoreBuilderProject(JSON.parse(JSON.stringify(buildBuilderProject()))));
      assert.deepEqual(await page.evaluate(()=>buildDatasetDraft()),original);
      await page.locator('#datetime-source').selectOption('collection');
      await page.locator('#collection-type').selectOption('date');
      await page.locator('#collection-datetime').fill('2026-12-01');
      await page.locator('#datetime-dateformat').fill('YYYY-MM-DD');await page.locator('#datetime-dateformat').press('Tab');
      const fixed=await page.evaluate(()=>buildDatasetDraft()[0].dataset_file[0].dataset_file_datetime);
      assert.equal(fixed.dataset_file_datetime_type,'date');assert(!('dataset_file_datetime_timezone' in fixed));assert(!('dataset_file_datetime_time' in fixed));
      await page.locator('#datetime-source').selectOption('column');
      await page.locator('[data-step-link="export"]').click();
      const pending=page.waitForEvent('download');await page.locator('#download-package-zip').click();const zip=await pending;await zip.saveAs(path.join(output,`${name}-package.zip`));
      // Reload includes saved variable settings and defaults.
      await page.waitForFunction(() => {const saved=readBrowserDraft();return saved?.schema_version==='4.0.0' && saved?.active_step==='export';});
      await page.reload();await page.waitForFunction(()=>fields.schemaVersion.value==='4.0.0');
      assert.deepEqual(await page.evaluate(()=>buildDatasetDraft()),original);
      // Legacy migration: selected 4.0 target upgrades old metadata without altering the input.
      const legacy=JSON.parse(await fs.readFile(path.resolve(root,'../validator/tests/fixtures/schema-3.2.0/pass/data/datasets.json'),'utf8'))[0];
      const migrated=await page.evaluate(data=>{populateDatasetFromSchema(data);return {data:buildDatasetDraft()[0],backup:state.datasets[0].temporalImportOriginal};},legacy);
      assert.deepEqual(migrated.backup,legacy);
      assert.equal(migrated.data.dataset_file[0].dataset_file_variables[0].dataset_file_variables_type,'datetime');
      assert.equal(migrated.data.dataset_file[0].dataset_file_variables[0].dataset_file_variables_timezone,'Europe/Berlin');
      assert.deepEqual(errors,[]);
      await page.screenshot({path:path.join(output,`${name}.png`),fullPage:true});
      await context.close();console.log(`${name}: temporal controls, defaults, pairing, fixed collection, migration, backup, reload and ZIP passed`);
    }
  } finally {if(browser)await browser.close();await new Promise(resolve=>server.close(resolve));}
  console.log(output);
})().catch(error=>{console.error(error);process.exit(1);});
