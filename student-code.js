(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./vendor/acorn/acorn.js"));
  else root.JSIKCodeAnalysis = factory(root.acorn);
})(typeof globalThis !== "undefined" ? globalThis : this, function (acorn) {
  "use strict";
  function parse(code) {
    if (!acorn) throw new Error("JavaScript-parser is niet beschikbaar.");
    return acorn.parse(String(code || ""), { ecmaVersion: "latest", locations: true, strict: true, allowAwaitOutsideFunction: true, allowReturnOutsideFunction: true });
  }
  function findConsoleAssignment(node) {
    if (!node || typeof node !== "object") return null;
    if (node.type === "AssignmentExpression" && node.left.type === "MemberExpression" && !node.left.computed && node.left.object.type === "Identifier" && node.left.object.name === "console" && node.left.property.name === "log") return node;
    for (const key of Object.keys(node)) {
      const value = node[key];
      if (Array.isArray(value)) { for (const child of value) { const found = findConsoleAssignment(child); if (found) return found; } }
      else if (value && typeof value === "object") { const found = findConsoleAssignment(value); if (found) return found; }
    }
    return null;
  }
  function syntaxCheck(code) {
    const source = String(code || "");
    try {
      const assignment = acorn ? findConsoleAssignment(parse(source)) : null;
      if (assignment) return { ok: false, details: { message: "Je probeert console.log te veranderen.", lineNumber: assignment.loc.start.line, columnNumber: assignment.loc.start.column + 1, lineText: source.split(/\r\n|\r|\n/)[assignment.loc.start.line - 1], issueId: "console_assignment", tip: 'Gebruik console.log("tekst"); en niet console.log = ...' } };
      // The browser's compiler is authoritative for its supported syntax.
      new Function('"use strict"; return (async function(){\n' + source + '\n})();');
      return { ok: true, details: null };
    } catch (error) {
      if (!error.loc) {
        if (error instanceof SyntaxError) return { ok: false, details: { message: error.message, lineNumber: null, columnNumber: null, lineText: "" } };
        return { ok: true, details: null };
      }
      const lineNumber = error.loc.line, columnNumber = error.loc.column + 1;
      const lineText = source.split(/\r\n|\r|\n/)[lineNumber - 1] || "";
      const before = source.slice(0, error.pos);
      let issueId = "unexpected_token", tip = "Controleer komma's, quotes, haakjes en accolades.";
      if (/has already been declared/.test(error.message)) { issueId = "duplicate_identifier"; tip = "Kies een andere naam of pas de waarde van je bestaande variabele aan."; }
      else if (/Unterminated string|Unterminated template/.test(error.message)) { issueId = "unclosed_string"; tip = "Sluit de tekst af met hetzelfde aanhalingsteken waarmee je begon."; }
      else if (/(?:\b(?:var|let|const)\s+[\w$]+\s*=|=)\s*$/.test(before) && /^[;,}\]]/.test(source.slice(error.pos))) { issueId = "missing_initializer"; tip = "Vul een waarde of berekening in na het gelijkteken."; }
      else if (error.pos === source.length || /Unterminated/.test(error.message)) { issueId = "missing_parenthesis"; tip = "Controleer of haakjes, accolades en quotes zijn afgesloten."; }
      else if (/\belse\b/.test(lineText) || /\bif\s*(?:\(|$)/.test(lineText)) { issueId = "malformed_conditional"; tip = "Controleer de voorwaarde tussen ( en ) en de blokken van if en else."; }
      return { ok: false, details: { message: error.message, lineNumber, columnNumber, lineText, issueId, tip } };
    }
  }
  return { parse, syntaxCheck };
});
