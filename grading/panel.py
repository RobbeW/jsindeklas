"""Private, revision-bound panels: round 1 (Director) and round 2 (Co-Director). Only they can propose a new draft."""

import re
import unicodedata

from grading import agreement, classwork, review_store, sampling, workflow
from grading.common import file_lock, read_json, write_json
from grading.evidence_policy import is_learner_evidence
from grading.intake import route_config
from grading.scenarios import load_for_submission


LEVELS = agreement.GRADERS
EMAIL = re.compile(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}')
# JavaScript comments and string/template literals (no regex literals; they rarely hold names).
LITERAL = re.compile(r"//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|`(?:\\.|[^`\\])*`", re.S)
PARTICLES = {'van', 'de', 'der', 'den', 'ten', 'ter', 'te', 'le', 'la', 'du', 'da', 'di', 'vanden', 'vander', 'von', 'el', 'al', 'het'}


def _literal(text, loose, strict):
    """Scrub one comment or string literal; `${...}` inside a template literal is code."""
    if not text.startswith('`'):
        return loose.subn('[naam]', text)
    parts, hits = [], 0
    for i, piece in enumerate(re.split(r'(\$\{[^}]*\})', text)):
        piece, n = (strict if i % 2 else loose).subn('[naam]', piece)
        parts.append(piece); hits += n
    return ''.join(parts), hits


def _plain(text):
    return unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode()


def name_tokens(names):
    """Name parts, with accent-free variants, plus account-like usernames built from the name parts."""
    tokens = set()
    for name in names:
        parts = [p for p in re.split(r'[\s\-]+', name or '') if p]
        words = [_plain(p).lower() for p in parts if re.fullmatch(r"[^\W\d_]+", _plain(p))]
        for part in parts:
            if len(part) >= 3 and part.lower() not in PARTICLES:
                tokens.update({part, _plain(part)} - {''})
        for i, first in enumerate(words):
            if len(first) >= 3 and first not in PARTICLES:
                for j, last in enumerate(words):
                    if i != j and len(last) >= 3 and last not in PARTICLES:
                        tokens.update(first + sep + last for sep in ('', '.', '_', '-'))
                        tokens.add(first[0] + last)
    return {t for t in tokens if len(t) >= 3}


def roster_names(workspace):
    """Every name known to the workspace: inventory learners and manifest entries (the class list)."""
    names, usernames = set(), set()
    for rel, key in (('intake/inventory.json', 'results'), ('intake/manifest.json', 'entries')):
        path = workflow.private_path(workspace, rel)
        if not path.exists():
            continue
        for row in read_json(path).get(key, []):
            learner = row.get('learner') or row
            for field in ('name', 'display_name', 'first_name', 'last_name'):
                if isinstance(learner.get(field), str):
                    names.add(learner[field])
            for field in ('username', 'account'):
                value = row.get(field) or learner.get(field)
                if isinstance(value, str) and value.strip() and not value.strip().isdecimal():
                    usernames.add(value.strip())
    return names, usernames


def submission_scrubber(workspace):
    """Return scrub(text) -> (text, replacements): known names, usernames and e-mail addresses become [naam]."""
    names, usernames = roster_names(workspace)
    tokens = name_tokens(names) | usernames
    alternation = '|'.join(re.escape(t) for t in sorted(tokens, key=lambda t: (-len(t), t)))
    body = r'(?<!Math\.)(?<![\w])(?:' + alternation + r')(?![\w])'
    # Comments and string literals: any capitalisation. Code: only as written, so `max(` or `let mark`
    # stay readable for the graders when a learner is called Max or Mark.
    loose = re.compile(body, re.IGNORECASE) if tokens else None
    strict = re.compile(body) if tokens else None

    def scrub(text, source=True):
        """source=False: plain text (scenario output, notes), filtered in any capitalisation."""
        text, emails = EMAIL.subn('[naam]', text)
        if not tokens:
            return text, emails
        if not source:
            text, hits = loose.subn('[naam]', text)
            return text, emails + hits
        out, hits, last = [], 0, 0
        for m in LITERAL.finditer(text):
            code, n = strict.subn('[naam]', text[last:m.start()])
            lit, k = _literal(m.group(), loose, strict)
            out += [code, lit]; hits += n + k; last = m.end()
        code, n = strict.subn('[naam]', text[last:])
        out.append(code)
        return ''.join(out), emails + hits + n

    return scrub


