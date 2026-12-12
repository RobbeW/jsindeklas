"""Offline learner feedback dashboard: one self-contained HTML page for a whole assessment.

Ported from the Blockly in de Klas chapter-2 dashboard and bound to this grader's review store:

* the class overview holds only aggregates (percentages per class, per exercise and per aspect);
* every learner's feedback card is encrypted with AES-GCM under a key derived with
  PBKDF2-SHA256 from first name, last name and birth date (taken from a teacher roster).

The card content is the same as ``feedbackkaart.pdf``: score, criterion summary, strength,
werkpunten with "Probeer dit" and practice, points per exercise and the deductions. Only
reviews with a current approval are included unless ``include_pending`` is set (preview).
Last names, roster ids, source paths, rationales and evidence never enter the page. The
private match report goes to ``reports/teacher/<page>-koppeling.json`` in the workspace, never next to the page.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import re
import statistics
import unicodedata
from datetime import date, datetime
from pathlib import Path, PurePosixPath

from grading import workflow
from grading.common import read_json, write_json

TEMPLATE = Path(__file__).with_name('template.html')
DATA_MARKER = '/*__DASHBOARD_DATA__*/null'
ITERATIONS = 210_000
TITLE = 'Toets Hoofdstuk 3 · De Selectie'
ASPECTS = (('functioneel', 'Functioneel'), ('leesbaar', 'Leesbaar'),
           ('programmeerconcept', 'Programmeerconcept'), ('wiskundeconcept', 'Wiskundeconcept'))

ROSTER_COLUMNS = {
    'class': ('klas', 'klasnaam', 'klasgroep', 'groep', 'class'),
    'first': ('voornaam', 'roepnaam', 'firstname', 'first'),
    'last': ('achternaam', 'familienaam', 'naam', 'lastname', 'last', 'surname'),
    'birth': ('geboortedatum', 'geboortedag', 'geboorte', 'birthdate', 'dateofbirth', 'dob', 'birth'),
}


# ---------------------------------------------------------------- identity

def normalize_identity(value: str) -> str:
    """Mirror of the page's normalizeIdentity(); both sides must agree byte for byte."""
    value = unicodedata.normalize('NFKD', str(value).lower())
    value = ''.join(ch for ch in value if not unicodedata.category(ch).startswith('M'))
    value = value.replace('’', "'").replace('ß', 'ss').replace('ς', 'σ')
    return re.sub(r'\s+', ' ', value.strip())


def _tokens(value: str) -> tuple[str, ...]:
    return tuple(sorted(t for t in re.split(r"[\s\-']+", normalize_identity(value)) if t))


def _class_key(value: str) -> str:
    return re.sub(r'\s+', '', normalize_identity(value or ''))


def parse_birth(value: str) -> str:
    text = str(value).strip()
    for pattern in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%Y/%m/%d', '%d/%m/%y', '%d-%m-%y'):
        try:
            parsed = datetime.strptime(text, pattern).date()
        except ValueError:
            continue
        if parsed.year < 1990 or parsed > date.today():
            break
        return parsed.isoformat()
    raise ValueError(f'onleesbare geboortedatum {text!r}')


def _header_key(value: str) -> str:
    return re.sub(r'[^a-z]', '', normalize_identity(value))


# ---------------------------------------------------------------- roster

def _docx_paragraphs(path: Path) -> list[str]:
    import zipfile
    from html import unescape

    xml = zipfile.ZipFile(path).read('word/document.xml').decode('utf-8')
    paragraphs = (unescape(re.sub(r'<[^>]+>', '', p)).strip()
                  for p in re.findall(r'<w:p[ >].*?</w:p>', xml, re.S))
    return [p for p in paragraphs if p]


