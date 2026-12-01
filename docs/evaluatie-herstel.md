# Evaluaties: opslagfouten en herstel onder toezicht

Deze handleiding is voor leerkrachten. Ze beschrijft wat een leerling ziet als een getimede evaluatie
(`platform.html?assessment=…`) niet kan opslaan, en hoe je dat veilig oplost.

## Wat de leerling zelf mag

| Evaluatie | Rol | Opnieuw proberen | Wissen tijdens de poging | Wissen na afronden | Beschadigde opslag wissen |
| --- | --- | --- | --- | --- | --- |
| toets_4 | oefentoets | ja | ja, na `JA!` | ja, na `JA!` | ja, na `JA!` |
| toets_1, toets_2, toets_3, toets_3_inhaal, kerstexamen2025, paasexamen2026 | formele evaluatie | ja | nee | ja, na `JA!` | nee: leerkracht |

De rechten staan per evaluatie in `evaluaties/assessments.json` onder `resetPolicy`. Zonder `resetPolicy` geldt:
geen herstel, geen wissen tijdens de poging, wel opnieuw afleggen na afronden. URL-parameters veranderen
deze rechten niet.

Dit is gedrag van de toepassing, geen beveiliging: wie de ontwikkelaarstools van de browser gebruikt, kan
lokale opslag altijd zelf wissen. Houd bij formele evaluaties dus toezicht.

## Diagnose

Open de ontwikkelaarstools (F12) en kijk in de console naar regels die beginnen met `[jsik-evaluatie]`.
Ze tonen de bewerking, de reden en de naam van de browserfout. Er staan nooit namen, klassen of code in.

| Reden | Betekenis | Wat te doen |
| --- | --- | --- |
| `LOCK_UNAVAILABLE` | De evaluatie is al open in een ander tabblad. | Sluit de andere tabbladen en klik op **Opnieuw proberen**. |
| `LOCK_INACTIVE` | Het tabblad heeft zijn vergrendeling verloren. | In het startvenster: klik op **Opnieuw proberen**. Tijdens de evaluatie: herlaad de pagina; de opgeslagen poging en deadline worden hervat. |
| `LOCK_API_UNAVAILABLE` | De browser kent de Web Locks API niet. | Gebruik een recente Chrome, Edge, Firefox of Safari. |
| `STORAGE_QUOTA_EXCEEDED` | De browseropslag van deze website is vol. | Zie "Opslag vol" hieronder. |
| `STORAGE_ACCESS_DENIED` | De browser blokkeert lokale opslag (privévenster, beleid, extensie). | Gebruik een gewoon venster of een andere browser. |
| `STORAGE_UNAVAILABLE` | Andere opslagfout. | Probeer opnieuw; anders een andere browser. |
| `WRITE_VERIFICATION_FAILED` | Na het opslaan stond er iets anders in de opslag. | Klik op **Opnieuw proberen**: een geldige opgeslagen poging wordt hervat, nooit overschreven. |
| `CORRUPTED_STORAGE` | De opgeslagen poging is onleesbaar of ongeldig. | Oefentoets: de leerling kan ze wissen. Formele evaluatie: zie "Beschadigde formele evaluatie". |
| `DELETE_VERIFICATION_FAILED` | Wissen is niet gelukt. | Zie "Handmatig wissen". |

## Opslag vol

Alle websites onder hetzelfde adres (bijvoorbeeld alle GitHub Pages-projecten onder `robbew.github.io`)
delen één opslagruimte van ongeveer 5 MB. De gewone oefenomgeving bewaart per oefening code en een kleine
afbeelding van het canvas (`jsprog-saved-…`). Op een gedeelde schoolcomputer kan die ruimte vol raken.

Wissen van de huidige evaluatie helpt hier niet: er is nog niets opgeslagen. Maak ruimte vrij, bijvoorbeeld:

1. Laat leerlingen hun oefenvoortgang eerst als PDF bewaren als ze die nog nodig hebben.
2. Verwijder in de ontwikkelaarstools (Toepassing → Lokale opslag) oude sleutels die je niet meer nodig hebt,
   zoals pogingen van oude evaluaties of andere projecten op hetzelfde adres.
3. Klik daarna in de evaluatie op **Opnieuw proberen**.

## Beschadigde formele evaluatie

De leerling ziet: "De opgeslagen evaluatie is beschadigd. Vraag hulp aan je leerkracht voordat je verdergaat."
De toepassing kan dan niet weten of er een lopende poging was, dus een leerling mag ze niet wissen.

1. Stel vast dat de leerling geen geldige lopende poging verliest (vraag wanneer en hoe de poging begon).
2. Sluit alle andere tabbladen van dezelfde evaluatie.
3. Volg "Handmatig wissen".

## Handmatig wissen

Sleutel van een poging: `jsik-attempt:<id>:<contentRevision>`, met beide waarden uit
`evaluaties/assessments.json`. Voorbeelden:

- `jsik-attempt:toets_3:toets-3-2026-01-09-v2`
- `jsik-attempt:toets_4:toets-4-oefentoets-2026-11-26-v1`

1. Sluit het tabblad met de evaluatie (dan wordt de vergrendeling vrijgegeven).
2. Open een ander tabblad op hetzelfde adres, bijvoorbeeld de startpagina, en open de console (F12).
3. Typ `localStorage.removeItem("jsik-attempt:<id>:<contentRevision>")` met de juiste sleutel.
4. Gebruik nooit `localStorage.clear()`: dat wist ook de oefenvoortgang en andere evaluaties.
5. Open de evaluatie opnieuw via de gewone link.
