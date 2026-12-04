'use strict';
// Advisory scenario runner for the offline grader. Started by grading/scenarios.py with the
// Node permission model (no file writes, network, child processes or workers) and a hard
// process timeout. Reads {jobs:[{id, code, variables}]} on stdin; writes results to stdout.
// Pupil code runs in a fresh vm context per scenario with only console.log available.
const vm = require('vm');
const scenario = require('../../scenario-code.js');
const analysis = require('../../student-code.js');

const TIMEOUT_MS = 500;
const MAX_LINES = 200;

function runOne(job) {
  let program, source = job.code;
  try {
    const check = analysis.syntaxCheck(source);
    // A // comment that the PDF wrapped leaves words on a line of their own; the caller then sends
    // the code with those lines rejoined, used only when the printed code is not valid JavaScript.
    if (!check.ok && typeof job.fallback === 'string' && analysis.syntaxCheck(job.fallback).ok) source = job.fallback;
    else if (!check.ok) return { id: job.id, status: 'syntax', error: (check.details && check.details.message) || 'Syntaxisfout' };
    // Add the pinned input lines the pupil removed (top-level declarations only, via the AST).
    const ast = analysis.parse(source);
    const declared = new Set(ast.body.filter(n => n.type === 'VariableDeclaration')
      .flatMap(n => n.declarations).filter(d => d.id.type === 'Identifier').map(d => d.id.name));
    const missing = (job.inputs || []).filter(item => !declared.has(item.name) && item.name in job.variables);
    const code = missing.map(item => item.line).concat([source]).join('\n');
    program = scenario.replaceVariables(code, job.variables);
  } catch (error) {
    return { id: job.id, status: 'setup', error: String(error && error.message || error) };
  }
  // Build console inside the new realm: no host object or function is reachable from pupil code,
  // and string code generation (Function/eval) is disabled in that realm.
  const context = vm.createContext(vm.constants.DONT_CONTEXTIFY, { codeGeneration: { strings: false, wasm: false } });
  vm.runInContext(`(() => {
    const out = [];
    const show = value => typeof value === 'string' ? value : String(value);
    const log = function () { if (out.length < ${MAX_LINES}) out.push(Array.prototype.map.call(arguments, show).join(' ')); };
    Object.defineProperty(globalThis, 'console', { value: Object.freeze({ log }), enumerable: false });
    Object.defineProperty(globalThis, '__jsikOutput', { value: () => out.join('\\n'), enumerable: false });
    // Same rounding helper as the platform (library.js window.round), defined inside the realm.
    const round = function (value, decimals = 0) {
      const num = Number(value);
      if (isNaN(num)) return NaN;
      decimals = Math.max(0, Math.min(10, Number(decimals) || 0));
      const factor = Math.pow(10, decimals);
      return Math.round(num * factor) / factor;
    };
    Object.defineProperty(globalThis, 'round', { value: Object.freeze(round), enumerable: false });
  })();`, context);
  const output = () => { try { return String(vm.runInContext('__jsikOutput()', context, { timeout: 100 })); } catch (e) { return ''; } };
  try {
    new vm.Script('"use strict";\n' + program).runInContext(context, { timeout: TIMEOUT_MS });
    return { id: job.id, status: 'ok', stdout: output() };
  } catch (error) {
    const timeout = error && error.code === 'ERR_SCRIPT_EXECUTION_TIMEOUT';
    let message = 'Fout tijdens uitvoeren';
    try { message = String(error && error.message); } catch (e) { /* hostile error object */ }
    return { id: job.id, status: timeout ? 'timeout' : 'runtime', stdout: output(), error: message };
  }
}

let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', chunk => { input += chunk; });
process.stdin.on('end', () => {
  const { jobs } = JSON.parse(input);
  const results = jobs.map(job => {
    const result = runOne(job);
    return result.status !== 'syntax' && typeof job.fallback === 'string' && !analysis.syntaxCheck(job.code).ok
      ? { ...result, fallback: true } : result;
  });
  process.stdout.write(JSON.stringify({ results }));
});