def load_profile_docx(path: Path) -> list[dict]:
    """Read a Smartschool 'Profiel' export: per learner a title line ending in the class,
    then 'Persoonlijke gegevens' with Voornaam, Naam and Geboortedatum label/value pairs."""
    paragraphs = _docx_paragraphs(path)
    roster, errors = [], []
    starts = [i for i, p in enumerate(paragraphs) if p == 'Persoonlijke gegevens']
    for number, start in enumerate(starts, start=1):
        klass = None
        for j in range(start - 1, max(-1, start - 30), -1):
            match = re.search(r'\b(\d\s?ST\w*?\d)\s*$', paragraphs[j], re.I)
            if match:
                klass = match.group(1).replace(' ', '')
                break
        fields = {}
        for j in range(start + 1, min(len(paragraphs) - 1, start + 12)):
            label = paragraphs[j]
            if label in ('Voornaam', 'Naam', 'Geboortedatum') and label not in fields:
                fields[label] = paragraphs[j + 1]
        where = f'{Path(path).name}, leerling {number}'
        if not klass or len(fields) < 3:
            errors.append(f'{where}: klas, voornaam, naam of geboortedatum niet gevonden')
            continue
        try:
            birth = parse_birth(fields['Geboortedatum'])
        except ValueError as exc:
            errors.append(f'{where}: {exc}')
            continue
        roster.append({'class': klass, 'first': fields['Voornaam'], 'last': fields['Naam'],
                       'birth': birth, 'row': where})
    if errors:
        raise ValueError('Profielexport niet bruikbaar: ' + '; '.join(errors[:12]))
    if not roster:
        raise ValueError(f'Geen leerlingprofielen gevonden in {Path(path).name}.')
    return roster


def _load_roster_csv(path: Path) -> list[dict]:
    """Teacher roster (CSV; ';', ',' or tab) with class, first name, last name and birth date."""
    raw = Path(path).read_bytes()
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('cp1252')
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=';,\t')
    except csv.Error:
        class dialect(csv.excel):
            delimiter = ';'
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        raise ValueError('De klaslijst is leeg.')
    header = [_header_key(cell) for cell in rows[0]]
    columns = {}
    for field, names in ROSTER_COLUMNS.items():
        for name in names:
            if name in header:
                columns[field] = header.index(name)
                break
    missing = [field for field in ROSTER_COLUMNS if field not in columns]
    if missing:
        labels = {'class': 'Klas', 'first': 'Voornaam', 'last': 'Achternaam', 'birth': 'Geboortedatum'}
        raise ValueError('De klaslijst mist de kolom(men): ' + ', '.join(labels[m] for m in missing) + '.')
    roster, errors = [], []
    for number, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        try:
            entry = {field: row[index].strip() for field, index in columns.items()}
        except IndexError:
            errors.append(f'rij {number}: te weinig kolommen')
            continue
        if not all(entry[field] for field in ('class', 'first', 'last', 'birth')):
            errors.append(f'rij {number}: lege cel')
            continue
        try:
            entry['birth'] = parse_birth(entry['birth'])
        except ValueError as exc:
            errors.append(f'rij {number}: {exc}')
            continue
        entry['row'] = f'{Path(path).name}, rij {number}'
        roster.append(entry)
    if errors:
        raise ValueError('Klaslijst niet bruikbaar: ' + '; '.join(errors[:12]) + (' …' if len(errors) > 12 else ''))
    return roster


def load_roster(path: Path) -> list[dict]:
    """Roster from a CSV, a Smartschool profile .docx, or a folder holding several of them.

    Identical learners (same class, names and birth date, e.g. a file exported twice) are kept once.
    """
    path = Path(path).expanduser()
    if path.is_dir():
        files = sorted(p for p in path.rglob('*') if p.suffix.lower() in ('.csv', '.docx')
                       and not p.name.startswith(('~$', '.')))
        if not files:
            raise ValueError(f'Geen .csv- of .docx-klaslijsten in {path}.')
        rows = [row for file in files for row in load_roster(file)]
    elif path.suffix.lower() == '.docx':
        rows = load_profile_docx(path)
    elif path.is_file():
        rows = _load_roster_csv(path)
    else:
        raise ValueError(f'Klaslijst niet gevonden: {path}')
    unique, seen = [], set()
    for row in rows:
        key = (_class_key(row['class']), normalize_identity(row['first']), normalize_identity(row['last']), row['birth'])
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique


def match_roster(learners: list[dict], roster: list[dict]):
    """Pair each learner with exactly one roster row in the same class by name tokens.

    ``learners`` are dicts with ``classes`` (keys that may name the class) and ``names``
    (spellings in order of trust: LMS folder, report name, cover name). Exact token-set
    equality wins; otherwise one side's tokens must contain the other's (extra middle
    names) and the candidate must be unique in that class. Two learners that land on the
    same roster row (a first attempt and a resit) are both returned as conflicts.
    """
    by_class: dict[str, list[dict]] = {}
    for entry in roster:
        by_class.setdefault(_class_key(entry['class']), []).append(entry)
    chosen_for = []
    for learner in learners:
        candidates = []
        for klass in dict.fromkeys(_class_key(c) for c in learner['classes'] if c):
            candidates.extend(by_class.get(klass, []))
        chosen = None
        for raw in learner['names']:
            name = _tokens(raw or '')
            if not name:
                continue
            full = lambda e: _tokens(e['first'] + ' ' + e['last'])
            exact = [e for e in candidates if full(e) == name]
            loose = [e for e in candidates if set(full(e)) <= set(name) or set(name) <= set(full(e))]
            hit = exact if len(exact) == 1 else (loose if not exact and len(loose) == 1 else [])
            if hit:
                chosen = hit[0]
                break
        chosen_for.append(chosen)
    counts: dict[int, int] = {}
    for entry in chosen_for:
        if entry is not None:
            counts[id(entry)] = counts.get(id(entry), 0) + 1
    pairs, unmatched, conflicts, used = [], [], [], set()
    for learner, entry in zip(learners, chosen_for):
        if entry is None:
            unmatched.append(learner)
        elif counts[id(entry)] > 1:
            conflicts.append((learner, entry))
        else:
            used.add(id(entry))
            pairs.append((learner, entry))
    without_review = [e for e in roster if id(e) not in used]
    return pairs, unmatched, conflicts, without_review


# ---------------------------------------------------------------- card data

def _round(value, digits=2):
    return None if value is None else round(float(value) + 0.0, digits)


def _pct(earned, maximum):
    return None if not maximum else round(100 * float(earned) / float(maximum), 1)


def _num(value):
    return f'{value:g}'.replace('.', ',')


def _short_q(question_id):
    match = re.search(r'^kerstexamen2026_(a|b|c)-ex(\d+)$', question_id, re.I)
    if match:
        return f"{match.group(1).upper()}{int(match.group(2))}"
    return str(int(question_id.rsplit('ex', 1)[-1])) if re.search(r'ex\d+$', question_id) else question_id


def _label(question_id, titles):
    title = titles.get(question_id, question_id)
    label = re.sub(r'^\s*\d+\s*[.:]\s*', '', title)
    match = re.search(r'^kerstexamen2026_(a|b|c)-ex\d+$', question_id, re.I)
    return f"Versie {match.group(1).upper()} · {label}" if match else label


