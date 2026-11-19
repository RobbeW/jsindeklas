# Beoordeling en feedback bij de scenariotoets

De [openbare v2-templatesleutel](../grading/templates/toets_3-scenarios-v2.yaml) is een **concept**, geen gekalibreerde sleutel. De leerkracht beoordeelt en kopieert deze naar de eigen privémap met rubrics en doorloopt D02 zoals gebruikelijk vóór echt nakijken. Wijzig bestaande sleutels niet. Wiskundig en logisch gelijkwaardige correcte JavaScript-oplossingen zijn geldig; voorbeelden en aanwijzingen gebruiken `var`.

De meegeleverde invoer en andere startcode leveren op zichzelf geen leerlingpunten op. Beoordeel bij leesbaarheid de toegevoegde code, waaronder eigen namen en inspringing. Voor programmeerconcept levert elk van de twee aantoonbare ankers één punt op. Beoordeel de overige criteria onafhankelijk op basis van bewijs; gebruik hun aangegeven niveaus. Een syntaxisfout verhindert functionele uitvoering, maar wist niet automatisch onafhankelijk aantoonbaar programmeerconcept, wiskundig inzicht of leesbaarheid. Een ontbrekende puntkomma die JavaScript accepteert is hoogstens een stijlaanwijzing, geen automatische syntaxis- of functionele fout.

De scenario's zijn diagnostische controles voor takken en grenzen, geen losse deelpunten: meerdere mislukte gevallen door één gebrek betekenen geen herhaalde aftrek binnen hetzelfde criterium. Verschillende criteria mogen wel elk onafhankelijk onderbouwd worden beoordeeld. Alleen een verwachte tekst printen toont geen beheersing van selectie. Het geregistreerde hulpniveau is context en geeft geen automatische bonus of straf; platformfeedback is geen bewijs voor leerlingpunten of sterke punten.

Geef na de toets uitgebreide, concrete feedback in begrijpelijk Nederlands voor 12- tot 14-jarigen: beschrijf wat je in de leerlingcode ziet en geef een uitvoerbare volgende stap. Bijvoorbeeld: “Je controleert al of het bedrag boven 60 ligt. Probeer ook wat er bij precies 60 moet gebeuren.” Deze feedback staat los van een eventuele minimale hint tijdens de toets.

## Aanvullingen (19 november 2026)

- **Scenario's als advies.** De leerkracht besliste dat de nakijkworkflow de scenario's uit de sleutel offline mag uitvoeren in een afgeschermde sandbox. Het resultaat is een voorstel voor Functioneel, alleen zichtbaar voor de leerkracht. Het verandert geen punten en komt niet in leerlingrapporten.
- **Soepelheid hoort in de sleutel.** Hoe streng uitvoer moet overeenkomen (hoofdletters, leestekens, spaties, decimale afronding) staat in `output_matching` van de sleutel en niet alleen in een afspraak. Spelfouten tellen altijd.
- **Eén fout, één criterium.** De `error_catalog` koppelt elke veelvoorkomende fout aan één criterium naast Functioneel. Zo krijgt dezelfde fout in elke klas dezelfde aftrek en hetzelfde werkpunt.
- **Werkpunt over lege oefeningen.** Een leerling met lege oefeningen mag daarover een werkpunt krijgen (bv. tijdsgebruik), zodra de leerkracht de oefening als blanco (0) markeerde.
- **Klasrapport.** Na het nakijken maakt de workflow een privé klasrapport met de meest voorkomende werkpunten, als basis voor herhaling in de klas.
