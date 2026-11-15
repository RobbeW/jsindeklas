(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./student-code.js'));
  else root.JSIKScenarioCode = factory(root.JSIKCodeAnalysis);
})(typeof globalThis !== 'undefined' ? globalThis : this, function (analysis) {
  'use strict';
  function primitive(value) { return value === null || typeof value === 'string' || typeof value === 'boolean' || (typeof value === 'number' && Number.isFinite(value)); }
  function bindings(code, variables) {
    if (!variables || typeof variables !== 'object' || Array.isArray(variables) || !Object.keys(variables).length) throw new Error('Geen scenario-variabelen opgegeven.');
    const ast = analysis.parse(code), found = Object.create(null);
    for (const name of Object.keys(variables)) {
      if (!primitive(variables[name])) throw new Error(`Ongeldige waarde voor ${name}.`);
      const declarations = ast.body.filter(node => node.type === 'VariableDeclaration').flatMap(node => node.declarations).filter(node => node.id.type === 'Identifier' && node.id.name === name);
      if (declarations.length !== 1) throw new Error(`Declareer invoervariabele ${name} precies één keer op het hoogste niveau.`);
      if (!declarations[0].init) throw new Error(`Geef invoervariabele ${name} een beginwaarde.`);
      found[name] = declarations[0].init;
    }
    return found;
  }
  function replaceVariables(code, variables) {
    const found = bindings(code, variables);
    const changes = Object.keys(found).map(name => ({ ...found[name], value: JSON.stringify(variables[name]) })).sort((a, b) => b.start - a.start);
    return changes.reduce((source, item) => source.slice(0, item.start) + item.value + source.slice(item.end), code);
  }
  function checkCode(code, checks) {
    if (!checks || !checks.length) return;
    const ast = analysis.parse(code);
    for (const check of checks) {
      if (check.type !== 'strictEquality') throw new Error('Onbekende codecontrole.');
      let matched = false;
      function walk(node) {
        if (!node || typeof node !== 'object') return;
        if (node.type === 'BinaryExpression' && node.operator === '===') {
          const match = (a, b) => a.type === 'Identifier' && a.name === check.variable && b.type === 'Literal' && b.value === check.value;
          if (match(node.left, node.right) || match(node.right, node.left)) matched = true;
        }
        Object.values(node).forEach(value => Array.isArray(value) ? value.forEach(walk) : walk(value));
      }
      walk(ast);
      if (!matched) throw new Error(check.message || 'Controleer de strikte vergelijking.');
    }
  }
  return { primitive, bindings, replaceVariables, checkCode };
});
