const assert = require('assert');
const { syntaxCheck } = require('../student-code.js');
const { resolveLevel, present } = require('../syntax-feedback.js');
assert.strictEqual(resolveLevel(), 'full');
for (const [kind, level] of [['practice', 'full'], ['test', 'hint'], ['exam', 'minimal']]) assert.strictEqual(resolveLevel({ kind }), level);
for (const level of ['full', 'hint', 'minimal']) assert.strictEqual(resolveLevel({ kind: 'exam', syntaxFeedbackLevel: level }), level);
for (const config of [{ kind: 'unknown' }, { syntaxFeedbackLevel: undefined }, { kind: 'bad', syntaxFeedbackLevel: 'full' }, 'test']) assert.throws(() => resolveLevel(config), /Configuratiefout/);
assert.throws(() => present({}, '', 'bad'), /Configuratiefout/);
assert.strictEqual(present({}, '').level, 'full');
const fixtures = [
  ['missing_initializer', 'var bedrag = ;'], ['unclosed_string', 'var tekst = "niet af'],
  ['missing_parenthesis', 'if (x) { console.log(x);'], ['malformed_conditional', 'else { x(); }'],
  ['console_assignment', 'console.log = 3;'], ['duplicate_identifier', 'let x = 1; let x = 2;']
];
for (const [id, code] of fixtures) {
  const checked = syntaxCheck(code);
  assert.strictEqual(checked.ok, false);
  assert.strictEqual(checked.details.issueId, id);
  const details = { ...checked.details, message: 'SECRET', tip: 'SECRET', lineText: 'SECRET' };
  const full = present(details, code, 'full');
  assert.strictEqual(full.issueId, id);
  assert(full.example && !/\b(?:let|const)\b/.test(full.example));
  assert(full.jsMessage.includes('SECRET'));
  for (const level of ['hint', 'minimal']) {
    const result = present(details, 'SECRET', level);
    assert(!JSON.stringify(result).includes('SECRET'));
    assert.strictEqual(result.lineNumber, checked.details.lineNumber);
    assert.strictEqual(result.columnNumber, null);
    for (const field of ['codeLine', 'jsMessage', 'example']) assert.strictEqual(result[field], '');
    assert.strictEqual(result.issueId, 'generic');
    assert.strictEqual(result.issueTitle, 'Syntaxfout');
    assert(result.consoleMessage.includes(result.summary));
  }
}
assert.strictEqual(syntaxCheck('var getal = 12;').ok, true);
assert.strictEqual(present({ issueId: 'missing_loop_braces' }, '', 'full').issueId, 'missing_loop_braces');
assert.strictEqual(present({ issueId: 'unexpected_token' }, '', 'full').issueId, 'generic');
assert.strictEqual(present({ message: 'Unterminated string constant' }, '', 'full').issueId, 'unclosed_string');
const missing = present({ message: 'Unexpected token', columnNumber: 5 }, '', 'full');
assert.strictEqual(missing.lineNumber, null);
assert.strictEqual(missing.columnNumber, null);
assert(!present({}, '', 'minimal').tip.includes('deze regel'));
assert.strictEqual(present({ issueId: 'missing_initializer' }, '', 'minimal').tip, 'Controleer het aanmaken van jouw variabele.');
assert.strictEqual(present({ issueId: 'missing_initializer' }, '', 'hint').tip, 'Denk eraan: als je een variabele aanmaakt, geef je die een naam én een waarde of berekening. Controleer of je alles hebt ingevuld.');
console.log('syntax feedback tests passed');
