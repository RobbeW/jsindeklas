# Lokaal nakijken · JavaScript in de Klas

Deze workflow ondersteunt drie gebundelde pdf-versies van **Toets Hoofdstuk 3: De Selectie**. Elke versie heeft een eigen correctiesleutel met een maximum van **45 punten**. De leerkracht beoordeelt de zichtbare antwoorden en bevestigt de punten. De intake leest alleen de pdf. De optionele scenariocontrole voert leerlingcode afzonderlijk uit.

| PDF-versie | Revisie voor de correctiesleutel |
| --- | --- |
| Historische `toets_4.html`, vóór het uitvoervoorbeeld bij oefening 9 | `legacy-toets-4-741bede` |
| Eerdere getimede toets, met het uitvoervoorbeeld bij oefening 9 | `toets-3-2026-01-09-v1` |
| Getimede toets met vaste invoervariabelen en meerdere scenario's | `toets-3-2026-01-09-v2` |

Gebruik voor de getimede versie een eigen correctiesleutel in de privémap `rubrics/`. Zet `revision` op `toets-3-2026-01-09-v1` en neem `prompt_source_blob` over uit `intake/timed-prompts.json` binnen de map `grading/`. Controleer de criteria voor het uitvoervoorbeeld bij oefening 9 en kalibreer de nieuwe sleutel volgens D02. De workflow kiest de sleutel automatisch: de enige aanvaarde, niet-vervangen sleutel in `rubrics/` die bij de toetsversie past. Een inzending die al met een sleutel is nagekeken, houdt die sleutel. Bij twee kandidaten stopt de workflow en kies je zelf met `--rubric`, bijvoorbeeld `python -m grading --rubric toets_3-getimed-v1.yaml prepare "$SUBMISSION"`. Een nieuwe sleutel vervangt een oudere met `"supersedes": "<bestandsnaam>"` in zijn kalibratiebestand. Andere toetsen en examens hebben een eigen route en gekalibreerde sleutel nodig.

Voor de scenario-versie is er een [openbaar concept](templates/toets_3-scenarios-v2.yaml) en een [beoordelings- en feedbackbeleid](../docs/grading-feedback-policy.md). De leerkracht beoordeelt en kopieert het concept naar de eigen privémap `rubrics/` en rondt D02 af vóór echt nakijken; het concept is niet gekalibreerd.

Voor de scenario-versie gebruik je `revision: toets-3-2026-01-09-v2` en de
`source_blob` uit `intake/timed-prompts-v2.json`. Ook deze sleutel moet afzonderlijk
gekalibreerd zijn; een sleutel voor v1 wordt niet stilzwijgend hergebruikt. De
v2-vingerafdruk is de SHA-256 van de gesorteerde JSON-objecten met `id`, `title`
en de volledige `starter` per oefening (UTF-8, JSON zonder extra spaties).
De oorspronkelijke promptbestanden en bindingen blijven behouden.

## Kerstexamen 2026 (versies A, B en C)

Het Kerstexamen 2026 bestaat uit drie parallelle versies van tien oefeningen, elk op **50 punten**. De workflow behandelt ze als één evaluatie `kerstexamen2026` met variant `a`, `b` of `c`. De revisie in de voetregel van de pdf (`kerstexamen-2026-a-v4`, `-b-v4`, `-c-v4`) bepaalt de versie, dus een klas met gemengde versies importeer je in één keer:

```sh
W="$HOME/Documents/PrivateGrading/kerstexamen2026"
grade_kerst() { .venv/bin/python -m grading --workspace "$W" "$@"; }
node scripts/validate-evaluaties.js
grade_kerst init-kerst2026
# Stel ZIP in op het pad van de Smartschool-export. Vervang 2A door de klasmap.
grade_kerst import-lms "$ZIP" --class 2A --batch kerst-2A --assessment kerstexamen2026
grade_kerst intake
```

De initialisatie maakt alleen ontbrekende bestanden aan. In `Vragen-en-sleutels-v4.md` staan de oorspronkelijke vragen en voorstellen. De drie YAML-sleutels bevatten elk 56 scenario’s uit de gepubliceerde tests. De foutencatalogus, uitvoertolerantie en puntenschaal zijn overgenomen uit het concept voor Toets 3. Beoordeel die keuzes mee bij de kalibratie.