def select_questions(snapshot, threshold, flags):
    if not 0 < threshold <= 100:
        raise ValueError('Slaaggrens moet tussen 0 en 100 liggen.')
    totals = snapshot['score']['totals']
    below = not totals['pending'] and totals['earned'] * 100 < threshold * totals['maximum']
    risky = review_store.at_risk(snapshot)
    selected = set(flags)
    for c in snapshot['score']['criteria']:
        points = c['effective_points']
        if below or risky or points is None or 0 < points < c['effective_max']:
            selected.add(c['question_id'])
    return selected, below or risky


def first_decision(workspace, snapshot):
    receipt = snapshot.get('panel')
    if not receipt or receipt['round'] != 1:
        raise ValueError('Eerst een actuele beslissing van de Director vereist.')
    path = workflow.private_path(workspace, f"panel/{receipt['case']}/audit-{receipt['digest']}.json")
    audit = read_json(path)
    if review_store._fingerprint(audit['replies']) != receipt['digest']:
        raise ValueError('Gewijzigd advies van het eerste panel.')
    return audit['replies']


def sample_of(workspace, snapshot):
    return sampling.load(workspace, (snapshot.get('binding') or {}).get('submission_id'))


def round2_reasons(workspace, snapshot):
    """Dutch reasons why round 2 is due (contract C5): at risk after round 1, a major round-1 case, drawn in the class
    sample, or listed in its blind focus. A teacher request is explicit (`panel-second`) and has no reason here."""
    return review_store.round2_reasons(snapshot, sample_of(workspace, snapshot))


def round2_open(workspace, snapshot):
    """The due reasons that still block approval (empty once round 2 is applied or waived, or after approval)."""
    return [] if snapshot['approval'] else review_store.round2_open(snapshot, round2_reasons(workspace, snapshot))


def packet(workspace, sid, context, snapshot, threshold, flags, second=False):
    """Return (grader packet, Director context, below, manual). Graders never see the draft points or round 1."""
    if snapshot['approval'] or not snapshot['marks']:
        raise ValueError('Alleen niet-goedgekeurde concepten kunnen naar het panel.')
    rubric, row = context['rubric'], context['row']
    selected, below = select_questions(snapshot, threshold, flags)
    sample = sample_of(workspace, snapshot)
    wide = review_store.needs_panel(snapshot) or (sample['chosen'] and not second)
    if second:
        if snapshot.get('round2'):
            raise ValueError('Er is al een tweede ronde toegepast voor deze inzending; er volgt geen derde agentronde.')
        previous = first_decision(workspace, snapshot)[-1]['questions']
        if review_store.needs_panel(snapshot):
            raise ValueError('Rond eerst de verplichte volledige panelbeoordeling af.')
        found = review_store.round2_findings(snapshot, sample)
        narrow = (found['major'] or found['focus']) and not found['at_risk'] and not found['sampled']
        wide = not narrow
        selected = set(found['major']) | set(found['focus']) | set(flags)
    if wide:
        selected = set(rubric['questions'])
    if selected - rubric['questions'].keys():
        raise ValueError('Onbekende vraag voor deze versie.')
    config = route_config(row['binding'], row['route_fingerprint'])
    code = {e['question_id']: e for e in context['baseline']['evidence']
            if e['kind'] == 'code' and is_learner_evidence(e) and e.get('quote', '').strip()}
    if wide:
        for item in context['baseline']['evidence']:
            if item['kind'] == 'code' and item['state'] == 'proven_blank' and snapshot['source_attestation']:
                code[item['question_id']] = dict(item, quote='[Door leerkracht te controleren: leeg antwoord, alleen 0 toegestaan]')
    scenarios = (load_for_submission(workspace, sid) or {}).get('questions', {})
    scrub = submission_scrubber(workspace)
    questions, draft = {}, {}
    for q in config['questions']:
        key = q['id']
        if key not in selected or key not in code:
            continue
        result = scenarios.get(key, {})
        questions[key] = {
            'assignment': q.get('starter') or q['prompt'], 'rubric': rubric['questions'][key],
            'code': scrub(code[key]['quote'])[0],
            'scenario_summary': {k: result[k] for k in ('status', 'passed', 'total') if k in result}}
        draft[key] = {c['criterion_id'].split('.')[-1]: c['effective_points']
                      for c in snapshot['score']['criteria'] if c['question_id'] == key}
    body = {'criteria': rubric['criteria'], 'questions': questions}
    extra = {'draft': draft}
    if second:  # only the Co-Director sees the round-1 decision; the graders' packet stays blind
        extra['round1'] = {'case': snapshot['panel']['case'], 'classes': snapshot['panel'].get('classes', {}),
                           'decision': scrub_text(previous, scrub)}
    case = review_store._fingerprint([snapshot['baseline_sha256'], snapshot['revision'], threshold, flags, body, extra])
    return {'case': case, **body}, {'case': case, **extra}, below, sorted(selected - questions.keys())