def card_data(snapshot: dict, approved: bool) -> dict:
    """Learner-safe content of the feedback card (same sources as feedbackkaart.pdf)."""
    from grading.practice import PRACTICE
    from grading.reports import QUESTION_TITLES, _criterion_label, _observation

    criteria = snapshot['score']['criteria']
    totals = snapshot['score']['totals']
    by_id = {c['criterion_id']: c for c in criteria}
    earned, loss, pending, maximum = (totals[k] for k in ('earned', 'loss', 'pending', 'maximum'))
    questions = []
    for qid in dict.fromkeys(c['question_id'] for c in criteria):
        group = [c for c in criteria if c['question_id'] == qid]
        q_earned = sum(c['effective_points'] for c in group if c['effective_points'] is not None)
        q_pending = sum(c['effective_max'] for c in group if c['effective_points'] is None)
        q_max = sum(c['effective_max'] for c in group)
        questions.append({'q': _short_q(qid), 'label': _label(qid, QUESTION_TITLES), 'earned': _round(q_earned),
                          'max': _round(q_max), 'loss': _round(q_max - q_earned - q_pending),
                          'pendingPoints': _round(q_pending), 'pending': bool(q_pending),
                          'percent': None if q_pending else _pct(q_earned, q_max)})
    aspects = []
    for suffix, label in ASPECTS:
        group = [c for c in criteria if c['criterion_id'].endswith('.' + suffix)]
        if not group:
            continue
        a_earned = sum(c['effective_points'] for c in group if c['effective_points'] is not None)
        a_pending = sum(c['effective_max'] for c in group if c['effective_points'] is None)
        a_max = sum(c['effective_max'] for c in group)
        aspects.append({'key': suffix, 'label': label, 'earned': _round(a_earned), 'max': _round(a_max),
                        'pendingPoints': _round(a_pending),
                        'percent': None if a_pending else _pct(a_earned, a_max)})
    losses = []
    for c in criteria:
        points, limit = c['effective_points'], c['effective_max']
        if points is not None and points < limit:
            losses.append({'label': f"{_short_q(c['question_id'])}. {_label(c['question_id'], QUESTION_TITLES)} · "
                                    f"{_criterion_label(c)}",
                           'earned': _round(points), 'max': _round(limit), 'loss': _round(limit - points)})
    werkpunten = []
    for item in snapshot['feedback']['priorities']:
        qid = by_id[item['criterion_id']]['question_id']
        practice = PRACTICE.get(item.get('practice_id') or '', {}).get('label')
        werkpunten.append({'title': item['title'], 'exercise': 'Oefening ' + QUESTION_TITLES.get(qid, qid),
                           'text': _observation(item['observation']), 'correction': item['correction'],
                           'practice': practice})
    strength = (snapshot['feedback'].get('strength') or {}).get('text') or ''
    score_text = _num(earned) + (f'–{_num(earned + pending)}' if pending else '') + ' / ' + _num(maximum)
    calculation = f'{_num(maximum)} - {_num(loss)} puntenverlies = {_num(maximum - loss)}'
    calculation += (f' maximaal. Met {_num(pending)} punten nog open is je voorlopige score {score_text}.'
                    if pending else f' / {_num(maximum)}.')
    if werkpunten:
        result_text = None
    elif loss or pending:
        result_text = 'Er zijn nog geen werkpunten toegevoegd. Bekijk hieronder je punten per oefening.'
    else:
        result_text = 'Je behaalde alle punten.'
    return {
        'score': _round(earned), 'max': _round(maximum), 'scoreText': score_text,
        'percent': None if pending else _pct(earned, maximum),
        'pending': bool(pending), 'provisional': not approved,
        'strength': strength, 'werkpunten': werkpunten, 'resultText': result_text,
        'questions': questions, 'aspects': aspects, 'losses': losses,
        'totals': {'earned': _round(earned), 'max': _round(maximum), 'loss': _round(loss), 'pending': _round(pending)},
        'calculation': calculation,
    }


# ---------------------------------------------------------------- aggregates

def _summary(cards: list[dict], registered: int) -> dict:
    scored = [c['percent'] for c in cards if c['percent'] is not None]
    return {'count': len(scored), 'registered': registered,
            'mean': round(statistics.fmean(scored), 1) if scored else None,
            'median': round(statistics.median(scored), 1) if scored else None,
            'high': max(scored) if scored else None}


