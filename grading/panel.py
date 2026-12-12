"""Private, revision-bound second opinions. Only the Director can propose a new draft."""

from grading import classwork, review_store, workflow
from grading.common import file_lock, read_json, write_json
from grading.evidence_policy import is_learner_evidence
from grading.intake import route_config
from grading.scenarios import load_for_submission


def select_questions(snapshot, threshold, flags):
    if not 0 < threshold <= 100:
        raise ValueError('Slaaggrens moet tussen 0 en 100 liggen.')
    totals = snapshot['score']['totals']
    below = not totals['pending'] and totals['earned'] * 100 < threshold * totals['maximum']
    selected = set(flags)
    for c in snapshot['score']['criteria']:
        points = c['effective_points']
        if below or points is None or 0 < points < c['effective_max']:
            selected.add(c['question_id'])
    return selected, below


def first_decision(workspace, snapshot):
    receipt = snapshot.get('panel')
    if not receipt or receipt['round'] != 1:
        raise ValueError('Eerst een actuele beslissing van de Director vereist.')
    path = workflow.private_path(workspace, f"panel/{receipt['case']}/audit-{receipt['digest']}.json")
    replies = read_json(path)
    if review_store._fingerprint(replies) != receipt['digest']:
        raise ValueError('Gewijzigd advies van het eerste panel.')
    return replies


def packet(workspace, sid, context, snapshot, threshold, flags, second=False):
    if snapshot['approval'] or not snapshot['marks']:
        raise ValueError('Alleen niet-goedgekeurde concepten kunnen naar het panel.')
    rubric, row = context['rubric'], context['row']
    selected, below = select_questions(snapshot, threshold, flags)
    if review_store.needs_panel(snapshot):
        selected = set(rubric['questions'])
    if second:
        previous = first_decision(workspace, snapshot)[-1]['questions']
        if review_store.needs_panel(snapshot):
            raise ValueError('Rond eerst de verplichte volledige panelbeoordeling af.')
        selected = set(previous)
    if selected - rubric['questions'].keys():
        raise ValueError('Onbekende vraag voor deze versie.')
    config = route_config(row['binding'], row['route_fingerprint'])
    code = {e['question_id']: e for e in context['baseline']['evidence']
            if e['kind'] == 'code' and is_learner_evidence(e) and e.get('quote', '').strip()}
    if review_store.needs_panel(snapshot) or second:
        for item in context['baseline']['evidence']:
            if item['kind'] == 'code' and item['state'] == 'proven_blank' and snapshot['source_attestation']:
                code[item['question_id']] = dict(item, quote='[Door leerkracht te controleren: leeg antwoord, alleen 0 toegestaan]')
    scenarios = (load_for_submission(workspace, sid) or {}).get('questions', {})
    questions = {}
    for q in config['questions']:
        key = q['id']
        if key not in selected or key not in code:
            continue
        result = scenarios.get(key, {})
        questions[key] = {
            'assignment': q.get('starter') or q['prompt'], 'rubric': rubric['questions'][key],
            'code': code[key]['quote'],
            'scenario_summary': {k: result[k] for k in ('status', 'passed', 'total') if k in result},
            'draft': {c['criterion_id'].split('.')[-1]: c['effective_points']
                      for c in snapshot['score']['criteria'] if c['question_id'] == key}}
    body = {'criteria': rubric['criteria'], 'questions': questions}
    if second:
        body['director_decision'] = previous
        body['first_case'] = snapshot['panel']['case']
    case = review_store._fingerprint([snapshot['baseline_sha256'], snapshot['revision'], threshold, flags, body])
    return {'case': case, **body}, below, sorted(selected - questions.keys())


def prepare(workspace, sid, threshold=None, flags=(), *, second=False):
    flags = sorted(set(flags))
    with file_lock(workflow.private_path(workspace, 'intake/.lock')):
        context, snapshot = classwork._state(workspace, sid)
        if threshold is None:
            threshold = snapshot['pass_percent']
        threshold = float(threshold)
        if not second and not flags and snapshot.get('panel') and not review_store.needs_panel(snapshot):
            return None, False, []
        body, below, manual = packet(workspace, sid, context, snapshot, threshold, flags, second)
        if not body['questions']:
            return None, below, manual
        folder = workflow.private_path(workspace, 'panel/' + body['case'])
        write_json(folder / 'private.json', {'submission': sid, 'threshold': threshold, 'flags': flags,
                                            'revision': snapshot['revision'], 'second': second, 'manual': manual, 'below': below})
        write_json(folder / 'packet.json', body)
        template = {'case': body['case'], 'actor': '', 'questions': {
            q: {'points': dict.fromkeys(body['criteria']), 'reason': ''} for q in body['questions']}}
        write_json(folder / 'template.json', template)
        return folder, below, manual