def scrub_text(value, scrub):
    if isinstance(value, dict):
        return {key: scrub_text(item, scrub) for key, item in value.items()}
    if isinstance(value, list):
        return [scrub_text(item, scrub) for item in value]
    return scrub(value, source=False)[0] if isinstance(value, str) else value


def context_name(second):
    return 'codirector-context.json' if second else 'director-context.json'


def prepare(workspace, sid, threshold=None, flags=(), *, second=False):
    flags = sorted(set(flags))
    with file_lock(workflow.private_path(workspace, 'intake/.lock')):
        context, snapshot = classwork._state(workspace, sid)
        if threshold is None:
            threshold = snapshot['pass_percent']
        threshold = float(threshold)
        if not second and not flags and snapshot.get('panel') and not review_store.needs_panel(snapshot):
            return None, False, []
        body, director_context, below, manual = packet(workspace, sid, context, snapshot, threshold, flags, second)
        if not body['questions']:
            return None, below, manual
        folder = workflow.private_path(workspace, 'panel/' + body['case'])
        write_json(folder / 'private.json', {'submission': sid, 'threshold': threshold, 'flags': flags,
                                            'revision': snapshot['revision'], 'second': second, 'manual': manual, 'below': below})
        write_json(folder / 'packet.json', body)
        write_json(folder / context_name(second), director_context)
        template = {'case': body['case'], 'actor': '', 'model': '', 'effort': '', 'questions': {
            q: {'points': dict.fromkeys(body['criteria']), 'reason': '', 'dissent': ''} for q in body['questions']}}
        write_json(folder / 'template.json', template)
        return folder, below, manual


def validate(reply, body):
    if (not isinstance(reply, dict) or reply.get('case') != body['case']
            or not isinstance(reply.get('actor'), str) or not reply['actor'].strip()
            or not isinstance(reply.get('questions'), dict)
            or reply['questions'].keys() != body['questions'].keys()):
        raise ValueError('Onvolledig of verouderd paneladvies.')
    if any(not isinstance(reply.get(k, ''), str) for k in ('model', 'effort')):
        raise ValueError('Model en inspanning moeten tekst zijn.')
    for decision in reply['questions'].values():
        if (not isinstance(decision, dict) or not isinstance(decision.get('reason'), str)
                or not decision['reason'].strip() or not isinstance(decision.get('points'), dict)
                or decision['points'].keys() != body['criteria'].keys()
                or not isinstance(decision.get('dissent', ''), str)):
            raise ValueError('Geef per oefening vier scores en een motivering.')
        for name, value in decision['points'].items():
            if type(value) not in (int, float) or value not in body['criteria'][name]['levels']:
                raise ValueError('Score valt buiten de sleutel.')


def classify_questions(body, graders, director):
    """C3 per question: {question_id: unanimous | disputed | major}."""
    levels = {name: criterion['levels'] for name, criterion in body['criteria'].items()}
    return {qid: agreement.classify(levels, {n: r['questions'][qid]['points'] for n, r in graders.items()},
                                    director['questions'][qid]['points'])
            for qid in body['questions']}


