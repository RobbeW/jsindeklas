"""Build teacher-reviewable D02 drafts from the published v4 exercises, offline."""
from pathlib import Path

import yaml

from grading.common import read_json
from grading.intake.timed import TIMED_CONFIGS
from grading.workflow import REPO, private_path

# Same learning objectives, different order. Each row gives two programming
# anchors and the mathematical decision for each variant.
FAMILIES = [
    ((1, 2, 1), 'Selecteer de gemeente op basis van de postcode, inclusief de restgroep.',
     'Bouw één zin op met de gegeven voornaam en waar nodig de postcode.',
     ('9000 Gent, 9080 Lochristi, 9940 Evergem', '9200 Dendermonde, 9300 Aalst, 9400 Ninove',
      '9800 Deinze, 9900 Eeklo, 9700 Oudenaarde')),
    ((2, 1, 2), 'Gebruik de zijde om de oppervlakte te berekenen.',
     'Print alleen bij voldoende oppervlakte. Anders blijft de uitvoer leeg.',
     ('zijde² ≥ 16', 'zijde² ≥ 36', 'zijde² ≥ 9')),
    ((3, 4, 4), 'Gebruik deel en geheel uit de invoer om de verhouding te bepalen.',
     'Kies precies één van beide berichten op basis van de verhouding.',
     ('afwezig / leerlingen × 100 > 25', 'voor / leerlingen × 100 > 50', 'gebruikt / opslag × 100 > 75')),
    ((4, 3, 3), 'Bereken beide oppervlakten uit de gegeven afmetingen.',
     'Verwerk de totale en resterende oppervlakte in één zin.',
     ('Totaal = lengte × breedte. Rest = totaal − zijde².',) * 3),
    ((5, 7, 6), 'Vergelijk de twee invoervariabelen en onderscheid drie gevallen.',
     'Print per geval uitsluitend de bijbehorende melding.',
     ('temperatuur ten opzichte van ingesteld: <, =, >', 'gok ten opzichte van aantal: <, =, >',
      'personen ten opzichte van maximum: <, =, >')),
    ((6, 5, 7), 'Selecteer vier elkaar uitsluitende bereiken.',
     'Geef voor elk bereik één passende melding, ook boven de hoogste grens.',
     ('Bovengrenzen inbegrepen: 19, 38, 61', 'Bovengrenzen inbegrepen: 10, 30, 80',
      'Bovengrenzen inbegrepen: 2, 10, 30')),
    ((7, 6, 5), 'Kies korting of toeslag op basis van de gegeven booleaanse waarde.',
     'Gebruik het aangepaste bedrag in de gevraagde uitvoer.',
     ('prijs × 0,75 of prijs + 2', 'maandbedrag × 0,80 of maandbedrag + 5', 'totaal × 0,85 of totaal + 4')),
    ((8, 9, 10), 'Bereken en print het percentage uit beide invoerwaarden.',
     'Print daarna precies één van de drie bijbehorende beoordelingen.',
     ('opgewekt / verbruik × 100, vanaf 100 en 60', 'juist / vragen × 100, vanaf 90 en 50',
      'reizigers / plaatsen × 100, vanaf 90 en 40')),
    ((9, 10, 8), 'Bepaal eerst of de numerieke invoer op zichzelf het antwoord bepaalt.',
     'Onderscheid in het andere geval beide uitkomsten met de booleaanse invoer.',
     ('leeftijd ≥ 16 onafhankelijk van toestemming', 'temperatuur ≥ 25 onafhankelijk van zon',
      'wachttijd < 30 onafhankelijk van snelpas')),
    ((10, 8, 9), 'Kies de basisprijs aan de hand van de berekende cirkeloppervlakte.',
     'Pas de eventuele korting toe op beide mogelijke basisprijzen en print het eindbedrag.',
     tuple(f'3,14 × straal² > {limit}: {high} euro, anders {low}. Bij korting × 0,80.'
           for limit, high, low in ((700, 20, 15), (10, 250, 150), (400, 25, 15)))),
]


