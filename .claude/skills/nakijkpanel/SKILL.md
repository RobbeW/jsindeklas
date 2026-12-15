---
name: nakijkpanel
description: Voer het nakijkpanel van AI in de Klas uit voor een leerling of klas. Drie beoordelaars op inspanning laag, midden en hoog, daarna een Director, één voor één. De uitkomst wordt een niet-goedgekeurd concept voor de leerkracht. Gebruik wanneer de gebruiker om het panel, de Director of arbitrage bij twijfel vraagt.
---

# Nakijkpanel

Volg het draaiboek [docs/grading-panel.md](../../../docs/grading-panel.md). De CLI (`python -m grading`, `grade_kerst`) roept geen model aan. Jij start de agents en wisselt bestanden uit.

Controleer vóór beide rondes de drie rollen in `.harness/models.json` onder `claude.workers` en hun agentbestanden. Gebruik voor laag, midden en hoog respectievelijk `claude-haiku-5-5` met `low`, `medium` en `high`. Controleer de beschikbaarheid in de actieve sessie. Als het model of niveau ontbreekt, stop dan en vraag de gebruiker om een alternatief. Noteer het werkelijk gebruikte model en niveau in elk antwoord.

1. **Dossier maken:** `python -m grading panel --class <KLAS>` (of `--submission ID`, eventueel `--question ID`). Het toont per inzending de map `panel/<case>/`. Een at-risk of getrokken leerling krijgt een volledig dossier. `draft-class` maakt dat automatisch aan. Het pakket is blind en gepseudonimiseerd. De conceptpunten staan alleen in `director-context.json`.
2. **Beoordelaars, één voor één op de voorgrond:** per dossier `nakijk-beoordelaar-laag`, wacht op `laag.json`, dan `nakijk-beoordelaar-midden`, wacht op `midden.json`, dan `nakijk-beoordelaar-hoog`. Bericht: `Werkmap: <werkmap>. Dossier: panel/<case>.`
   - Nooit op de achtergrond of tegelijk, tenzij de gebruiker dat in het huidige gesprek uitdrukkelijk zegt.
   - Geef een beoordelaar nooit `director-context.json`, conceptpunten of het antwoord van een andere beoordelaar.
   - Bestaan de agenttypes niet in deze sessie, gebruik dan `general-purpose` met exact `claude-haiku-5-5` en respectievelijk low, medium en high, en laat het de instructies uit het bijbehorende bestand in `.claude/agents/` volgen.
   - Codex: werkmodel uit `.harness/models.json` met inspanning low, medium en high, ook één voor één.
3. **Director:** pas als de drie bestanden bestaan, alleen: `nakijk-director` (Directormodel `opus`, hoge inspanning, Codex: Directormodel) met hetzelfde bericht. Het schrijft `director.json`. Bij een `disputed` of `major` vraag is een `dissent` van minstens 10 tekens verplicht.
4. **Verwerken:** `python -m grading panel-apply <case>`. Het weigert een gewijzigd dossier, ongeldige scores, dubbele actoren of ontbrekende dissent. Het toont de aantallen `unanimous`, `disputed` en `major` en bewaart een eigen `audit-<hash>.json`. Herstel fouten door de Director opnieuw te vragen. Pas nooit zelf antwoorden aan.
5. **Rapporteer** aan de leerkracht: hoeveel vragen wijzigden, de aantallen per klasse en welke vragen de Director betwistte.

## Ronde 2 (verplicht wanneer due)

Ronde 2 is due bij: een at-risk leerling na ronde 1, een `major` vraag in ronde 1, een getrokken leerling in de steekproef of een eenduidig geval in de blinde focus. Tot ze is toegepast of door de leerkracht vrijgesteld, weigeren `approve`, `approve-unreviewed`, `finalise-class` en `apply-decisions`. De overzichten tonen “ronde 2 verplicht: <reden>”. Er is nooit een derde agentronde: één toegepaste ronde 2 per leerling.

1. **Steekproef (eenmalig per klas, na ronde 1):** `python -m grading panel-sample --class <KLAS>` schrijft `panel/sample-<KLAS>.json`. Geen stille hertrekking: `--replace --reason TEKST`.
2. **Dossier:** `python -m grading panel-second <inzending>` (eventueel `--question ID`). Het pakket voor de beoordelaars is blind: geen conceptpunten, geen beslissing van ronde 1. Die staan alleen in `codirector-context.json`.
3. **Beoordelaars, één voor één op de voorgrond:** `nakijk-beoordelaar-laag`, dan `-midden`, dan `-hoog`, zoals in ronde 1. Nieuwe agents; nooit `codirector-context.json` meegeven.
4. **Co-Director:** pas daarna, alleen: `nakijk-codirector` (Directormodel `opus`, hoge inspanning) schrijft `codirector.json`, met `dissent` van minstens 10 tekens bij `disputed` of `major`.
5. **Verwerken:** `python -m grading panel-apply <case>`. Het resultaat is een niet-goedgekeurd concept onder de Co-Director.
6. **Vrijstelling:** alleen de leerkracht, op uitdrukkelijke instructie in het huidige gesprek: `python -m grading panel-waive --submission ID --confirmed-by NAAM --reason TEKST` (minstens 10 tekens). Vraag er nooit zelf om.

Agents keuren nooit goed, tenzij de gebruiker in het huidige gesprek uitdrukkelijk opdraagt de menselijke controle over te slaan. Gebruik dan `python -m grading approve-unreviewed --submission ID` (of `--class KLAS`) `--confirmed-by NAAM --reason TEKST` met hun naam en reden (minstens 10 tekens). De opdracht weigert nog steeds bij een open panelvereiste, een open ronde 2, openstaande punten, ongeldige feedback of een onveilige verificatie. Meld dat de vrijgave zonder menselijke controle gebeurde.