def apply(workspace, case):
    if len(case) != 64 or any(c not in '0123456789abcdef' for c in case):
        raise ValueError('Ongeldig panelnummer.')
    folder = workflow.private_path(workspace, 'panel/' + case)
    with file_lock(workflow.private_path(workspace, 'intake/.lock')):
        meta = read_json(folder / 'private.json')
        sid = meta['submission']
        context, snapshot = classwork._state(workspace, sid)
        second = meta.get('second', False)
        body, director_context, _, _ = packet(workspace, sid, context, snapshot, meta['threshold'], meta['flags'], second)
        if (body['case'] != case or body != read_json(folder / 'packet.json') or not body['questions']
                or director_context != read_json(folder / context_name(second))):
            raise ValueError('Verouderd of gewijzigd dossier. Maak een nieuw panel.')
        lead = 'codirector' if second else 'director'
        roles = (*LEVELS, lead)
        replies = [read_json(folder / f'{name}.json') for name in roles]
        for reply in replies:
            validate(reply, body)
        if len({r['actor'].strip().casefold() for r in replies}) != 4:
            raise ValueError('Drie verschillende beoordelaars en een afzonderlijke Director vereist.')
        if second:
            actors = {r['actor'].strip().casefold() for r in first_decision(workspace, snapshot)}
            if any(r['actor'].strip().casefold() in actors for r in replies):
                raise ValueError('Tweede panel vereist vier nieuwe beoordelaars.')
        director = replies[-1]
        classes = classify_questions(body, dict(zip(LEVELS, replies)), director)
        for qid, label in classes.items():
            if (agreement.needs_dissent(label)
                    and len(director['questions'][qid].get('dissent', '').strip()) < agreement.MIN_DISSENT):
                raise ValueError(f'Vraag {qid} is {label}: de Director moet een afwijkende mening (dissent) van minstens '
                                 f'{agreement.MIN_DISSENT} tekens schrijven.')
        marks = {m['criterion_id']: m for m in snapshot['marks']}
        for qid, decision in director['questions'].items():
            for name, points in decision['points'].items():
                cid = f'{qid}.{name}'
                if marks.get(cid, {}).get('points') == points:
                    continue
                marks[cid] = {'criterion_id': cid, 'points': points, 'evidence_ids': [qid + ':code'],
                              'rationale': decision['reason']}
        tagged = [{'role': role, **reply} for role, reply in zip(roles, replies)]
        digest = review_store._fingerprint(tagged)
        write_json(folder / f'audit-{digest}.json', {'case': case, 'round': 2 if second else 1, 'replies': tagged,
                                                      'classes': classes, 'counts': agreement.counts(classes)})
        receipt = {'case': case, 'digest': digest, 'round': 2 if second else 1,
                   'full': body['questions'].keys() == context['rubric']['questions'].keys(),
                   'classes': classes}
        if second:
            first = snapshot['panel']
            receipt.update(first_case=first['case'], first_classes=first.get('classes', {}))
            # A reread that covers the whole first round keeps the first round's completeness.
            receipt['full'] = receipt['full'] or bool(first.get('full') and first.get('classes', {}).keys() <= body['questions'].keys())
        return review_store.mutate(context['state_path'], context['baseline'], context['rubric'],
                                   snapshot['revision'], director['actor'], f'Panel {case} · advies {digest}',
                                   'marks', {'marks': list(marks.values()), 'checked_ids': []}, receipt=receipt)


def waive(workspace, sid, confirmed_by, reason):
    """Teacher waiver of a due round 2. Appended to the review history and never rewritten (contract C5)."""
    if not isinstance(confirmed_by, str) or len(confirmed_by.strip()) < 2 or not isinstance(reason, str) or len(reason.strip()) < agreement.MIN_DISSENT:
        raise ValueError(f'Geef --confirmed-by en een --reason van minstens {agreement.MIN_DISSENT} tekens.')
    with file_lock(workflow.private_path(workspace, 'intake/.lock')):
        context, snapshot = classwork._state(workspace, sid)
        if snapshot['approval']:
            raise ValueError('Dit dossier is al goedgekeurd; er is niets vrij te stellen.')
        if review_store.round2_applied(snapshot) or review_store.round2_waived(snapshot):
            raise ValueError('Voor deze inzending is ronde 2 al toegepast of vrijgesteld.')
        reasons = round2_reasons(workspace, snapshot)
        if not reasons:
            raise ValueError('Voor deze inzending is geen ronde 2 verplicht.')
        return review_store.mutate(context['state_path'], context['baseline'], context['rubric'], snapshot['revision'],
                                   confirmed_by.strip(), f'Ronde 2 vrijgesteld: {reason.strip()}', 'round2-waive',
                                   {'confirmed_by': confirmed_by.strip(), 'reason': reason.strip(), 'reasons': reasons})