def functional_target(question):
    prompt = question['prompt'].replace('//', '').split('Laat deze variabelen')[0]
    # The price problems put most requirements in the given context.
    if 'Schrijf zelf een programma' not in prompt:
        prompt = prompt.split('Gevraagd:')[-1]
    return ' '.join(prompt.split())


def draft(variant):
    index = 'abc'.index(variant)
    revision = f'kerstexamen-2026-{variant}-v4'
    config = TIMED_CONFIGS[revision]
    exam = f'kerstexamen2026_{variant}'
    chapter = REPO / 'evaluaties' / 'content' / exam / 'chapters' / exam
    policy = yaml.safe_load((Path(__file__).parent / 'templates/toets_3-scenarios-v2.yaml').read_text(encoding='utf8'))
    anchors = {order[index]: ([one, two], maths[index]) for order, one, two, maths in FAMILIES}
    questions = {}
    for number, question in enumerate(config['questions'], 1):
        folder = chapter / f'ex{number:02}'
        if (question['id'] != f'{exam}-{folder.name}' or
                (folder / 'starter.js').read_text(encoding='utf8').strip() != question['starter'].strip()):
            raise ValueError(f'Gewijzigde vraag: {folder}')
        probes = [{k: row[k] for k in ('variables', 'stdout')} for row in read_json(folder / 'tests.json')]
        if not probes:
            raise ValueError(f'Geen scenario’s: {folder}')
        programming, maths = anchors[number]
        questions[question['id']] = {
            'functioneel': functional_target(question),
            'programmeerankers': programming, 'wiskundeconcept': maths, 'probes': probes}
    return {**{k: policy[k] for k in ('schema_version', 'teacher_calibration_gate', 'question_max',
                                      'score_step', 'caps', 'criteria', 'output_matching', 'error_catalog')},
            'rubric_id': revision, 'assessment_id': config['assessment_id'], 'variant': variant,
            'revision': revision, 'prompt_source_blob': config['source_blob'], 'status': 'draft',
            'total_max': 50, 'questions': questions}


def initialise(workspace):
    """Create missing drafts only. Never approve, replace or recalibrate a key."""
    drafts = [draft(v) for v in 'abc']
    Path(workspace).mkdir(mode=0o700, parents=True, exist_ok=True)
    for folder in ('intake', 'submissions', 'rubrics', 'review', 'reports'):
        private_path(workspace, folder).mkdir(mode=0o700, parents=True, exist_ok=True)
    for rubric in drafts:
        path = private_path(workspace, f"rubrics/{rubric['revision']}.yaml")
        if not path.exists():
            with path.open('x', encoding='utf8') as stream:
                yaml.safe_dump(rubric, stream, sort_keys=False, allow_unicode=True, width=110)
            print(f'Concept voor D02 · {path}')
        else:
            print(f'Bestaande sleutel behouden · {path}')

    guide = private_path(workspace, 'Vragen-en-sleutels-v4.md')
    if not guide.exists():
        with guide.open('x', encoding='utf8') as stream:
            stream.write('# Kerstexamen 2026 · bronvragen en oorspronkelijke voorstellen\n\n'
                         'Voor D02. De bewerkbare YAML-bestanden in rubrics/ zijn leidend. '
                         'Per vraag 1 punt functioneel, 1 leesbaarheid, 2 programmeren en 1 wiskunde. '
                         'Aanvaard ook gelijkwaardige oplossingen. Controleer de laatste code in de pdf.\n')
            for rubric in drafts:
                config = TIMED_CONFIGS[rubric['revision']]
                url = 'https://robbew.github.io/jsindeklas/evaluaties/kerstexamen2026_' + rubric['variant'] + '.html'
                stream.write(f"\n## [{config['title']}]({url})\n\n`{config['revision']}` · `{config['source_blob']}`\n")
                for q in config['questions']:
                    item = rubric['questions'][q['id']]
                    stream.write(f"\n### {q['title']}\n\n```js\n{q['starter'].strip()}\n```\n\n")
                    for anchor in item['programmeerankers']:
                        stream.write(f"- {anchor}\n")
                    stream.write(f"- {item['wiskundeconcept']}\n- {len(item['probes'])} scenario’s in de sleutel.\n")
