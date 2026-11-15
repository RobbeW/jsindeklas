# Leerkrachtenhandleiding

Deze handleiding is bedoeld voor leerkrachten die een GitHub-fork van JavaScript in de Klas gebruiken en die via GitHub Pages nieuwe oefeningen willen toevoegen.

## Kernidee

Je hoeft geen lokale server op te zetten.
Je hoeft geen build-script uit te voeren.
Je werkt rechtstreeks via:

```text
https://jouw-gebruikersnaam.github.io/jouw-repo/tools/exercise-author.html
```

## Stappen

1. Fork de repository op GitHub.
2. Activeer GitHub Pages op je fork.
3. Open de oefeningmaker op je GitHub Pages-site.
4. Kies een bestaand hoofdstuk of maak een nieuw hoofdstuk aan.
5. Vul titel, oefennummer, startcode en testcases in.
6. Controleer de preview.
7. Voeg de oefening toe aan het ZIP-pakket.
8. Download het GitHub-upload-ZIP.
9. Pak het ZIP-bestand uit.
10. Upload de inhoud naar exact dezelfde mappen in je GitHub-fork.
11. Wacht tot GitHub Pages opnieuw gepubliceerd is.
12. Test daarna minstens een correcte en een foute oplossing.

## Wat de oefeningmaker oplevert

Voor een nieuwe oefening in hoofdstuk 2, bijvoorbeeld `ex14`, bevat het pakket typisch:

```text
content/chapters/ch02/chapter.json
content/chapters/ch02/ex14/exercise.json
content/chapters/ch02/ex14/starter.js
content/chapters/ch02/ex14/tests.json
UPLOAD_INSTRUCTIONS.md
```

Bij een nieuw hoofdstuk krijg je ook een aangepast `content/catalog.json`.

## Testcases

Een eenvoudige outputtest:

```json
[
  {
    "label": "Voorbeeld",
    "stdout": "Hallo wereld"
  }
]
```

Een testcase met `ask()`-invoer:

```json
[
  {
    "label": "Naam vragen",
    "inputs": ["Ada"],
    "stdout": "Hallo Ada"
  }
]
```

Een canvas-test:

```json
[
  {
    "label": "Vierkant",
    "canvas": {
      "lineCount": 4,
      "lineLengths": [50, 50, 50, 50],
      "closedShape": true
    }
  }
]
```

### Meerdere situaties en grenswaarden

Gebruik meerdere testcases om alle takken van een selectie te controleren. Test
bij een grenswaarde ook de waarde er net onder, exact op de grens en erboven.
Een enkele juiste uitvoer bewijst niet dat de selectie klopt.

Je kan de beginwaarden van benoemde invoervariabelen per testcase laten veranderen:

```js
// Laat bedrag en zijn naam staan; de controle probeert ook andere waarden.
var bedrag = 46;
// Schrijf hieronder je selectie.
```

```json
[
  {
    "label": "Onder de grens",
    "variables": { "bedrag": 46 },
    "explanation": "Vanaf 50 euro is verzending gratis.",
    "hint": "Controleer of je vergelijking de grenswaarde meeneemt.",
    "stdout": "Verzendkosten betalen."
  },
  {
    "label": "Exact op de grens",
    "variables": { "bedrag": 50 },
    "explanation": "Ook bij exact 50 euro is verzending gratis.",
    "hint": "Controleer de vergelijking met 50.",
    "stdout": "Gratis verzending."
  },
  {
    "label": "Boven de grens",
    "variables": { "bedrag": 51 },
    "explanation": "Vanaf 50 euro is verzending gratis.",
    "hint": "Controleer welke tak je code kiest.",
    "stdout": "Gratis verzending."
  }
]
```

De parser vervangt alleen de beginwaarde van de opgegeven `var`, `let` of
`const` op het hoogste niveau. Iedere invoervariabele moet precies één keer
met een beginwaarde gedeclareerd zijn. Tekst, commentaar en andere variabelen
blijven intact. Waarden zijn getallen, strings, booleans of `null`; `"0"` en
`0` zijn verschillende invoer. De eerste testcase volgt de gegeven beginsituatie.
Voor een bewust lege uitvoer gebruik je `"stdout": ""`.

Een expliciet vereiste strikte vergelijking kan aanvullend gecontroleerd worden:

```json
"codeChecks": [
  {
    "type": "strictEquality",
    "variable": "snelheid",
    "value": 0,
    "message": "Vergelijk snelheid met === en 0."
  }
]
```

Dit controleert een echte vergelijking in de code, geen tekst in een commentaar.
De oefeningmaker ondersteunt de bestaande invoervelden; de extra velden hierboven
kan je rechtstreeks in `tests.json` toevoegen.