def add_commands(commands):
    queue = commands.add_parser('panel', help='maak besloten dossiers voor drie onafhankelijke adviezen')
    targets = queue.add_mutually_exclusive_group(required=True)
    targets.add_argument('--class', dest='group')
    targets.add_argument('--submission')
    queue.add_argument('--question', action='append', default=[])
    queue.add_argument('--pass-percent', type=float, help='extra selectiegrens, verlaagt de verplichte grens uit de sleutel niet')
    queue.set_defaults(handler=run)
    sample = commands.add_parser('panel-sample', help='trek de gelaagde en blinde steekproef van een klas (ronde 2)')
    sample.add_argument('--class', dest='group', required=True)
    sample.add_argument('--seed', default='v1')
    sample.add_argument('--sample-size', type=int, help='standaard max(1, afgerond n/3)')
    sample.add_argument('--per-question', type=int, default=6, help='extra eenduidige gevallen per focusvraag (standaard 6, 0 = geen)')
    sample.add_argument('--replace', action='store_true', help='trek bewust opnieuw; de oude steekproef blijft bewaard')
    sample.add_argument('--reason', help='reden voor --replace, minstens 10 tekens')
    sample.set_defaults(handler=run)
    second = commands.add_parser('panel-second', help='ronde 2: nieuw blind team en Co-Director (verplicht wanneer due)')
    second.add_argument('submission')
    second.add_argument('--question', action='append', default=[], help='extra vraag voor de herlezing')
    second.set_defaults(handler=run)
    waiver = commands.add_parser('panel-waive', help='alleen de leerkracht: stel een verplichte ronde 2 vrij met naam en reden')
    waiver.add_argument('--submission', required=True)
    waiver.add_argument('--confirmed-by', required=True)
    waiver.add_argument('--reason', required=True, help='minstens 10 tekens')
    waiver.set_defaults(handler=run)
    decision = commands.add_parser('panel-apply', help='verwerk de keuze van de (Co-)Director als concept')
    decision.add_argument('case')
    decision.set_defaults(handler=run)


def run(workspace, args):
    if args.command == 'panel-sample':
        record = sampling.draw(workspace, args.group, args.seed, args.sample_size, args.per_question, args.replace, args.reason)
        print(f"Steekproef klas {args.group} · {len(record['chosen'])} van {len(record['membership'])} getrokken "
              f"(gemiddelde {record['mean']:.1f}, SD {record['population_sd']:.1f})")
        for band in record['bands']:
            print(f"  {band['label']}: {band['sample']} van {band['population']}")
        if record['focus_questions']:
            print('Blinde focus: ' + ', '.join(record['focus_questions']) + f" · {sum(map(len, record['focus'].values()))} extra gevallen")
        print(sampling.sample_path(workspace, args.group))
        return
    if args.command == 'panel-waive':
        state = waive(workspace, args.submission, args.confirmed_by, args.reason)
        print(f"Ronde 2 vrijgesteld door {args.confirmed_by.strip()} · revisie {state['revision']}")
        return
    if args.command == 'panel-second':
        folder, _, manual = prepare(workspace, args.submission, flags=args.question, second=True)
        print(folder, 'broncontrole: ' + ', '.join(manual) if manual else '')
        return
    if args.command == 'panel-apply':
        state = apply(workspace, args.case)
        if review_store.needs_panel(state):
            print('Volledige panelbeoordeling vereist. Voer panel opnieuw uit.')
        counts = agreement.counts(state['panel']['classes'])
        print('Overeenstemming: ' + ' · '.join(f'{n} {label}' for label, n in counts.items()))
        print(f"Conceptrevisie {state['revision']} · {state['score']['totals']['earned']:g} punten · controleer feedback")
        return
    if args.group and args.question:
        raise ValueError('Kies voor losse vragen één inzending met --submission.')
    targets = ([r['submission_id'] for r in classwork.class_rows(workspace, args.group)]
               if args.group else [args.submission])
    for sid in targets:
        try:
            path, below, manual = prepare(workspace, sid, args.pass_percent, args.question)
            due = round2_open(workspace, classwork._state(workspace, sid)[1])
        except ValueError as exc:
            if not args.group:
                raise
            print(sid, 'overgeslagen', exc)
            continue
        print(sid, 'onder slaaggrens' if below else '', path or 'geen panelvragen',
              'broncontrole: ' + ', '.join(manual) if manual else '',
              'ronde 2 verplicht: ' + '; '.join(due) if due else '')
