const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app.js', 'utf8');
function declaration(name) {
  const start = source.indexOf(`function ${name}(`);
  assert(start >= 0, `Missing ${name}`);
  return source.slice(start, source.indexOf('\nfunction ', start + 1));
}
const context = vm.createContext({state: {participants: [], characteristics: []}, fields: {schemaVersion: {value: "3.2.0"}}});
for (const name of ['isValidParticipantAge', 'participantFromSchema', 'buildParticipantsRows',
                    'isBlank', 'hasAnyValue', 'validationIssue', 'validateParticipantsForExport',
                    'csvEscape', 'rowsToCsv', 'buildParticipantsCsv']) {
  vm.runInContext(declaration(name), context);
}
const run = code => vm.runInContext(code, context);
for (const value of ['0', '35', '120', '26-30', '26 - 30', '56- 60', '35-35', '0-120', '65-inf', '0-inf', '120-inf']) {
  context.value = value;
  assert(run('isValidParticipantAge(value)'), value);
  run('state.participants = [participantFromSchema({participant_internal_id: "P001", participant_age: value})]');
  assert.equal(run('validateParticipantsForExport().length'), 0, value);
  const csvAge = run('buildParticipantsRows()[0].participant_age');
  assert.equal(String(csvAge), value);
  assert(!Number.isNaN(csvAge));
  // Draft serialization and metadata reimport retain ranges without midpoint conversion.
  context.imported = JSON.parse(JSON.stringify(run('buildParticipantsRows()[0]')));
  run('state.participants = [participantFromSchema(imported)]');
  assert.equal(String(run('buildParticipantsRows()[0].participant_age')), value);
}
for (const value of ['', '-1', '121', '35.5', '30-26', '65-121', '121-inf', 'inf', 'inf-65', '65-', '65+', '65-Inf', '26–30', '1e2']) {
  context.value = value;
  assert(!run('isValidParticipantAge(value)'), value);
  run('state.participants = [participantFromSchema({participant_internal_id: "P001", participant_age: value})]');
  assert(run('validateParticipantsForExport().some(issue => issue.message.includes("age"))'), value);
}
const age = JSON.parse(fs.readFileSync('schemas/3.2.0/participants.schema.json')).fields.find(f => f.name === 'participant_age');
assert(age.description.includes('inclusive'));
assert(age.description.includes('65-inf means age 65 or older'));
assert(source.includes('schemaHelpTitle(help.participant_age'));
assert(source.includes('placeholder="35, 26-30, or 65-inf"'));
// Render the actual controls and schema-driven hover/accessible help.
context.state.entitySchemas = {participants: {fields: [age]}};
context.state.participantHelp = {participant_age: age};
context.state.participants = [{id: 'P001', age: '65-inf', sex: '', gender: ''}];
context.participantsList = {innerHTML: '', rows: [], appendChild(row) {this.rows.push(row);}};
context.document = {createElement() {return {innerHTML: '', querySelectorAll() {return [];},
  querySelector() {return {addEventListener() {}};}};}};
vm.runInContext(source.slice(source.indexOf('function escapeHtml('), source.indexOf('\ninitializeTimeZoneOptions();')), context);
for (const name of ['formatSchemaType', 'schemaHelpTitle', 'helpMarker', 'renderParticipants']) {
  vm.runInContext(declaration(name), context);
}
run('renderParticipants()');
assert(context.participantsList.rows[0].innerHTML.includes('65-inf means age 65 or older'));
assert(context.participantsList.rows[0].innerHTML.includes('data-help-text='));
assert(context.participantsList.rows[0].innerHTML.includes('includes both 26 and 30'));
assert(run('buildParticipantsCsv()').includes('P001,65-inf,,'));
console.log('Exact ages, inclusive ranges, open upper bounds, import/export preservation and guidance passed.');
