/* JavaScript in de Klas: launch mark (code braces). Robbe Wulgaert, AI in de Klas, robbewulgaert.be
 *
 * Load as a plain (non-deferred) script directly after <body>, with launch.css in <head>,
 * so the panel is in the first paint and no page content flashes before it.
 * Shows once per tab session, never in a hidden tab and never during an evaluation.
 * Any key, pointer press, drag or drop skips it at once. It never delays loading or input:
 * the page keeps parsing and loading behind it.
 *
 * Optional attributes on the script tag: data-launch-title, data-launch-caption,
 * data-launch-lang-key (localStorage key of a runtime NL/EN choice).
 */
(function () {
  "use strict";

  var STORAGE_KEY = "jsik-launch-seen";
  var HOLD_MS = 1300;   // last shape lands at ~1040 ms
  var LEAVE_MS = 240;

  var doc = document;
  var body = doc.body;
  var script = doc.currentScript;
  if (!body || doc.visibilityState === "hidden") return;

  try {
    var params = new URLSearchParams(window.location.search);
    if (params.has("assessment") || /^(1|true|ja|yes|on)$/i.test(params.get("testMode") || "")) return;
  } catch (error) { /* no URL support: carry on */ }

  try {
    if (window.sessionStorage.getItem(STORAGE_KEY)) return;
    window.sessionStorage.setItem(STORAGE_KEY, "1");
  } catch (error) {
    return; // storage blocked: skip rather than replay on every page
  }

  // Page language; pages with a runtime NL/EN toggle name its storage key in data-launch-lang-key.
  var language = doc.documentElement.lang || "";
  var languageKey = script && script.getAttribute("data-launch-lang-key");
  if (languageKey) {
    try {
      language = new URLSearchParams(window.location.search).get("lang") ||
        window.localStorage.getItem(languageKey) || language;
    } catch (error) { /* keep the document language */ }
  }
  var english = /^en\b/i.test(language);
  var title = (script && script.getAttribute("data-launch-title")) ||
    (english ? "JavaScript in the Classroom" : "JavaScript in de Klas");
  var caption = (script && script.getAttribute("data-launch-caption")) ||
    (english ? "Write, run and test code" : "Code schrijven, uitvoeren en testen");

  var panel = doc.createElement("div");
  panel.className = "jsik-launch";
  panel.setAttribute("aria-hidden", "true");
  panel.innerHTML =
    '<div class="jsik-launch__content">' +
      '<svg class="jsik-launch__mark" viewBox="0 0 120 80" focusable="false">' +
        '<path class="jsik-launch__brace jsik-launch__brace--open" d="M30 10C22 10 21 14 21 22V32C21 37 18 40 12 40C18 40 21 43 21 48V58C21 66 22 70 30 70"/>' +
        '<path class="jsik-launch__brace jsik-launch__brace--close" d="M90 10C98 10 99 14 99 22V32C99 37 102 40 108 40C102 40 99 43 99 48V58C99 66 98 70 90 70"/>' +
        '<rect class="jsik-launch__line jsik-launch__line--1" x="40" y="27" width="40" height="7" rx="3.5"/>' +
        '<rect class="jsik-launch__line jsik-launch__line--2" x="40" y="46" width="24" height="7" rx="3.5"/>' +
        '<rect class="jsik-launch__caret" x="70" y="42" width="5" height="15" rx="2.5"/>' +
      '</svg>' +
      '<p class="jsik-launch__title"></p>' +
      '<p class="jsik-launch__caption"></p>' +
    '</div>';
  panel.querySelector(".jsik-launch__title").textContent = title;
  panel.querySelector(".jsik-launch__caption").textContent = caption;
  body.appendChild(panel);

  // Keep everything behind the panel inert, including elements the parser adds later.
  var inerted = [];
  function makeInert(node) {
    if (node === panel || node.nodeType !== 1 || node.tagName === "SCRIPT" || node.inert) return;
    node.inert = true;
    inerted.push(node);
  }
  Array.prototype.forEach.call(body.children, makeInert);
  var observer = new MutationObserver(function (records) {
    records.forEach(function (record) { Array.prototype.forEach.call(record.addedNodes, makeInert); });
  });
  observer.observe(body, { childList: true });

  var closed = false;
  var timer;
  var skipEvents = ["keydown", "pointerdown", "dragenter", "drop"];

  function close(passThrough) {
    if (closed) return;
    closed = true;
    window.clearTimeout(timer);
    observer.disconnect();
    skipEvents.forEach(function (type) { window.removeEventListener(type, onSkip, true); });
    doc.removeEventListener("visibilitychange", onVisibility);
    inerted.forEach(function (node) { node.inert = false; });
    // A pointer press keeps catching its own click during the fade; keys and drags pass through.
    if (passThrough) panel.classList.add("is-passthrough");
    panel.classList.add("is-leaving");
    window.setTimeout(function () { panel.remove(); }, LEAVE_MS + 40);
  }

  function onSkip(event) { close(event.type !== "pointerdown"); }
  function onVisibility() { if (doc.visibilityState === "hidden") close(true); }

  skipEvents.forEach(function (type) { window.addEventListener(type, onSkip, true); });
  doc.addEventListener("visibilitychange", onVisibility);
  timer = window.setTimeout(function () { close(true); }, HOLD_MS);

  window.JSIKLaunch = { close: function () { close(true); } };
})();