def validate(reply, body):
    if (not isinstance(reply, dict) or reply.get('case') != body['case']
            or not isinstance(reply.get('actor'), str) or not reply['actor'].strip()
            or not isinstance(reply.get('questions'), dict)
            or reply['questions'].keys() != body['questions'].keys()):
        raise ValueError('Onvolledig of verouderd paneladvies.')
    for decision in reply['questions'].values():
        if (not isinstance(decision, dict) or not isinstance(decision.get('reason'), str)
                or not decision['reason'].strip() or not isinstance(decision.get('points'), dict)
                or decision['points'].keys() != body['criteria'].keys()):
            raise ValueError('Geef per oefening vier scores en een motivering.')
        for name, value in decision['points'].items():
            if type(value) not in (int, float) or value not in body['criteria'][name]['levels']:
                raise ValueError('Score valt buiten de sleutel.')


def apply(workspace, case):
    if len(case) != 64 or any(c not in '0123456789abcdef' for c in case):
        raise ValueError('Ongeldig panelnummer.')
    folder = workflow.private_path(workspace, 'panel/' + case)
    with file_lock(workflow.private_path(workspace, 'intake/.lock')):
        meta = read_json(folder / 'private.json')
        sid = meta['submission']
        context, snapshot = classwork._state(workspace, sid)
        second = meta.get('second', False)
        body, _, _ = packet(workspace, sid, context, snapshot, meta['threshold'], meta['flags'], second)
        if body['case'] != case or body != read_json(folder / 'packet.json') or not body['questions']:
            raise ValueError('Verouderd of gewijzigd dossier. Maak een nieuw panel.')
        lead = 'codirector' if second else 'director'
        replies = [read_json(folder / f'{name}.json') for name in ('reviewer1', 'reviewer2', 'reviewer3', lead)]
        for reply in replies:
            validate(reply, body)
        if len({r['actor'].strip().casefold() for r in replies}) != 4:
            raise ValueError('Drie verschillende beoordelaars en een afzonderlijke Director vereist.')
        if second:
            actors = {r['actor'].strip().casefold() for r in first_decision(workspace, snapshot)}
            if any(r['actor'].strip().casefold() in actors for r in replies):
                raise ValueError('Tweede panel vereist vier nieuwe beoordelaars.')
        director = replies[-1]
        marks = {m['criterion_id']: m for m in snapshot['marks']}
        for qid, decision in director['questions'].items():
            for name, points in decision['points'].items():
                cid = f'{qid}.{name}'
                if marks.get(cid, {}).get('points') == points:
                    continue
                marks[cid] = {'criterion_id': cid, 'points': points, 'evidence_ids': [qid + ':code'],
                              'rationale': decision['reason']}
        digest = review_store._fingerprint(replies)
        write_json(folder / f'audit-{digest}.json', replies)
        receipt = {'case': case, 'digest': digest, 'round': 2 if second else 1,
                   'full': body['questions'].keys() == context['rubric']['questions'].keys()}
        if second:
            receipt['first_case'] = snapshot['panel']['case']
        return review_store.mutate(context['state_path'], context['baseline'], context['rubric'],
                                   snapshot['revision'], director['actor'], f'Panel {case} · advies {digest}',
                                   'marks', {'marks': list(marks.values()), 'checked_ids': []}, receipt=receipt)


def add_commands(commands):
    queue = commands.add_parser('panel', help='maak besloten dossiers voor drie onafhankelijke adviezen')
    targets = queue.add_mutually_exclusive_group(required=True)
    targets.add_argument('--class', dest='group')
    targets.add_argument('--submission')
    queue.add_argument('--question', action='append', default=[])
    queue.add_argument('--pass-percent', type=float, help='extra selectiegrens, verlaagt de verplichte grens uit de sleutel niet')
    queue.set_defaults(handler=run)
    second = commands.add_parser('panel-second', help='optionele herbeoordeling door een nieuw team met Co-Director')
    second.add_argument('submission')
    second.set_defaults(handler=run)
    decision = commands.add_parser('panel-apply', help='verwerk de keuze van de Director als concept')
    decision.add_argument('case')
    decision.set_defaults(handler=run)


def run(workspace, args):
    if args.command == 'panel-second':
        folder, _, _ = prepare(workspace, args.submission, second=True)
        print(folder)
        return
    if args.command == 'panel-apply':
        state = apply(workspace, args.case)
        if review_store.needs_panel(state):
            print('Volledige panelbeoordeling vereist. Voer panel opnieuw uit.')
        print(f"Conceptrevisie {state['revision']} · {state['score']['totals']['earned']:g} punten · controleer feedback")
        return
    if args.group and args.question:
        raise ValueError('Kies voor losse vragen één inzending met --submission.')
    targets = ([r['submission_id'] for r in classwork.class_rows(workspace, args.group)]
               if args.group else [args.submission])
    for sid in targets:
        try:
            path, below, manual = prepare(workspace, sid, args.pass_percent, args.question)
        except ValueError as exc:
            if not args.group:
                raise
            print(sid, 'overgeslagen', exc)
            continue
        print(sid, 'onder slaaggrens' if below else '', path or 'geen panelvragen',
              'broncontrole: ' + ', '.join(manual) if manual else '')