**Invoer controleren.** De zip verwacht `<klas>/<leerling>/<bestand>.pdf`, eventueel onder een opdrachtmap. Controleer het aantal, de namen en de klas op het voorblad tegenover de klaslijst. Los overgeslagen mappen, dubbele pdf’s en afwijkingen op vóór de beoordeling. Voor losse pdf’s sla je de zipstap over. Plaats de originelen alleen-lezen in `$W/submissions/` en gebruik [het manifestvoorbeeld](#inzendingen-en-dossiers) in `$W/intake/manifest.json` met `assessment_id` gelijk aan `kerstexamen2026`. Voer daarna `grade_kerst intake` uit. Alleen `accepted` gaat verder.

**Kalibratie en verwerking.** Controleer per versie de bronvragen, de grensgevallen, gedeeltelijk juiste antwoorden en alternatieve oplossingen. Leg na aanvaarding door de leerkracht per sleutel de velden `gate` (D02), `status` (accepted) en `rubric_sha256` (de exacte SHA-256 van het beoordeelde YAML-bestand via `shasum -a 256`) vast in het bijbehorende kalibratiebestand. De initialisatie verleent geen goedkeuring.

```sh
grade_kerst scenarios --class 2A
# Maak per inzending marks.json en eventueel feedback.json volgens het onderdeel Nakijken.
grade_kerst draft-class --class 2A --drafts "$W/drafts/2A" --actor "$BEOORDELAAR" --blanks-open
# Behandel de geselecteerde dossiers volgens het panelprotocol voor je de nakijkpagina maakt.
grade_kerst panel --class 2A --pass-percent 50
grade_kerst review-page --class 2A
# Controleer de originele pdf’s en download de beslissingen uit de lokale nakijkpagina.
grade_kerst apply-decisions "$BESLISSINGEN" --actor "$LEERKRACHT"
grade_kerst overview
grade_kerst class-report --class 2A
grade_kerst export-class --class 2A
```

Een klasrapport houdt A1, B1 en C1 afzonderlijk bij omdat het verschillende vragen zijn. Controleer bij kleine groepen of de statistieken individuele resultaten zouden onthullen. Deel de klasbundel uitsluitend met bevoegde leerkrachten.

- Gebruik een afzonderlijke werkmap. Klasopdrachten weigeren een klas met inzendingen van meer dan één evaluatie.
- Elke versie heeft een eigen conceptsleutel in `rubrics/` van die werkmap. Lees ze na en leg D02 vast in `<sleutel>.calibration.json` vóór je nakijkt. De workflow kiest per inzending de sleutel van de juiste versie.
- De promptbindingen `intake/timed-prompts-kerstexamen-2026-*-v4.json` worden gegenereerd. `node scripts/validate-evaluaties.js` faalt als de examen-inhoud en de binding uiteenlopen.
- Het maximum volgt uit de sleutel: 5 punten per oefening. Toets 3 blijft op 45.
- De scenariocontrole kent `round(...)` van het platform. Een lange coderegel die de pdf midden in een tekst afbrak, wordt weer samengevoegd (alleen bij een open aanhalingsteken op een lange regel). Een afgebroken `//`-commentaar wordt alleen samengevoegd als de code zoals afgedrukt geen geldige JavaScript is. De nakijkpagina meldt dat.
- Geef bij het dashboard een eigen titel mee, bijvoorbeeld `--title "Kerstexamen 2026"`.

De getimede pdf gebruikt de laatste code als antwoordbewijs, ook als die versie nooit werd uitgevoerd. Uitvoer en canvas van eerdere code zijn als zodanig gelabeld en blijven raadpleegbaar in het origineel. De browsergegevens onderaan dienen als context voor de intake en worden uit de leerlingkopie verwijderd. Controleer de indiening met het schoolplatform en het originele bestand.

## Panelprotocol voor de Director

Gebruik het [draaiboek voor drie onafhankelijke adviezen](../docs/grading-panel.md) na de conceptbeoordeling en vóór de nakijkpagina. De CLI organiseert lokale bestanden en roept geen model aan. De Director start de beoordelaars **één voor één** (`laag` → `midden` → `hoog` → Director; Claude Code via de skill `nakijkpanel`). Het pakket voor de beoordelaars is blind (zonder conceptpunten) en gepseudonimiseerd (`[naam]`). De conceptpunten staan in `director-context.json`, enkel voor de Director. Antwoorden heten `laag.json`, `midden.json`, `hoog.json` en `director.json` en mogen `model` en `effort` bevatten. Bij `disputed` of `major` vragen verplicht `panel-apply` een `dissent` van de Director (≥ 10 tekens) en toont het de aantallen per klasse.

Een leerling is at risk als het volledige totaal onder de slaaggrens ligt of hoogstens `review_margin` punten ervan verwijderd is (standaard 1, instelbaar in de sleutel). Dan is een volledige panelronde verplicht vóór goedkeuring, in `approve`, `finalise-class` en `apply-decisions`. Ronde 2 (nieuw blind team en Co-Director, `panel-second "$SUBMISSION"`) is verplicht na ronde 1 bij at risk, een `major` vraag, de steekproef (`panel-sample --class KLAS`) of de blinde focus, tenzij de leerkracht ze vrijstelt (`panel-waive --submission ID --confirmed-by NAAM --reason TEKST`). Maximaal één ronde 2 per leerling. Zie [het draaiboek](../docs/grading-panel.md#4-ronde-2-blinde-herlezing-en-co-director). Alleen de leerkracht keurt goed en geeft vrij.

Alleen op uitdrukkelijke instructie van de gebruiker kan de menselijke controle worden overgeslagen. De CLI heeft hiervoor een aparte opdracht:

```sh
grade_kerst approve-unreviewed --submission "$SUBMISSION" --confirmed-by "$NAAM" --reason "Reden van minstens 10 tekens"
grade_kerst approve-unreviewed --class 2A --confirmed-by "$NAAM" --reason "..." --release
```

Die keurt goed zonder nagekeken criteria of bronverklaring, maar weigert bij een open panelvereiste, openstaande punten, ongeldige feedback of een onveilige verificatie. De historiek noteert `human_review: "waived"`. De nakijkpagina en het klasrapport tonen “Vrijgegeven zonder menselijke controle”. Elke latere wijziging maakt de goedkeuring ongeldig.

## Herkomst van uitvoer en hulpniveau

Nieuwe getimede exports gebruiken `Exportformaat: timed-jspdf-v2`. De sectie
`Console-uitvoer` bevat alleen tekst die de leerlingcode zelf printte.
`Platformfeedback` bevat syntaxhints, runtimefouten en eventueel duidelijk
gelabelde oudere uitvoerlogs die niet meer betrouwbaar te splitsen zijn.
Deze platformtekst kan geen leerlingpunten of sterke punten onderbouwen.
Uitvoer van eerdere code blijft afzonderlijk aangeduid en onderbouwt niet de
laatste code. De gewone codeweergave blijft het primaire bewijs.

De technische voetregel registreert `Syntaxhulp: full`, `hint` of `minimal`.
Bij een herexport van een oude, afgeronde poging zonder vastgelegd hulpniveau
staat er expliciet `unknown`. Oude PDF's zonder dit veld blijven ondersteund;
de puntenstaat toont dan dat het niveau niet geregistreerd is. Er wordt geen
hulpniveau uit de huidige instellingen of het soort toets afgeleid.

De puntenstaat toont deze toetscontext. Het hulpniveau geeft
geen automatische bonus of straf. De feedback na de toets blijft volledig:
een concrete observatie in de leerlingcode en een uitvoerbare volgende stap,
ook als tijdens het examen slechts een minimale herinnering werd getoond.
Nieuwe rapporten gebruiken uitvoerversie `feedback-v8`; eerder vrijgegeven
rapporten en beoordelingen worden niet overschreven of automatisch herberekend.

## Installatie

Gebruik Python 3.11 of nieuwer op macOS of Linux; de CLI stopt met een duidelijke melding bij een oudere versie of ontbrekende pakketten. Voor de scenariocontrole is Node.js 22 of nieuwer nodig. De opdrachten na de installatie werken lokaal en offline.

```sh
scripts/setup-grading.sh
. .venv/bin/activate
python -m grading --help
```

Alle synthetische gradingtests, inclusief tests in submappen:

```sh
python scripts/run-grading-tests.py
```

Voor de volledige proefketen met echte browserexports stel je `PLAYWRIGHT_PATH`
en `JSIK_JSPDF_PATH` in naar Playwright en een jsPDF 2.5.1-bibliotheek (`jspdf.umd.min.js`).
Met `JSIK_GRADING_EVIDENCE_DIR` kies je een eigen uitvoermap:

```sh
node scripts/run-grading-export-regression.js
python scripts/verify-grading-feedback.py .harness/runs/grading-feedback-2026-11-15
```

De proefketen gebruikt uitsluitend herkenbare, fictieve testbestanden. Haar
tijdelijke kalibratie geldt alleen voor die wegwerpfixtures en vervangt geen
D02-kalibratie door de leerkracht voor echte inzendingen.

## Inzendingen en dossiers

Gebruik de genegeerde map `grading/private/` of geef met `--workspace` een afzonderlijke privémap op. De submappen `submissions/`, `intake/`, `rubrics/`, `review/` en `reports/` horen bij dezelfde werkmap. Bewaar de oorspronkelijke pdf's in `submissions/` en zet één rij per verwachte inzending in `intake/manifest.json`. Gebruik de eigen roster- en klas-ID's en vergelijk de naam en klas zoals ze zichtbaar zijn op het voorblad. Houd de bronbestanden alleen-lezen en serveer de privéwerkmap nooit via een webserver.

```json
{
  "entries": [
    {
      "roster_id": "demo-pupil",
      "class_id": "demo-class",
      "name": "Demo Leerling",
      "class_name": "TEST",
      "assessment_id": "toets_3",
      "attempt_slot": "eerste",
      "source": "demo.pdf"
    }
  ]
}
```

Kies bij meerdere inzendingen eerst zelf de juiste poging en corrigeer het manifest. Voer vervolgens de intake opnieuw uit. Voor een aanvaarde inzending gebruik je de getoonde ID als `SUBMISSION` in de volgende opdrachten.

```sh
python -m grading intake
python -m grading prepare "$SUBMISSION"
python -m grading show "$SUBMISSION" --question toets_3-ex01
```

`prepare` controleert de bronhash, revisie, correctiesleutel en bijbehorende D02-kalibratie. Een gewijzigde pdf vraagt een nieuwe intake. Een gewijzigde sleutel vraagt een nieuwe versie met eigen kalibratie. Oude dossiers blijven beschikbaar in de private back-up. De intake geeft ook aan welke inzendingen ontbreken of in conflict zijn.

## Nakijken en goedkeuren

Open het originele bestand dat `show` aanwijst. Vergelijk identiteit, poging, code, uitvoer en de plaatsen in de pdf. Gebruik de rubric bij elke oefening. Een onduidelijke of onleesbare bron blijft open totdat er een bruikbare inzending is. Een door jou bevestigde lege antwoordzone krijgt nul volgens de sleutel.

Gebruik de revisie die `show` bij `revisie` toont. Na elke wijziging toont de CLI de nieuwe revisie. Een oud revisienummer wordt geweigerd.

```sh
python -m grading attest "$SUBMISSION" --revision 0 --actor "$TEACHER" --reason "Originele pdf en inzending gecontroleerd"
python -m grading marks "$SUBMISSION" --revision 1 --actor "$TEACHER" --reason "Bewijs per criterium gecontroleerd" --file "$MARKS" --checked all
python -m grading preview "$SUBMISSION"
```

Het privébestand `$MARKS` bevat een JSON-lijst. Je kunt eerst één criterium opslaan en later de lijst aanvullen. `--checked all` bevestigt de opgeloste criteria in dit bestand. Gebruik `--checked none` om een wijziging als concept te bewaren.

```json
[
  {
    "criterion_id": "toets_3-ex01.functioneel",
    "points": 0,
    "evidence_ids": ["toets_3-ex01:code"],
    "rationale": "Bij exact 60 verschijnt er geen korting."
  }
]
```

Sla desgewenst een sterkte en maximaal drie werkpunten op met `feedback`. De sterkte verwijst naar een bewijs-ID. Een werkpunt verwijst naar een criterium met een bevestigd puntenverlies. Maak de omschrijving en verbetering kort en leerlinggericht. Deze teksten komen op de feedbackkaart. Persoonlijke notities horen in de beoordelingsreden.

```json
{
  "strength": {"text": "Je bouwt twee duidelijke takken op.", "evidence_id": "toets_3-ex02:code"},
  "priorities": [
    {
      "criterion_id": "toets_3-ex01.functioneel",
      "title": "Drempel van 60",
      "observation": "Bij exact 60 verschijnt er geen korting.",
      "correction": "Gebruik >= en probeer 59 en 60."
    }
  ]
}
```

```sh
python -m grading feedback "$SUBMISSION" --revision 2 --actor "$TEACHER" --reason "Werkpunt uit zichtbaar bewijs" --file "$FEEDBACK"
python -m grading approve "$SUBMISSION" --revision 3 --actor "$TEACHER" --reason "Alle criteria en het totaal nagekeken"
```

Goedkeuren kan zodra alle criteria zijn opgelost en nagekeken en de bronverklaring bij dezelfde inzending hoort. Een nieuwe wijziging vraagt opnieuw goedkeuring. De voorvertoningen blijven privé in `reports/preview/`.

## Lokaal vrijgeven en bewaren

Gebruik de huidige goedgekeurde revisie. Dit schrijft een complete set naar de privémap en toont het exacte pad naar de leerlingbestanden.

```sh
python -m grading release "$SUBMISSION" --revision 4
python -m grading overview
```

De drie leerlingbestanden zijn `puntenoverzicht.pdf`, `feedbackkaart.pdf` en `toets-met-feedback.pdf`. De laatste gebruikt afbeeldingen van de bronpagina's om technische voetregels en verborgen pdf-inhoud te verwijderen. Bewaar de oorspronkelijke, doorzoekbare bron apart. Het CSV-overzicht en de controlemanifesten staan onder `reports/teacher/`. Een status `stale` betekent dat een eerder bewaarde set bij een andere beoordeling, bron of rapportlay-out hoort. Controleer de huidige inzending opnieuw voordat je een volgende versie vrijgeeft.

De feedbackkaart begint met de score, een overzicht van Functioneel, Leesbaar, Programmeerconcept en Wiskundeconcept, en de gekozen werkpunten. Bij puntenverlies of open punten volgt een overzicht per oefening met afzonderlijke tabellen voor aftrek en open criteria. Het losse puntenoverzicht toont dezelfde rubriekscores en alle criteria per oefening. Een nieuwe rapportlay-out krijgt een eigen uitvoerversie. Maak opnieuw een voorvertoning of geef dezelfde goedgekeurde beoordelingsrevisie opnieuw lokaal vrij om die lay-out te gebruiken.

Maak een besloten back-up van de volledige werkmap. Daarin zitten het manifest, de originele pdf's, de sleutel met kalibratie, de onveranderde basisdossiers, de beoordelingsgeschiedenis en de uitvoerversies. Herstel die onderdelen samen. Na een mislukte vrijgave blijft de vorige complete set bewaard. Herhaal de opdracht voor dezelfde revisie zodra de fout is opgelost. De workflow stuurt geen bestanden door.

## Synthetische start

Gebruik dit om de workflow uit te proberen met een fictieve inzending, sleutel en scorelijst. Voer de opdrachten uit in de projectmap.

```sh
demo_parent="$(mktemp -d)"
demo_workspace="$demo_parent/demo"
python -m tests.grading.demo "$demo_workspace"
python -m grading --workspace "$demo_workspace" --rubric demo.yaml intake
```

Gebruik voor alle volgende demo-opdrachten dezelfde opties `--workspace "$demo_workspace" --rubric demo.yaml` vóór de naam van de opdracht. De fictieve markeringen staan in `intake/demo-marks.json` binnen de demowerkmap.

De geautomatiseerde proef doorloopt deze opdrachten met een fictieve leerkracht en leerling.

```sh
python -m unittest tests.grading.test_workflow -v
for suite in intake evidence scoring proposals review_store reviewer reports release; do
  python -m unittest discover -s "tests/grading/$suite" -v || break
done
```

## Hele klas in één keer

Deze opdrachten doen hetzelfde als de afzonderlijke stappen hierboven, met dezelfde controles,
maar houden zelf de revisienummers bij.

```sh
# 1. Zip van het schoolplatform: één klasmap met per leerling een map "Achternaam Voornaam"
python -m grading import-lms "Toets.zip" --class KLAS --batch de-selectie-KLAS
python -m grading intake
# 2. Adviserende scenariocontrole (zie hieronder) en conceptbeoordeling
python -m grading scenarios --class KLAS
python -m grading draft-class --class KLAS --drafts grading/private/drafts/KLAS
# 3. Nakijken door de leerkracht: lokale nakijkpagina of in één keer
python -m grading review-page --class KLAS
python -m grading apply-decisions beslissingen-KLAS.json --actor "$TEACHER"
#    of, nadat je alles zelf hebt nagekeken:
python -m grading finalise-class --class KLAS --actor "$TEACHER" --reason "Nagekeken" --attest
# 4. Uitvoer voor de leerkracht
python -m grading export-class --class KLAS     # alle feedbackkaarten in één pdf, met bladwijzers
python -m grading class-report --class KLAS     # gemiddelden, veelvoorkomende werkpunten, scenario's
python -m grading overview
# 5. Feedbackpagina voor leerlingen (alle klassen samen)
python -m grading dashboard --roster /pad/naar/klaslijsten
```

`import-lms` neemt alleen leerlingen op wiens naam op het voorblad overeenkomt met de map
van het schoolplatform; afwijkingen en mappen met meerdere pdf's worden gemeld en blijven
buiten het manifest. Het manifest bewaart de naam en klas van het voorblad (`name`,
`class_name`, voor de intakecontrole) en de schrijfwijze voor de rapporten (`display_name`,
`display_class`). Een eigen schrijfwijze met accenten blijft behouden; alleen een naam in
kleine letters krijgt de hoofdletters van de klaslijst.

**Conceptmap.** `draft-class` leest `drafts/<KLAS>/<submission_id>/marks.json` (zelfde
JSON-lijst als bij `marks`, eventueel met `error_ids` uit de foutenlijst) en optioneel
`feedback.json`. Alleen inzendingen zonder eerdere beslissingen worden ingevuld; de actor is
standaard `Claude (conceptvoorstel)` en niets wordt als nagekeken gemarkeerd. Blanco
antwoordzones die op 0 staan, tellen meteen als 0 volgens de rubriek: `draft-class` legt
daarvoor de bronverklaring vast op naam van de actor, zodat kaarten geen punten "nog na te
kijken" tonen. Andere open criteria blijven open en staan in de uitvoer (`· N punten open`).
Wil je blanco's toch eerst zelf bevestigen, gebruik dan `--blanks-open`.

**Nakijkpagina.** `review-page` schrijft `reports/teacher/nakijkpagina-<KLAS>.html`: een
zelfstandige pagina zonder netwerktoegang met per leerling een link naar de originele pdf,
de code, het scenario-advies en de voorgestelde punten. Je past punten aan, vinkt de
bronverklaring en de goedkeuring aan en downloadt de beslissingen. `apply-decisions`
legt ze vast onder jouw naam en geeft goedgekeurde leerlingen vrij. Een leerling waarvan de
beoordeling intussen veranderde, wordt overgeslagen. Open de pagina alleen lokaal.

## Feedbackpagina voor leerlingen

`dashboard` maakt één offline HTML-pagina, naar het voorbeeld van de Blockly-feedbackpagina.
Ze heeft drie tabbladen:

- **Klasoverzicht** (niet versleuteld): alleen gemiddelden in procent per klas, per oefening en
  per aspect (Functioneel, Leesbaar, Programmeerconcept, Wiskundeconcept), de scoreverdeling en
  een klassentabel. Geen namen, ID's, paden of redenen.
- **Mijn feedback:** de leerling vult voornaam, achternaam en geboortedatum in en opent de eigen
  kaart, versleuteld met AES-GCM (sleutel via PBKDF2-SHA256, 210.000 iteraties). De kaart toont
  hetzelfde als `feedbackkaart.pdf`: score, sterkte, werkpunten met *Probeer dit* en *Oefen verder*,
  punten per oefening en per aspect, en waar punten verloren gingen. Ze vergelijkt ook met het
  klasgemiddelde per aspect en per oefening. Hoofdletters, accenten en extra spaties tellen niet;
  bij een samengestelde voornaam volstaat ook de eerste.
- **Puntentelling:** de vier aspecten (1-1-2-1) en het maximum per oefening.

```sh
python -m grading dashboard --roster /pad/naar/klaslijsten            # alle klassen
python -m grading dashboard --roster klaslijst.csv --class 2STEAM2    # één klas (herhaalbaar)
```

- **Klaslijst:** de Smartschool-export *Profiel* (`.docx`), een map met zulke bestanden, of een CSV
  (`;`, `,` of tab) met de kolommen `Klas`, `Voornaam`, `Achternaam` (of `Naam`) en `Geboortedatum`.
  Dubbele exports tellen één keer. Klassen zonder beoordeling worden genegeerd. De koppeling gebruikt
  de mapnaam van het schoolplatform, dan de rapportnaam en daarna de naam op het voorblad. De
  klaslijst wordt nooit naar de uitvoer gekopieerd.
- Alleen beoordelingen met een geldige goedkeuring komen op de pagina. Leerlingen uit de klaslijst
  zonder goedgekeurde beoordeling krijgen de melding dat er nog geen kaart klaarstaat. Met
  `--include-pending` en een eigen `--output` maak je een voorlopige controleversie. Die toont
  bovenaan en op elke kaart *Voorlopig*. Deel ze niet.
- Twee inzendingen van dezelfde leerling (eerste poging en herkansing) krijgen geen kaart en staan
  als `conflicts` in het koppelverslag. Kies eerst zelf de juiste poging in het manifest.
- Uitvoer: `reports/dashboard/feedback-dashboard.html`. Elke nieuwe build vervangt die en gebruikt
  een nieuwe salt. Het privé-koppelverslag `reports/teacher/<pagina>-koppeling.json` toont niet
  gekoppelde beoordelingen, dubbele pogingen en leerlingen zonder kaart. Controleer het vóór je
  de pagina deelt.
- De pagina doet geen netwerkverzoeken en heeft een strikte CSP. WebCrypto vraagt een veilige
  context: open de pagina als bestand, via `https://` of via `localhost`.
- Naam plus geboortedatum is een zwak geheim. Deel de pagina alleen binnen de klasomgeving
  (bijvoorbeeld Smartschool), nooit publiek of op GitHub Pages.

Tests: `python -m unittest tests.grading.dashboard.test_dashboard -v` (fictieve gegevens; de laatste
test opent de kaart met de WebCrypto-code van de pagina zelf in Node).

## Scenariocontrole (adviserend)

Beslissing leerkracht (19 november 2026): de workflow mag de scenario's uit de sleutel
offline uitvoeren als advies voor het criterium Functioneel. `scenarios` voert de laatste
leerlingcode uit in een afzonderlijk Node-proces met het permissiemodel van Node (geen
netwerk, geen schrijfrechten, geen andere processen), in een lege omgeving zonder `eval`
of `Function`, met 500 ms per scenario. De ontbrekende invoerregels uit de startcode worden
aangevuld zoals op het platform. Het resultaat staat naast de beoordeling in
`scenarios.json`, verschijnt in `show` en op de nakijkpagina, en verandert nooit zelf punten
of leerlingrapporten. Het advies toont strikt, soepel en volgens de sleutel.

## Soepelheid en foutenlijst in de sleutel

Een sleutel kan optioneel vastleggen hoe nauwkeurig uitvoer moet overeenkomen, en welke
veelvoorkomende fouten welk criterium verlagen:

```yaml
output_matching: {case: lenient, punctuation: lenient, whitespace: lenient, numeric_tolerance: 1.0e-9}
error_catalog:
  puntkomma-na-if: {criterion: programmeerconcept, description: ..., title: ..., observation: ..., correction: ...}
```

Functioneel volgt uit de scenario's; een fout uit de lijst verlaagt daarnaast hoogstens het
ene criterium dat erbij staat. Een beoordeling kan `error_ids` meegeven; de workflow weigert
een fout bij een ander criterium. De titels en teksten zijn meteen bruikbaar als werkpunt.
Het [openbare v2-concept](templates/toets_3-scenarios-v2.yaml) bevat beide onderdelen. Een
gewijzigde sleutel krijgt een eigen bestand en kalibratie; lopende beoordelingen houden hun
sleutel.

De klas declareert variabelen alleen met `var`. Feedback en foutenlijst die `let` of `const`
voorstellen, worden geweigerd.

Een werkpunt mag ook over een lege oefening gaan zodra de leerkracht die als blanco (0)
heeft gemarkeerd, ook vóór de bronverklaring. De feedbackkaart herhaalt "Oefening N:" niet
als die al in de tekst staat.

## Herstel na een strenger bewijsbeleid

Sinds 15 november 2026 telt console-tekst die met `Syntaxfout:` of `Fout:` begint als
platformfeedback. Oudere beoordelingen die zulke regels als bewijs aanhaalden, laden niet
meer. `grading.review_store.repair_evidence` vervangt die verwijzingen door de eigen
leerlingcode, zonder punten, redenen of controles te wijzigen. Dat is een nieuwe revisie,
dus de leerkracht keurt opnieuw goed.
