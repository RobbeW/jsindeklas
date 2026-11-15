# Three levels of syntax feedback

The same syntax detector runs at every level. The level changes the help a pupil
sees, not whether the program is accepted. This design covers syntax diagnostics
and existing pre-execution code-usage checks; it does not change runtime errors,
scenario coverage, scores, or expected-output disclosure.

## Levels

| Student context | Level | Location | Explanation and help |
| --- | --- | --- | --- |
| Exercises in class — ALL THE WAY | Full | Detected source line and column, relevant code excerpt | Specific problem, why it prevents execution, a concrete next step; a short unrelated syntax example when useful |
| Test — Limited | Hint | Detected source line only | A focused check question or reminder for the diagnosed construct; pupil identifies the exact correction |
| Exam — Minimal | Reminder | Detected source line only | One short reminder for the broader construct; no checklist, repair instruction or example |

Line numbers remain useful in all three contexts. The test-to-exam difference is
deliberately small: remove the focused question rather than also removing the
pupil's location cue. A reported line is where the parser detected the problem;
the cause may be on the preceding line. Never invent a line or column when no
reliable source location exists.

Raw parser messages may be available under optional technical details in Full.
They are absent from Hint and Reminder because they can disclose the precise
problem and its position. Full never automatically rewrites or completes code.

## Example: missing value

For `var bedrag = ;` on source line 7:

**Full**

> Waarde na het gelijkteken ontbreekt.
> Regel 7, kolom 14: `var bedrag = ;`
> Na `=` verwacht JavaScript een waarde of berekening. Vul die in vóór de puntkomma.
> Voorbeeld van de vorm: `var leeftijd = 12;`

**Hint**

> Syntaxfout gedetecteerd bij regel 7.
> Denk eraan: als je een variabele aanmaakt, geef je die een naam én een waarde of berekening.
> Controleer of je alles hebt ingevuld.

**Reminder**

> Syntaxfout gedetecteerd bij regel 7.
> Controleer het aanmaken van jouw variabele.

At every level, add the neutral status: “Je code is nog niet uitgevoerd; de
testcases zijn nog niet gestart.” Avoid marking unrun testcases as failed.

## Message families

| Diagnosed issue | Full | Hint | Reminder |
| --- | --- | --- | --- |
| Unclosed string | “Je tekst is niet afgesloten. Sluit af met hetzelfde aanhalingsteken waarmee je begon.” | “Controleer je tekst: passen het openings- en sluitingsteken bij elkaar?” | “Controleer hoe je jouw tekst hebt geschreven.” |
| Unbalanced delimiters | “Controleer welke haakjes of accolades nog niet afgesloten zijn.” Show the detected source position; name a particular missing delimiter only when known. | “Denk eraan: haakjes en accolades komen in paren. Controleer de opening en afsluiting.” | “Controleer je haakjes en accolades.” |
| Malformed selection | Explain the diagnosed `if`/`else` structure and show a small unrelated valid example. | “Controleer wat er tussen ( ) staat en waar je { } staan. Staat je else op de juiste plaats?” | “Controleer hoe je if en else hebt geschreven.” |
| Assignment to console.log | “Je verandert console.log in plaats van het commando aan te roepen. Gebruik bijvoorbeeld console.log(\"Hallo\");” | “Denk eraan: console.log is een commando dat je aanroept. Controleer hoe je dat schrijft.” | “Controleer hoe je console.log gebruikt.” |
| Duplicate declaration | Explain that the name is already declared; suggest a different name or updating the existing variable. | “Controleer of je dezelfde variabele twee keer aanmaakt.” | “Controleer het aanmaken van je variabelen.” |
| Unknown syntax issue | Show the reliable source location, original message and a general syntax checklist; do not claim a particular cause. | “Controleer rond deze regel je haakjes, aanhalingstekens en het einde van elke regel.” | “Controleer hoe je de code rond deze regel hebt geschreven.” |

Examples and suggested code use the class convention `var`. Feedback does not
recommend `let` or `const`. A missing semicolon that JavaScript accepts remains a
style observation rather than an execution-blocking syntax error.

Student-facing messages use concrete Dutch suitable for ages 12–14. Prefer
“het aanmaken van jouw variabele” over “de opbouw van je toekenning”, and
“hoe je if en else hebt geschreven” over “de structuur van je selectie”.
Reduce the amount of help between levels while keeping the language equally clear.

## Platform behaviour

- The current dialog and retained Feedback tab remain available at each level.
- The console, dialog, Feedback tab, accessible descriptions, saved student-facing
  snapshots and downloaded PDF must use the same filtered diagnostic. Hiding a
  field only in the dialog is insufficient.
- Code excerpts, exact issue titles, columns and raw messages do not reappear in
  Hint or Reminder through another surface.
- Show the first reliably diagnosed syntax issue. Run the detector again after
  the pupil edits and executes. Previous feedback stays marked as outdated.
- Do not progressively unlock stronger hints after repeated attempts during a
  test or exam. The configured level stays consistent throughout the attempt.
- Technical platform failures (loading, storage, timer or PDF errors) keep clear
  recovery instructions; instructional restrictions do not hide recovery steps.

## Configuration

Implemented defaults:

- Practice without an assessment: `full`.
- Assessment manifest `kind: "test"`: `hint`.
- Assessment manifest `kind: "exam"`: `minimal`.

An optional teacher-authored `syntaxFeedbackLevel` can explicitly select `full`,
`hint` or `minimal`. Resolve it from trusted application configuration rather
than a pupil-facing selector or query parameter, and retain the effective level
with an assessment attempt. Unsupported configuration values must produce a
clear configuration error rather than silently enabling full help.

Keep this independent from `revealExpectedOnFail`. In particular, the previously
chosen expected/actual scenario comparison for toets_3 can coexist with Hint
syntax support. Changing syntax help does not reverse that choice.

Implementation should derive all three views from one internal diagnostic and
central message catalogue. Full detector data must not be passed unfiltered to
student-facing rendering or exports in restricted modes.

## Acceptance checks for implementation

1. The same invalid snippet is rejected at all three levels; valid snippets are
   unaffected. Only the displayed help changes.
2. Missing value, unclosed string, malformed selection, delimiter problems,
   console assignment and duplicate-declaration fixtures have distinct messages
   at each level. Unknown errors have a conservative fallback.
3. Hint and Reminder retain a reliable detected line but expose no column, copied
   source excerpt, raw parser message, exact fix or solved example anywhere in
   the student UI or exported PDF.
4. Both restricted levels are clearly less specific than Full; Reminder is only
   modestly more restricted than Hint.
5. Practice, test and exam defaults resolve correctly. A resumed attempt retains
   its level; pupil query parameters cannot upgrade the rendered help.
6. Syntax failure reports that execution and tests did not start. Keyboard,
   mobile, dark-mode and stale-feedback behaviour remain intact.

Implemented in `syntax-feedback.js` and the shared platform. Existing attempts
without a recorded level adopt the configured default once when resumed; their
stored syntax diagnostics are filtered while their code and deadline stay intact.
If browser storage is full, the same filtered state remains available in the tab
with the existing storage warning and PDF recovery route.