### Feedback en toetsmodus

De feedback toont de uitgevoerde situaties en blijft beschikbaar op het tabblad
Feedback terwijl de leerling de code bekijkt. Bronregels bij syntaxfouten zijn
regels in de code; uitvoerregels horen bij de console-uitvoer.

`revealExpectedOnFail` in `evaluaties/assessments.json` bepaalt of een toets invoer,
verwachte uitvoer en eigen uitvoer toont. De launcher moet dezelfde instelling
gebruiken via `revealExpected`. Toets 3 toont deze details; de andere toetsen
behouden hun afgeschermde voorbeelden. Bij inhoudelijke wijzigingen krijgt een
toets een nieuwe `contentRevision`, zodat eerdere pogingen niet worden hergebruikt.

### Drie niveaus voor hulp bij syntaxfouten

Dezelfde foutcontrole geeft verschillende hoeveelheden uitleg:

| Context | Niveau | Wat de leerling ziet |
| --- | --- | --- |
| Oefenen in de les | `full` | Probleem, bronregel en kolom, uitleg, voorbeeld en optionele technische details |
| Toets (`kind: "test"`) | `hint` | Bronregel en een gerichte controlevraag of herinnering |
| Examen (`kind: "exam"`) | `minimal` | Bronregel en een korte herinnering, zoals “Controleer het aanmaken van jouw variabele.” |

Je kan in `evaluaties/assessments.json` per evaluatie een ander niveau vastleggen
met `"syntaxFeedbackLevel": "full"`, `"hint"` of `"minimal"`. Zonder dit veld
geldt het standaardniveau uit de tabel. Een onbekende waarde geeft een
configuratiefout. Het niveau wordt bij de poging bewaard en blijft bij hervatten
gelijk. Een leerling kan het niet veranderen via een URL-instelling.

De console, het feedbackvenster, de Feedback-tab en de PDF gebruiken dezelfde
uitleg. Bij `hint` en `minimal` ontbreken de kolom, het herhaalde codefragment,
de precieze foutdiagnose en de technische parsermelding. De gewone weergave van
de eigen code blijft beschikbaar. De instelling staat los van
`revealExpectedOnFail`, dat bepaalt welke testvoorbeelden zichtbaar zijn.

Syntaxfouten melden expliciet dat de code en de testcases nog niet gestart
zijn. Oude opgeslagen syntaxmeldingen worden bij hervatten gefilterd; de code
en eindtijd van de poging blijven behouden.

Getimede PDF's bewaren zelf geprinte leerlinguitvoer onder `Console-uitvoer`
en hulp van het platform onder `Platformfeedback`. Het hulpniveau wordt met
de export geregistreerd; een niet vastgelegd historisch niveau blijft onbekend.
Het beoordelingsvak van deze toetsen volgt de vier criteria Functioneel,
Leesbaar, Programmeerconcept en Wiskundeconcept. De uitleg na de beoordeling
blijft concreet en volledig, ongeacht het hulpniveau tijdens de toets.

Controleer lokale wijzigingen met:

```sh
node scripts/test-student-code.js
node scripts/test-syntax-feedback.js
node scripts/test-scenario-code.js
node scripts/validate-content-tests.js
node scripts/validate-evaluaties.js
node scripts/run-feedback-regression.js
node scripts/run-syntax-feedback-regression.js
node scripts/run-evaluatie-regression.js
```

De laatste drie controles vereisen Playwright en Chromium; stel indien nodig
`PLAYWRIGHT_PATH` in naar de geïnstalleerde Playwright-module.

## Manuele oefeningen

Gebruik `manual` voor open opdrachten zonder uniek juist antwoord. In dat geval wordt geen `tests.json` meegestuurd en rekent de app de oefening niet automatisch juist of fout.

## Publicatie-opmerking

De app leest de oefenbestanden rechtstreeks uit:

```text
content/catalog.json
content/chapters/chXX/chapter.json
content/chapters/chXX/exNN/exercise.json
content/chapters/chXX/exNN/starter.js
content/chapters/chXX/exNN/tests.json
```

Daarom is GitHub Pages voldoende. Open de app niet via `file://`.

## Copyright en bronvermelding

Gebruik bij publicatie of afgeleid materiaal bij voorkeur deze vermelding:

```text
Robbe Wulgaert, AI in de Klas, robbewulgaert.be
```

De projectcode en didactische uitwerking blijven auteurswerk van Robbe Wulgaert. Gebruik in eigen onderwijscontext is toegelaten mits duidelijke bronvermelding.
