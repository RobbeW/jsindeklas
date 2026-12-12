"""Stratified and blind sampling of a class (review contract, rule C6).

The pure functions are a port of Delphi's `score_bands` and `ranked` and must reproduce the shared vectors
(`tests/grading/fixtures/stratified_vectors.json`) exactly. `draw` keeps the result in a private file next to the panels.
"""
import hashlib
import json
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from fractions import Fraction
from statistics import mean, pstdev

from grading import review_store, workflow
from grading.common import file_lock, read_json, write_json

FORMAT = 'jsik-sample-v1'
CUTS = (-2, -1, 0, 1, 2)
BANDS = ('onder -2 SD', '-2 tot -1 SD', '-1 SD tot gemiddelde',
         'gemiddelde tot +1 SD', '+1 tot +2 SD', 'vanaf +2 SD')
MIN_REASON = 10
ARCHIVE = re.compile(r'-[0-9a-f]{64}\.json$')


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def ranked(values, seed):
    return sorted(values, key=lambda value: _digest([seed, value]))


def default_sample_size(n):
    return max(1, round(n / 3))


def score_bands(totals, sample_size, seed):
    """Use population SD and proportional largest-remainder allocation."""
    average = mean(totals.values())
    sd = pstdev(totals.values())
    membership = {sid: bisect_right(CUTS, (score - average) / sd if sd else 0)
                  for sid, score in totals.items()}
    population = Counter(membership.values())
    quotas = [Fraction(sample_size * population[i], len(totals)) for i in range(len(BANDS))]
    seats = [int(quota) for quota in quotas]
    order = sorted(range(len(BANDS)), key=lambda i: (-(quotas[i] - seats[i]), -population[i], i))
    for i in order[:sample_size - sum(seats)]:
        seats[i] += 1
    # Give a small populated band a place when the size allows full band coverage.
    if sample_size >= len(population):
        for i in sorted(population):
            if not seats[i]:
                donor = max((j for j in population if seats[j] > 1), key=lambda j: (seats[j] - quotas[j], seats[j], -j))
                seats[donor] -= 1
                seats[i] += 1
    chosen = set()
    for i, count in enumerate(seats):
        chosen.update(ranked([sid for sid, band in membership.items() if band == i], seed)[:count])
    return chosen, {'mean': average, 'population_sd': sd, 'membership': membership,
                    'bands': [{'label': label, 'population': population[i], 'sample': seats[i]}
                              for i, label in enumerate(BANDS)]}


def focus_questions(classes, count=2):
    """The questions with the highest share of disputed + major round-1 cases (ties by id)."""
    total, disputed = Counter(), Counter()
    for per_question in classes.values():
        for qid, label in per_question.items():
            total[qid] += 1
            disputed[qid] += label != 'unanimous'
    return sorted(total, key=lambda qid: (-Fraction(disputed[qid], total[qid]), qid))[:count]


def blind_focus(classes, full, excluded, questions, per_question, seed):
    """{student: [question]}: up to `per_question` unanimous cases per focus question, alternating full-marks status.

    classes: {student: {question: class}}; full: {(student, question): bool}; excluded: students that get round 2 anyway.
    """
    picks = defaultdict(list)
    for qid in questions:
        groups = defaultdict(list)
        for sid, per in classes.items():
            if sid not in excluded and per.get(qid) == 'unanimous':
                groups[bool(full.get((sid, qid)))].append(sid)
        lines = [ranked(groups[group], [seed, qid]) for group in sorted(groups)]
        mixed = [sid for depth in range(max(map(len, lines), default=0)) for line in lines for sid in line[depth:depth + 1]]
        for sid in mixed[:per_question]:
            picks[sid].append(qid)
    return {sid: sorted(found) for sid, found in picks.items()}


def sample_path(workspace, class_id):
    if not isinstance(class_id, str) or not re.fullmatch(r'[\w.-]+', class_id):
        raise ValueError('Ongeldige klas.')
    return workflow.private_path(workspace, f'panel/sample-{class_id}.json')


