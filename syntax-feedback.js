(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.JSIKSyntaxFeedback = factory();
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  const levels = ['full', 'hint', 'minimal'];
  const summary = 'Je code is nog niet uitgevoerd; de testcases zijn nog niet gestart.';
  const catalogue = {
    missing_initializer: ['Waarde na het gelijkteken ontbreekt', 'Na = verwacht JavaScript een waarde of berekening. Vul die in vóór de puntkomma.', 'Denk eraan: als je een variabele aanmaakt, geef je die een naam én een waarde of berekening. Controleer of je alles hebt ingevuld.', 'Controleer het aanmaken van jouw variabele.', 'var leeftijd = 12;'],
    unclosed_string: ['Tekst is niet afgesloten', 'Je tekst is niet afgesloten. Sluit af met hetzelfde aanhalingsteken waarmee je begon.', 'Controleer je tekst: passen het openings- en sluitingsteken bij elkaar?', 'Controleer hoe je jouw tekst hebt geschreven.', 'var kleur = "blauw";'],
    missing_parenthesis: ['Haakjes of accolades zijn niet afgesloten', 'Controleer welke haakjes of accolades nog niet afgesloten zijn.', 'Denk eraan: haakjes en accolades komen in paren. Controleer de opening en afsluiting.', 'Controleer je haakjes en accolades.', 'var getal = (2 + 3);'],
    malformed_conditional: ['Fout in if of else', 'Controleer de voorwaarde tussen de haakjes en de blokken van if en else. Een else hoort direct na het bijbehorende if-blok.', 'Controleer wat er tussen ( ) staat en waar je { } staan. Staat je else op de juiste plaats?', 'Controleer hoe je if en else hebt geschreven.', 'var klaar = true; if (klaar) { var bericht = "ja"; } else { var bericht = "nee"; }'],
    console_assignment: ['console.log wordt verkeerd gebruikt', 'Je verandert console.log in plaats van het commando aan te roepen. Gebruik bijvoorbeeld console.log("Hallo");', 'Denk eraan: console.log is een commando dat je aanroept. Controleer hoe je dat schrijft.', 'Controleer hoe je console.log gebruikt.', 'var groet = "Hallo"; console.log(groet);'],
    duplicate_identifier: ['Variabelenaam wordt opnieuw gebruikt', 'Deze naam is al gebruikt om een variabele aan te maken. Kies een andere naam of verander de waarde van de bestaande variabele.', 'Controleer of je dezelfde variabele twee keer aanmaakt.', 'Controleer het aanmaken van je variabelen.', 'var score = 1; score = 2;'],
    missing_loop_braces: ['Lus zonder accolades', 'Zet de inhoud van elke for- of while-lus tussen { en }.', 'Controleer waar de inhoud van je lus begint en eindigt.', 'Controleer hoe je de lus hebt geschreven.', 'var teller = 0; while (teller < 2) { teller++; }'],
    generic: ['Syntaxfout', 'Lees de code rustig opnieuw en controleer haakjes, aanhalingstekens en leestekens.', 'Controleer rond deze regel je haakjes, aanhalingstekens en het einde van elke regel.', 'Controleer hoe je de code rond deze regel hebt geschreven.', '']
  };
  function resolveLevel(config) {
    if (config == null) return 'full';
    if (typeof config !== 'object' || Array.isArray(config)) throw new Error('Configuratiefout: ongeldige context voor syntaxfeedback.');
    if (Object.prototype.hasOwnProperty.call(config, 'syntaxFeedbackLevel')) {
      if (!levels.includes(config.syntaxFeedbackLevel)) throw new Error('Configuratiefout: ongeldig syntaxfeedbackniveau.');
      if (Object.prototype.hasOwnProperty.call(config, 'kind') && !['practice', 'test', 'exam'].includes(config.kind)) throw new Error('Configuratiefout: ongeldige context voor syntaxfeedback.');
      return config.syntaxFeedbackLevel;
    }
    if (!Object.prototype.hasOwnProperty.call(config, 'kind') || config.kind === 'practice') return 'full';
    if (config.kind === 'test') return 'hint';
    if (config.kind === 'exam') return 'minimal';
    throw new Error('Configuratiefout: ongeldige context voor syntaxfeedback.');
  }
  function classify(details) {
    if (details.issueId) return Object.prototype.hasOwnProperty.call(catalogue, details.issueId) ? details.issueId : 'generic';
    const message = typeof details.message === 'string' ? details.message : '';
    if (/has already been declared/i.test(message)) return 'duplicate_identifier';
    if (/unterminated (?:string|template)/i.test(message)) return 'unclosed_string';
    if (/missing \)|unexpected end of input/i.test(message)) return 'missing_parenthesis';
    if (/Je probeert console\.log te veranderen|Je gebruikt '=' na console\.log/i.test(message)) return 'console_assignment';
    if (/lus zonder accolades/i.test(message)) return 'missing_loop_braces';
    return 'generic';
  }
  function present(details, code, level) {
    if (level === undefined) level = 'full';
    if (!levels.includes(level)) throw new Error('Configuratiefout: ongeldig syntaxfeedbackniveau.');
    details = details && typeof details === 'object' ? details : {};
    const id = classify(details), item = catalogue[id], full = level === 'full';
    const line = Number.isSafeInteger(details.lineNumber) && details.lineNumber > 0 ? details.lineNumber : null;
    const column = full && line && Number.isSafeInteger(details.columnNumber) && details.columnNumber > 0 ? details.columnNumber : null;
    const sourceLines = typeof code === 'string' ? code.split(/\r\n|\r|\n/) : [];
    const codeLine = full && line && line <= sourceLines.length ? sourceLines[line - 1] : '';
    const result = { level, issueId: full ? id : 'generic', issueTitle: full ? item[0] : 'Syntaxfout', tip: item[full ? 1 : level === 'hint' ? 2 : 3], summary, lineNumber: line, columnNumber: column, codeLine, jsMessage: full && typeof details.message === 'string' ? details.message : '', example: full ? item[4] : '', consoleMessage: '' };
    if (!line && id === 'generic' && !full) result.tip = level === 'hint'
      ? 'Controleer je haakjes, aanhalingstekens en het einde van elke regel.'
      : 'Controleer hoe je jouw code hebt geschreven.';
    const lines = [result.issueTitle + '.', line ? 'Regel: ' + line + '.' : '', column ? 'Kolom: ' + column + '.' : '', result.tip, codeLine ? 'Code: ' + codeLine : '', result.jsMessage ? 'JavaScript meldt: ' + result.jsMessage : '', result.example ? 'Voorbeeld: ' + result.example : '', summary];
    result.consoleMessage = lines.filter(Boolean).join('\n');
    return result;
  }
  return { resolveLevel, present };
});