def _histogram(cards):
    bins = [0] * 10
    for card in cards:
        if card['percent'] is not None:
            bins[min(9, int(card['percent'] // 10))] += 1
    return bins


def _means(cards, field, key):
    order, sums = [], {}
    for card in cards:
        if card['pending']:
            continue
        for row in card[field]:
            k = row[key]
            if k not in sums:
                order.append(k)
                sums[k] = {key: k, 'label': row['label'], 'earned': 0.0, 'max': 0.0, 'maxima': []}
            sums[k]['earned'] += row['earned']
            sums[k]['max'] += row['max']
            sums[k]['maxima'].append(row['max'])
    # "max" is the most common maximum, never an average.
    return [{key: s[key], 'label': s['label'], 'percent': _pct(s['earned'], s['max']),
             'max': statistics.mode(s['maxima']) if s['maxima'] else None}
            for s in (sums[k] for k in order)]


def _view(cards, registered):
    return {'summary': _summary(cards, registered), 'histogram': _histogram(cards),
            'questions': _means(cards, 'questions', 'q'), 'aspects': _means(cards, 'aspects', 'key')}


def overviews(cards_by_class: dict[str, list[dict]], registered: dict[str, int]) -> dict:
    classes = sorted(cards_by_class)
    every = [card for name in classes for card in cards_by_class[name]]
    result = {'classes': [], 'views': {}}
    for name in classes:
        view = _view(cards_by_class[name], registered.get(name, len(cards_by_class[name])))
        result['classes'].append({'name': name, **view['summary']})
        result['views'][name] = view
    result['views'][''] = _view(every, sum(registered.get(n, len(cards_by_class[n])) for n in classes))
    return result


def _class_comparison(cards):
    peers = [c['percent'] for c in cards if c['percent'] is not None]
    return {'count': len(peers),
            'mean': round(statistics.fmean(peers), 1) if peers else None,
            'median': round(statistics.median(peers), 1) if peers else None,
            'questions': {row['q']: row['percent'] for row in _means(cards, 'questions', 'q')},
            'aspects': {row['key']: row['percent'] for row in _means(cards, 'aspects', 'key')}}


# ---------------------------------------------------------------- encryption

def _derive(first: str, last: str, birth: str, salt: bytes, iterations: int) -> bytes:
    identity = json.dumps([normalize_identity(first), normalize_identity(last), birth],
                          ensure_ascii=False, separators=(',', ':'))
    return hashlib.pbkdf2_hmac('sha256', identity.encode('utf-8'), salt, iterations, 32)


def _encrypt(key: bytes, payload: dict) -> dict:
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:
        raise ValueError("Het pakket 'cryptography' ontbreekt; voer scripts/setup-grading.sh uit.") from exc
    iv = os.urandom(12)
    data = AESGCM(key).encrypt(iv, json.dumps(payload, ensure_ascii=False).encode('utf-8'), None)
    return {'iv': base64.b64encode(iv).decode(), 'data': base64.b64encode(data).decode()}


def _name_variants(first: str, last: str):
    """Full roster first name plus, for compound first names, only the first given name."""
    variants = [(first, last)]
    given = normalize_identity(first).split(' ')
    if len(given) > 1:
        variants.append((given[0], last))
    return variants


def encrypt_records(entries, salt: bytes, iterations: int = ITERATIONS) -> dict:
    records = {}
    for entry, payload in entries:
        for first, last in _name_variants(entry['first'], entry['last']):
            key = _derive(first, last, entry['birth'], salt, iterations)
            lookup = base64.b64encode(hashlib.sha256(key).digest()).decode()
            if lookup in records:
                raise ValueError(f"Twee leerlingen in de klaslijst delen naam en geboortedatum ({entry['row']}).")
            records[lookup] = _encrypt(key, payload)
    return records


# ---------------------------------------------------------------- build

def _learners(workspace, class_ids, include_pending):
    """Accepted submissions with their review snapshot; skipped counts per reason."""
    from grading.classwork import _state
    from grading.review_store import current_approval

    inventory = read_json(workflow.private_path(workspace, 'intake/inventory.json'))
    manifest_path = workflow.private_path(workspace, 'intake/manifest.json')
    manifest = read_json(manifest_path).get('entries', []) if manifest_path.is_file() else []
    by_source = {entry.get('source'): entry for entry in manifest}
    wanted = set(class_ids or [])
    learners, skipped = [], {'nietGoedgekeurd': 0, 'geenDossier': 0}
    for row in inventory['results']:
        if row['disposition'] != 'accepted' or (wanted and row.get('class_id') not in wanted):
            continue
        try:
            _, snapshot = _state(workspace, row['submission_id'])
        except (ValueError, OSError):
            skipped['geenDossier'] += 1
            continue
        approved = current_approval(snapshot)
        if not approved and not include_pending:
            skipped['nietGoedgekeurd'] += 1
            continue
        entry = by_source.get(row.get('source'), {})
        cover = row.get('learner') or {}
        folder = PurePosixPath(row.get('source') or '').parent.name
        group = entry.get('display_class') or row.get('class_id') or cover.get('class_name') or ''
        learners.append({'submission': row['submission_id'], 'group': group,
                         'classes': [row.get('class_id'), entry.get('display_class'), entry.get('class_name'),
                                     cover.get('class_name')],
                         'names': [folder, entry.get('display_name'), entry.get('name'), cover.get('name')],
                         'display': entry.get('display_name') or cover.get('name') or '',
                         'card': card_data(snapshot, approved)})
    if wanted:
        missing = wanted - {row.get('class_id') for row in inventory['results'] if row['disposition'] == 'accepted'}
        if missing:
            raise ValueError('Geen aanvaarde inzendingen voor klas ' + ', '.join(sorted(missing)) + '.')
    return learners, skipped


def _favicon():
    icon = workflow.REPO / 'favicon.png'
    return 'data:image/png;base64,' + base64.b64encode(icon.read_bytes()).decode() if icon.is_file() else ''


def _html_escape(text: str) -> str:
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _write_page(data, output):
    blob = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    template = TEMPLATE.read_text(encoding='utf-8')
    if DATA_MARKER not in template:
        raise ValueError('Dashboardsjabloon mist de datamarkering.')
    html = (template.replace(DATA_MARKER, blob).replace('__DASHBOARD_TITLE__', _html_escape(data['title']))
            .replace('__FAVICON__', _favicon()))
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(output.suffix + '.tmp')
    tmp.write_text(html, encoding='utf-8')
    tmp.replace(output)


def build(workspace, roster_path, output=None, *, class_ids=None, title=TITLE, include_pending=False,
          iterations=ITERATIONS) -> dict:
    """Write (or replace) the dashboard HTML and the private match report; return a short summary."""
    workspace = Path(workspace)
    output = Path(output).expanduser().resolve() if output else workflow.private_path(
        workspace, 'reports/dashboard/feedback-dashboard.html')
    roster = load_roster(roster_path)
    learners, skipped = _learners(workspace, class_ids, include_pending)
    if not learners:
        raise ValueError('Geen goedgekeurde beoordelingen gevonden'
                         + (' (gebruik --include-pending voor een voorlopige versie).' if skipped['nietGoedgekeurd'] else '.'))
    tested = {_class_key(c) for learner in learners for c in learner['classes'] if c}
    other_classes = sorted({e['class'] for e in roster if _class_key(e['class']) not in tested})
    roster = [e for e in roster if _class_key(e['class']) in tested]
    pairs, unmatched, conflicts, without_review = match_roster(learners, roster)
    if not pairs:
        raise ValueError('Geen enkele beoordeling kon aan de klaslijst gekoppeld worden.')
    cards_by_class: dict[str, list[dict]] = {}
    for learner, _ in pairs:
        cards_by_class.setdefault(learner['group'], []).append(learner['card'])
    class_names = {_class_key(name): name for name in cards_by_class}
    for learner in learners:
        for c in learner['classes']:
            if c:
                class_names.setdefault(_class_key(c), learner['group'])
    registered: dict[str, int] = {}
    for entry in roster:
        name = class_names.get(_class_key(entry['class']), entry['class'])
        registered[name] = registered.get(name, 0) + 1
    comparisons = {name: _class_comparison(cards) for name, cards in cards_by_class.items()}
    entries = [(entry, {'first': entry['first'], 'group': learner['group'], 'card': learner['card'],
                        'classStats': comparisons[learner['group']]}) for learner, entry in pairs]
    no_card = without_review + [entry for _, entry in conflicts if entry not in without_review]
    seen = set()
    for entry in no_card:
        if id(entry) in seen:
            continue
        seen.add(id(entry))
        name = class_names.get(_class_key(entry['class']), entry['class'])
        entries.append((entry, {'first': entry['first'], 'group': name, 'card': None}))
    salt = os.urandom(16)
    data = {'title': title, 'generated': date.today().isoformat(),
            'provisional': any(learner['card']['provisional'] for learner, _ in pairs),
            'overview': overviews(cards_by_class, registered),
            'salt': base64.b64encode(salt).decode(), 'iterations': iterations,
            'records': encrypt_records(entries, salt, iterations)}
    _write_page(data, output)
    report_path = workflow.private_path(workspace, f'reports/teacher/{output.stem}-koppeling.json')
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        'dashboard': str(output), 'generated': data['generated'], 'learnerCards': len(pairs),
        'provisionalCards': sum(learner['card']['provisional'] for learner, _ in pairs),
        'rosterRows': len(roster), 'skipped': skipped, 'ignoredRosterClasses': other_classes,
        'unmatchedReviews': [{'class': l['group'], 'name': l['display'], 'submission': l['submission']}
                             for l in unmatched],
        'conflicts': [{'class': l['group'], 'name': l['display'], 'submission': l['submission'],
                       'roster': e['row']} for l, e in conflicts],
        'rosterWithoutReview': [{'row': e['row'], 'class': e['class'], 'first': e['first'], 'last': e['last']}
                                for e in without_review],
    }
    write_json(report_path, report)
    return {'dashboard': output, 'matchReport': report_path, 'learnerCards': len(pairs),
            'provisionalCards': report['provisionalCards'], 'unmatchedReviews': len(unmatched),
            'conflicts': len(conflicts), 'rosterWithoutReview': len(without_review),
            'skipped': skipped, 'ignoredRosterClasses': other_classes, 'bytes': output.stat().st_size}