def load(workspace, submission_id):
    """{'chosen': bool, 'focus': [question ids]} for one submission, from the class sample files (archives are ignored)."""
    folder = workflow.private_path(workspace, 'panel')
    found = {'chosen': False, 'focus': []}
    for path in sorted(folder.glob('sample-*.json')) if folder.is_dir() else []:
        if ARCHIVE.search(path.name):
            continue
        record = read_json(path)
        if record.get('format') != FORMAT:
            continue
        found['chosen'] |= submission_id in record.get('chosen', [])
        found['focus'] += record.get('focus', {}).get(submission_id, [])
    found['focus'] = sorted(set(found['focus']))
    return found


def draw(workspace, class_id, seed='v1', sample_size=None, per_question=6, replace=False, reason=None):
    """Draw and persist the class sample. An existing sample is never redrawn silently."""
    from grading import classwork
    path = sample_path(workspace, class_id)
    if type(per_question) is not int or per_question < 0:
        raise ValueError('Kies een aantal extra eenduidige gevallen van 0 of meer.')
    with file_lock(workflow.private_path(workspace, 'intake/.lock')):
        rows = classwork.class_rows(workspace, class_id)
        states = {row['submission_id']: classwork._state(workspace, row['submission_id'])[1] for row in rows}
        totals = {sid: snapshot['score']['totals'] for sid, snapshot in states.items()}
        pending = sorted(sid for sid, total in totals.items() if total['pending'])
        if pending:
            raise ValueError(f'Vul de open punten in voordat je een steekproef trekt ({len(pending)} inzendingen met open punten).')
        size = default_sample_size(len(states)) if sample_size is None else sample_size
        if type(size) is not int or not 1 <= size <= len(states):
            raise ValueError('Kies een steekproefgrootte tussen 1 en het aantal inzendingen.')
        old = None
        if path.exists():
            if not replace:
                raise ValueError(f'Er is al een steekproef voor klas {class_id}. Gebruik --replace met --reason om bewust opnieuw te trekken.')
            if not isinstance(reason, str) or len(reason.strip()) < MIN_REASON:
                raise ValueError(f'Geef met --reason minstens {MIN_REASON} tekens uitleg om de steekproef te vervangen.')
            old = path.read_bytes()
        elif replace:
            raise ValueError('Er is nog geen steekproef om te vervangen.')
        chosen, details = score_bands({sid: total['earned'] for sid, total in totals.items()}, size, seed)
        classes = {sid: review_store.round1_classes(snapshot) for sid, snapshot in states.items()}
        classes = {sid: per for sid, per in classes.items() if per}
        full = {(sid, c['question_id']): True for sid, snapshot in states.items() for c in snapshot['score']['criteria']}
        for sid, snapshot in states.items():
            for c in snapshot['score']['criteria']:
                if c['effective_points'] != c['effective_max']:
                    full[sid, c['question_id']] = False
        excluded = set(chosen) | {sid for sid, snapshot in states.items()
                                  if snapshot['approval'] or review_store.at_risk(snapshot)}
        questions = focus_questions(classes) if per_question else []
        focus = blind_focus(classes, full, excluded, questions, per_question, seed)
        record = {'format': FORMAT, 'class_id': class_id, 'seed': seed, 'sample_size': size, 'mean': details['mean'],
                  'population_sd': details['population_sd'], 'bands': details['bands'],
                  'membership': details['membership'], 'chosen': sorted(chosen),
                  'revisions': {sid: snapshot['revision'] for sid, snapshot in states.items()},
                  'per_question': per_question, 'focus_questions': questions, 'focus': focus}
        if old is not None:
            digest = hashlib.sha256(old).hexdigest()
            archive = path.with_name(f'sample-{class_id}-{digest}.json')
            if not archive.exists():
                archive.write_bytes(old)
            record['replaced'] = {'sha256': digest, 'reason': reason.strip()}
        write_json(path, record)
    return record
